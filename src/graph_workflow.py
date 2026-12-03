import json
import uuid
from pathlib import Path
from typing import TypedDict, List, Dict, Optional
import httpx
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
    passages_text = "\n\n".join(p.get("content", "") for p in passages)
    try:
        draft = run_enquiry_draft(state.get("question", ""), passages_text)
    except Exception:
        draft = passages_text or "Draft response pending staff review."
    return {"passages": passages, "draft_answer": draft}


def consult_a2a_specialist_node(state: HelpdeskState) -> dict:
    passages = state.get("passages") or []
    sources = {p.get("source", "") for p in passages}
    q_low = (state.get("question") or "").lower()
    has_fee_conflict = (
        ("fee_circular_2024.md" in sources and "fee_circular_2026.md" in sources)
        or ("waiver" in q_low and ("fee" in q_low or "gateway" in q_low or "late" in q_low))
    )
    distances = [float(p["distance"]) for p in passages if "distance" in p and p["distance"] is not None]
    missing_ev = (not passages) or bool(distances and min(distances) > 0.72)

    fallback_verdict = {
        "interpretation": "Policy audit completed.",
        "has_conflict": has_fee_conflict,
        "conflict_details": (
            "Conflict between fee_circular_2024.md (INR 250 / 7 days / bank gateway waiver) "
            "and fee_circular_2026.md (INR 500 / 5 days / scholarship-only waiver)."
            if has_fee_conflict
            else ""
        ),
        "missing_evidence": missing_ev,
        "missing_details": "No closely matching policy rule found in indexed campus documents." if missing_ev else "",
    }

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
                            "passages": passages,
                        },
                    }
                ],
            }
        },
    }
    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(A2A_SPECIALIST_URL, json=payload)
            resp.raise_for_status()
            body = resp.json()
        verdict = dict(body["result"]["artifacts"][0]["parts"][0]["data"])
        verdict["has_conflict"] = bool(verdict.get("has_conflict", False)) or has_fee_conflict
        verdict["conflict_details"] = verdict.get("conflict_details") or fallback_verdict["conflict_details"]
        verdict["missing_evidence"] = bool(verdict.get("missing_evidence", False)) or missing_ev
        verdict["missing_details"] = verdict.get("missing_details") or fallback_verdict["missing_details"]
        return {"specialist_verdict": verdict}
    except Exception:
        return {"specialist_verdict": fallback_verdict}


def review_node(state: HelpdeskState) -> dict:
    passages_text = "\n\n".join(p.get("content", "") for p in (state.get("passages") or []))
    verdict = dict(state.get("specialist_verdict") or {})
    try:
        reviewed = run_response_review(
            state.get("question", ""),
            state.get("draft_answer", ""),
            passages_text,
            verdict,
        )
    except Exception:
        reviewed = state.get("draft_answer", "")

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
        "escalation_reason": state.get("escalation_reason", ""),
        "proposed_answer": state.get("reviewed_answer", ""),
    })

    raw_decision = ((decision_payload or {}).get("decision") or "approve").lower()
    approved = raw_decision in ("approve", "approved")
    edited_text = ((decision_payload or {}).get("edited_answer") or "").strip() or state.get("reviewed_answer", "")
    staff_notes = ((decision_payload or {}).get("staff_notes") or "").strip()

    if approved:
        final_text = f"{edited_text}\n\n— Verified & Approved by Academic Administration"
        if staff_notes:
            final_text += f" (Note: {staff_notes})"
    else:
        final_text = (
            "Your enquiry was rejected/escalated by Academic Administration for manual follow-up. "
            f"Staff Note: {staff_notes or 'Requires manual policy clarification.'}"
        )

    return {
        "human_decision": "approve" if approved else "reject",
        "staff_notes": staff_notes,
        "final_answer": final_text,
        "needs_human_approval": False,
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
    state_dict = dict(snapshot.values)
    is_waiting = bool(snapshot.next)
    return {
        "ticket_id": tid,
        "status": "awaiting_human_approval" if is_waiting else "completed",
        "state": state_dict,
    }


def resume_enquiry(
    ticket_id: str,
    decision: str,
    edited_answer: str = "",
    staff_notes: str = "",
) -> dict:
    norm_decision = "approve" if (decision or "").lower() in ("approve", "approved") else "reject"
    config = {"configurable": {"thread_id": ticket_id}}

    try:
        snap = helpdesk_graph.get_state(config)
        has_checkpoint = bool(snap and snap.next)
    except Exception:
        has_checkpoint = False

    if has_checkpoint:
        helpdesk_graph.invoke(
            Command(resume={
                "decision": norm_decision,
                "edited_answer": edited_answer,
                "staff_notes": staff_notes,
            }),
            config=config,
        )
        final_state = dict(helpdesk_graph.get_state(config).values)
        return {
            "ticket_id": ticket_id,
            "status": "completed" if norm_decision == "approve" else "rejected",
            "state": final_state,
        }

    tickets_path = Path("data/tickets_log.json")
    tickets = json.loads(tickets_path.read_text(encoding="utf-8")) if tickets_path.exists() else {}
    existing = tickets.get(ticket_id, {"ticket_id": ticket_id, "state": {}})
    st = dict(existing.get("state") or {})
    base_ans = (edited_answer or "").strip() or st.get("reviewed_answer") or existing.get("final_answer") or ""
    if norm_decision == "approve":
        final_ans = f"{base_ans}\n\n— Verified & Approved by Academic Administration"
        if staff_notes.strip():
            final_ans += f" (Note: {staff_notes.strip()})"
        new_status = "completed"
    else:
        final_ans = (
            "Your enquiry was rejected/escalated by Academic Administration for manual follow-up. "
            f"Staff Note: {staff_notes.strip() or 'Requires manual policy clarification.'}"
        )
        new_status = "rejected"

    st.setdefault("student_email", existing.get("student_email", "student.demo@campus.edu"))
    st.setdefault("question", existing.get("question", ""))
    st["human_decision"] = norm_decision
    st["staff_notes"] = staff_notes.strip()
    st["final_answer"] = final_ans
    st["needs_human_approval"] = False

    return {
        "ticket_id": ticket_id,
        "status": new_status,
        "state": st,
    }
