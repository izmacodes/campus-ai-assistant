import json
import uuid
from pathlib import Path
from typing import Dict, List, Optional, TypedDict
import httpx
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command, interrupt
from src.config import A2A_SPECIALIST_URL
from src.crew_agents import run_enquiry_draft, run_response_review
from src.notifier import ESCALATION_STUDENT_MSG, format_student_decision
from src.rag_store import is_meaningful_query, retrieve_passages


class HelpdeskState(TypedDict):
    ticket_id: str
    student_email: str
    question: str
    is_meaningful: bool
    validation_message: str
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
    question = state.get("question", "")
    valid, reason = is_meaningful_query(question)
    if not valid:
        return {
            "is_meaningful": False,
            "validation_message": reason,
            "passages": [],
            "draft_answer": reason,
        }

    passages = retrieve_passages(question, k=4)
    if not passages:
        return {
            "is_meaningful": True,
            "validation_message": "",
            "passages": [],
            "draft_answer": ESCALATION_STUDENT_MSG,
        }

    passages_text = "\n\n".join(p.get("content", "") for p in passages)
    try:
        draft = run_enquiry_draft(question, passages_text)
    except Exception:
        draft = passages[0].get("content", ESCALATION_STUDENT_MSG)
    return {
        "is_meaningful": True,
        "validation_message": "",
        "passages": passages,
        "draft_answer": draft,
    }


def consult_a2a_specialist_node(state: HelpdeskState) -> dict:
    if not state.get("is_meaningful", True):
        return {
            "specialist_verdict": {
                "interpretation": "Enquiry needs clarification before policy lookup.",
                "has_conflict": False,
                "conflict_details": "",
                "missing_evidence": False,
                "missing_details": state.get("validation_message", ""),
            }
        }

    passages = state.get("passages") or []
    sources = {p.get("source", "") for p in passages}
    q_low = (state.get("question") or "").lower()
    has_fee_conflict = (
        ("fee_circular_2024.md" in sources and "fee_circular_2026.md" in sources)
        or ("waiver" in q_low and ("fee" in q_low or "gateway" in q_low or "late" in q_low))
    )
    missing_ev = len(passages) == 0

    fallback_verdict = {
        "interpretation": f"Audited question against {len(passages)} filtered policy passages.",
        "has_conflict": has_fee_conflict,
        "conflict_details": (
            "Conflict between fee_circular_2024.md and fee_circular_2026.md rules."
            if has_fee_conflict
            else ""
        ),
        "missing_evidence": missing_ev,
        "missing_details": "No matching policy rule found in indexed campus documents." if missing_ev else "",
    }

    if missing_ev:
        return {"specialist_verdict": fallback_verdict}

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
    if not state.get("is_meaningful", True):
        msg = state.get("validation_message") or "Please provide a clear campus policy question."
        return {
            "reviewed_answer": msg,
            "needs_human_approval": False,
            "escalation_reason": "Clarification required",
            "final_answer": msg,
        }

    passages = state.get("passages") or []
    passages_text = "\n\n".join(p.get("content", "") for p in passages)
    verdict = dict(state.get("specialist_verdict") or {})
    has_conflict = bool(verdict.get("has_conflict", False))
    missing = bool(verdict.get("missing_evidence", False)) or (len(passages) == 0)
    needs_hitl = has_conflict or missing

    if needs_hitl:
        reasons = []
        if has_conflict:
            reasons.append(f"Policy Conflict: {verdict.get('conflict_details') or 'Conflicting policy rules detected'}")
        if missing:
            reasons.append(f"Missing Evidence: {verdict.get('missing_details') or 'No matching policy found in documents'}")
        return {
            "reviewed_answer": ESCALATION_STUDENT_MSG,
            "needs_human_approval": True,
            "escalation_reason": " | ".join(reasons),
            "final_answer": ESCALATION_STUDENT_MSG,
        }

    try:
        reviewed = run_response_review(
            state.get("question", ""),
            state.get("draft_answer", ""),
            passages_text,
            verdict,
        )
    except Exception:
        reviewed = state.get("draft_answer", "")

    return {
        "reviewed_answer": reviewed,
        "needs_human_approval": False,
        "escalation_reason": "Verified against relevant campus policy sections",
        "final_answer": reviewed,
    }


def human_approval_node(state: HelpdeskState) -> dict:
    decision_payload = interrupt({
        "ticket_id": state["ticket_id"],
        "question": state.get("question", ""),
        "escalation_reason": state.get("escalation_reason", ""),
        "proposed_answer": state.get("reviewed_answer", ""),
        "passages": state.get("passages", []),
    })

    raw_decision = ((decision_payload or {}).get("decision") or "approve").lower()
    approved = raw_decision in ("approve", "approved")
    edited_text = ((decision_payload or {}).get("edited_answer") or "").strip()
    staff_notes = ((decision_payload or {}).get("staff_notes") or "").strip()

    final_text = format_student_decision(
        decision="approve" if approved else "reject",
        staff_note=staff_notes,
        edited_answer=edited_text,
    )

    return {
        "human_decision": "approve" if approved else "reject",
        "staff_notes": staff_notes,
        "reviewed_answer": final_text,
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
        "is_meaningful": True,
        "validation_message": "",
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

    if not state_dict.get("is_meaningful", True):
        status = "clarification_needed"
    elif is_waiting:
        status = "awaiting_human_approval"
    else:
        status = "completed"

    return {
        "ticket_id": tid,
        "status": status,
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
            "status": "approved" if norm_decision == "approve" else "rejected",
            "state": final_state,
        }

    tickets_path = Path("data/tickets_log.json")
    tickets = json.loads(tickets_path.read_text(encoding="utf-8")) if tickets_path.exists() else {}
    existing = tickets.get(ticket_id, {"ticket_id": ticket_id, "state": {}})
    st = dict(existing.get("state") or {})
    final_ans = format_student_decision(
        decision=norm_decision,
        staff_note=staff_notes,
        edited_answer=edited_answer,
    )
    new_status = "approved" if norm_decision == "approve" else "rejected"

    st.setdefault("student_email", existing.get("student_email", "izzspamzfrr@gmail.com"))
    st.setdefault("question", existing.get("question", ""))
    st["human_decision"] = norm_decision
    st["staff_notes"] = (staff_notes or "").strip()
    st["reviewed_answer"] = final_ans
    st["final_answer"] = final_ans
    st["needs_human_approval"] = False

    return {
        "ticket_id": ticket_id,
        "status": new_status,
        "state": st,
    }
