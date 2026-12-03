import uuid
import httpx
from typing import TypedDict, List, Dict, Optional
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import interrupt, Command
from src.config import A2A_SPECIALIST_URL
from src.rag_store import retrieve_passages
from src.crew_agents import run_enquiry_draft, run_response_review


class HelpdeskState(TypedDict):
    ticket_id: str
    student_email: str
    question: str
    passages: List[Dict]
    draft_answer: str
    specialist_verdict: Dict
    reviewed_answer: str
    needs_human_approval: bool
    escalation_reason: str
    human_decision: Optional[str]
    staff_notes: Optional[str]
    final_answer: str


def retrieve_and_draft_node(state: HelpdeskState) -> dict:
    passages = retrieve_passages(state.get("question", ""), k=4)
    passages_text = "\n\n".join(p["content"] for p in passages)
    draft = run_enquiry_draft(state.get("question", ""), passages_text)
    return {"passages": passages, "draft_answer": draft}


def consult_a2a_specialist_node(state: HelpdeskState) -> dict:
    payload = {
        "jsonrpc": "2.0",
        "id": state["ticket_id"],
        "method": "tasks/send",
        "params": {
            "message": {
                "role": "user",
                "parts": [
                    {
                        "type": "data",
                        "data": {
                            "question": state.get("question", ""),
                            "passages": state["passages"],
                        },
                    }
                ],
            }
        },
    }
    with httpx.Client(timeout=90.0) as client:
        resp = client.post(A2A_SPECIALIST_URL, json=payload)
        resp.raise_for_status()
        body = resp.json()

    verdict = body["result"]["artifacts"][0]["parts"][0]["data"]
    return {"specialist_verdict": verdict}


def review_node(state: HelpdeskState) -> dict:
    passages_text = "\n\n".join(p["content"] for p in state["passages"])
    verdict = state.get("specialist_verdict", {})
    reviewed = run_response_review(
        state.get("question", ""),
        state["draft_answer"],
        passages_text,
        verdict,
    )

    has_conflict = bool(verdict.get("has_conflict", False))
    missing = bool(verdict.get("missing_evidence", False))
    needs_hitl = has_conflict or missing

    reasons = []
    if has_conflict:
        reasons.append(f"Circular Conflict: {verdict.get('conflict_details', 'Conflicting rules detected')}")
    if missing:
        reasons.append(f"Missing Evidence: {verdict.get('missing_details', 'No matching rule in documents')}")

    return {
        "reviewed_answer": reviewed,
        "needs_human_approval": needs_hitl,
        "escalation_reason": " | ".join(reasons) if reasons else "Verified against official circulars",
        "final_answer": "" if needs_hitl else reviewed,
    }


def human_approval_node(state: HelpdeskState) -> dict:
    decision_payload = interrupt({
        "ticket_id": state["ticket_id"],
        "question": state.get("question", ""),
        "escalation_reason": state["escalation_reason"],
        "proposed_answer": state["reviewed_answer"],
    })

    decision = (decision_payload or {}).get("decision", "approved")
    edited_text = (decision_payload or {}).get("edited_answer") or state["reviewed_answer"]
    staff_notes = (decision_payload or {}).get("staff_notes", "")

    if decision == "approved":
        final_text = f"{edited_text}\n\n— Verified & Approved by Academic Administration"
    else:
        final_text = (
            "Your enquiry has been escalated to the Academic Administration Office for direct resolution. "
            f"Staff Note: {staff_notes or 'Requires manual policy clarification.'}"
        )

    return {
        "human_decision": decision,
        "staff_notes": staff_notes,
        "final_answer": final_text,
    }


def route_after_review(state: HelpdeskState) -> str:
    return "human_approval" if state.get("needs_human_approval") else END


checkpointer = MemorySaver()
builder = StateGraph(HelpdeskState)
builder.add_node("retrieve_and_draft", retrieve_and_draft_node)
builder.add_node("consult_a2a_specialist", consult_a2a_specialist_node)
builder.add_node("review", review_node)
builder.add_node("human_approval", human_approval_node)

builder.set_entry_point("retrieve_and_draft")
builder.add_edge("retrieve_and_draft", "consult_a2a_specialist")
builder.add_edge("consult_a2a_specialist", "review")
builder.add_conditional_edges("review", route_after_review, {"human_approval": "human_approval", END: END})
builder.add_edge("human_approval", END)

helpdesk_graph = builder.compile(checkpointer=checkpointer)


def start_enquiry(question: str, student_email: str, ticket_id: Optional[str] = None) -> dict:
    tid = ticket_id or f"TKT-{uuid.uuid4().hex[:6].upper()}"
    config = {"configurable": {"thread_id": tid}}
    initial_state: HelpdeskState = {
        "ticket_id": tid,
        "student_email": student_email,
        "question": question,
        "passages": [],
        "draft_answer": "",
        "specialist_verdict": {},
        "reviewed_answer": "",
        "needs_human_approval": False,
        "escalation_reason": "",
        "human_decision": None,
        "staff_notes": None,
        "final_answer": "",
    }
    helpdesk_graph.invoke(initial_state, config=config)
    snapshot = helpdesk_graph.get_state(config)
    return {
        "ticket_id": tid,
        "status": "awaiting_human_approval" if snapshot.next else "completed",
        "state": dict(snapshot.values),
    }


def resume_enquiry(
    ticket_id: str,
    decision: str,
    edited_answer: str = "",
    staff_notes: str = "",
):
    from langgraph.types import Command
    config = {"configurable": {"thread_id": ticket_id}}
    try:
        snap = helpdesk_graph.get_state(config)
        has_checkpoint = bool(snap and snap.next)
    except Exception:
        has_checkpoint = False

    if has_checkpoint:
        result = helpdesk_graph.invoke(
            Command(resume={
                "decision": decision,
                "edited_answer": edited_answer,
                "staff_notes": staff_notes,
            }),
            config=config,
        )
        return result

    # Fallback when server restarted and in-memory checkpoint was cleared
    import json
    from pathlib import Path
    tickets_path = Path("data/tickets_log.json")
    tickets = json.loads(tickets_path.read_text()) if tickets_path.exists() else {}
    t = tickets.get(ticket_id, {"ticket_id": ticket_id})
    final_ans = (edited_answer or "").strip() or t.get("final_answer") or t.get("drafted_answer") or t.get("reviewed_answer") or ""
    t["final_answer"] = final_ans
    t["drafted_answer"] = final_ans
    t["decision"] = decision
    t["staff_notes"] = staff_notes
    t["needs_human_approval"] = False
    t["status"] = "completed" if decision == "approve" else "rejected"
    return t
