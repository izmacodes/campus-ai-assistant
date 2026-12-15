import json
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from src.config import DOCS_DIR, NOTIFY_EMAIL, TICKETS_LOG_PATH
from src.graph_workflow import resume_enquiry, start_enquiry
from src.notifier import (
    ESCALATION_STUDENT_MSG,
    format_student_decision,
    send_ticket_email,
    strip_raw_chunks_and_footers,
)
from src.rag_store import get_chroma_collection, index_documents, is_meaningful_query

TICKETS: Dict[str, dict] = {}
FRONTEND_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "index.html")


class DocumentUploadRequest(BaseModel):
    filename: Optional[str] = "custom_campus_policy.md"
    content: str


class EnquiryRequest(BaseModel):
    question: str
    student_email: Optional[str] = "izzspamzfrr@gmail.com"


class ApprovalRequest(BaseModel):
    decision: str
    edited_answer: Optional[str] = ""
    staff_notes: Optional[str] = ""


def safe_filename(name: str) -> str:
    base = os.path.basename((name or "").strip())
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    if not base.endswith((".md", ".txt")):
        base = f"{base}.md"
    return base


def _normalize_ticket_record(rec: dict) -> dict:
    st = dict(rec.get("state") or {}) if isinstance(rec.get("state"), dict) else {}
    status_val = (rec.get("status") or st.get("status") or "completed").strip()
    question_val = (st.get("question") or rec.get("question") or "").replace(" [via-n8n]", "").strip()

    raw_staff_note = (
        rec.get("audit_staff_note")
        if rec.get("audit_staff_note") is not None
        else (st.get("staff_notes") or rec.get("staff_notes") or "")
    )
    decision_val = (st.get("human_decision") or rec.get("decision") or "").strip().lower()

    meaningful, reason = is_meaningful_query(question_val)
    if not meaningful and status_val not in ("approved", "rejected"):
        student_ans = reason
        status_val = "clarification_needed"
        st["needs_human_approval"] = False
        st["passages"] = []
    elif status_val == "awaiting_human_approval":
        student_ans = ESCALATION_STUDENT_MSG
        st["needs_human_approval"] = True
    elif status_val in ("approved", "rejected"):
        student_ans = format_student_decision(
            decision=decision_val or status_val,
            staff_note=raw_staff_note,
            edited_answer=st.get("reviewed_answer") or rec.get("answer") or "",
        )
        st["needs_human_approval"] = False
    else:
        cand = strip_raw_chunks_and_footers(
            st.get("final_answer") or st.get("reviewed_answer") or rec.get("answer") or ""
        )
        student_ans = cand or ESCALATION_STUDENT_MSG

    st["question"] = question_val
    st["final_answer"] = student_ans
    rec["question"] = question_val
    rec["status"] = status_val
    rec["answer"] = student_ans
    rec["final_answer"] = student_ans
    rec["audit_staff_note"] = raw_staff_note
    rec["state"] = st
    return rec


def load_tickets():
    TICKETS.clear()
    if os.path.exists(TICKETS_LOG_PATH):
        with open(TICKETS_LOG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                for tid, rec in data.items():
                    if isinstance(rec, dict):
                        rec.setdefault("ticket_id", tid)
                        TICKETS[tid] = _normalize_ticket_record(rec)


def save_tickets():
    os.makedirs(os.path.dirname(TICKETS_LOG_PATH), exist_ok=True)
    normalized = {tid: _normalize_ticket_record(dict(rec)) for tid, rec in TICKETS.items()}
    with open(TICKETS_LOG_PATH, "w", encoding="utf-8") as f:
        json.dump(normalized, f, indent=2, ensure_ascii=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_tickets()
    index_documents()
    yield
    save_tickets()


def _dispatch_ticket_email(
    rec: dict,
    fallback_email: str = "",
    fallback_question: str = "",
    fallback_answer: str = "",
    stage_override: str = "",
) -> None:
    st = rec.get("state") if isinstance(rec.get("state"), dict) else {}
    to_addr = (st.get("student_email") or rec.get("student_email") or fallback_email or "izzspamzfrr@gmail.com").strip()
    q_text = (st.get("question") or rec.get("question") or fallback_question or "").replace(" [via-n8n]", "").strip()
    t_id = (rec.get("ticket_id") or "TICKET").strip()
    status_val = (rec.get("status") or "updated").strip()

    if status_val == "clarification_needed":
        return

    if stage_override:
        stage_val = stage_override
    elif status_val == "awaiting_human_approval" or st.get("needs_human_approval"):
        stage_val = "Escalated to Staff Review"
    else:
        stage_val = "Enquiry Submitted"

    if status_val == "awaiting_human_approval":
        raw_ans = ""
    elif status_val in ("approved", "rejected"):
        raw_ans = format_student_decision(
            decision=status_val,
            staff_note=rec.get("audit_staff_note") or st.get("staff_notes") or "",
            edited_answer=fallback_answer or st.get("reviewed_answer") or rec.get("answer") or "",
        )
    else:
        raw_ans = strip_raw_chunks_and_footers(
            fallback_answer
            or st.get("final_answer")
            or st.get("reviewed_answer")
            or rec.get("answer")
            or ""
        )

    print(f"[api_server] Triggering email for {t_id} | stage={stage_val} | status={status_val} | to={to_addr}")
    send_ticket_email(
        to_email=to_addr,
        ticket_id=t_id,
        stage=stage_val,
        question=q_text,
        answer=raw_ans,
        status=status_val,
    )


def _notify_owner(rec: dict) -> None:
    """Email NOTIFY_EMAIL about a new enquiry, unless the student email already went there."""
    student = (rec["state"].get("student_email") or "").strip()
    status_val = rec["status"]
    already_sent = student.lower() == NOTIFY_EMAIL.lower() and status_val != "clarification_needed"
    if not NOTIFY_EMAIL or already_sent:
        return
    send_ticket_email(
        to_email=NOTIFY_EMAIL,
        ticket_id=rec["ticket_id"],
        stage=f"New Enquiry from {student or 'unknown'}",
        question=rec["question"],
        answer=rec["answer"],
        status=status_val,
    )


app = FastAPI(title="Campus Helpdesk Multi-Agent Orchestrator", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def serve_ui():
    return FileResponse(
        FRONTEND_PATH,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


# Another app previously served on this port may have left a service worker in the
# browser that keeps showing its cached page. This replacement removes it.
SERVICE_WORKER_CLEANUP_JS = """
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) await caches.delete(key);
    await self.clients.claim();
    const pages = await self.clients.matchAll({ type: "window" });
    await self.registration.unregister();
    for (const page of pages) page.navigate(page.url).catch(() => {});
  })());
});
"""


@app.get("/sw.js", include_in_schema=False)
def remove_stale_service_worker():
    return Response(
        SERVICE_WORKER_CLEANUP_JS,
        media_type="application/javascript",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/docs")
def list_docs():
    os.makedirs(DOCS_DIR, exist_ok=True)
    files = []
    for fname in sorted(os.listdir(DOCS_DIR)):
        if fname.endswith((".md", ".txt")):
            fpath = os.path.join(DOCS_DIR, fname)
            with open(fpath, "r", encoding="utf-8") as f:
                raw = f.read()
            sections = re.findall(r"^##\s+(.+)$", raw, flags=re.MULTILINE)
            files.append({
                "filename": fname,
                "size_bytes": os.path.getsize(fpath),
                "sections": sections,
                "content": raw,
            })
    col = get_chroma_collection()
    return {"documents": files, "indexed_chunks": col.count()}


@app.post("/api/docs")
def add_or_update_doc(req: DocumentUploadRequest):
    if not req.content.strip():
        raise HTTPException(status_code=400, detail="Document content cannot be empty.")
    os.makedirs(DOCS_DIR, exist_ok=True)
    fname = safe_filename(req.filename or "custom_campus_policy.md")
    text = req.content.strip()
    if not re.search(r"^##\s+", text, flags=re.MULTILINE):
        text = f"## Section 1: General Policy\n{text}"
    fpath = os.path.join(DOCS_DIR, fname)
    with open(fpath, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    total_chunks = index_documents()
    return {"status": "indexed", "filename": fname, "indexed_chunks": total_chunks}


@app.delete("/api/docs/{filename}")
def delete_doc(filename: str):
    fname = safe_filename(filename)
    fpath = os.path.join(DOCS_DIR, fname)
    if not os.path.exists(fpath):
        raise HTTPException(status_code=404, detail="Document not found")
    os.remove(fpath)
    col = get_chroma_collection()
    existing = col.get(where={"source": fname})
    if existing and existing.get("ids"):
        col.delete(ids=existing["ids"])
    total_chunks = index_documents()
    return {"status": "deleted", "filename": fname, "indexed_chunks": total_chunks}


@app.post("/api/enquiry")
def create_enquiry(req: EnquiryRequest):
    if "[via-n8n]" in (req.question or ""):
        raise HTTPException(status_code=400, detail="Ignored n8n webhook echo")

    q_clean = (req.question or "").strip()
    meaningful, reason = is_meaningful_query(q_clean)
    if not meaningful:
        tid = f"TKT-{datetime.now(timezone.utc).strftime('%H%M%S')}"
        rec = _normalize_ticket_record({
            "ticket_id": tid,
            "question": q_clean,
            "student_email": req.student_email or "izzspamzfrr@gmail.com",
            "status": "clarification_needed",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "state": {
                "question": q_clean,
                "student_email": req.student_email or "izzspamzfrr@gmail.com",
                "escalation_reason": reason,
                "final_answer": reason,
                "reviewed_answer": reason,
                "passages": [],
                "needs_human_approval": False,
            },
        })
        TICKETS[tid] = rec
        save_tickets()
        _notify_owner(rec)
        return rec

    out = start_enquiry(question=q_clean, student_email=req.student_email or "izzspamzfrr@gmail.com")
    out["updated_at"] = datetime.now(timezone.utc).isoformat()
    norm_out = _normalize_ticket_record(out)
    TICKETS[norm_out["ticket_id"]] = norm_out
    save_tickets()
    _dispatch_ticket_email(
        norm_out,
        fallback_email=req.student_email or "",
        fallback_question=q_clean,
    )
    _notify_owner(norm_out)
    return norm_out


@app.post("/api/tickets/{ticket_id}/approve")
def approve_ticket(ticket_id: str, req: ApprovalRequest):
    if ticket_id not in TICKETS:
        raise HTTPException(status_code=404, detail="Ticket not found")

    raw_note = (req.staff_notes or "").strip()
    norm_decision = (req.decision or "").strip().lower()
    is_approved = norm_decision in ("approve", "approved")
    final_status = "approved" if is_approved else "rejected"
    formatted_student_msg = format_student_decision(
        decision=final_status,
        staff_note=raw_note,
        edited_answer=req.edited_answer or "",
    )

    out = resume_enquiry(
        ticket_id=ticket_id,
        decision=final_status,
        edited_answer=formatted_student_msg,
        staff_notes=raw_note,
    )
    out["status"] = final_status
    out["audit_staff_note"] = raw_note
    out["updated_at"] = datetime.now(timezone.utc).isoformat()
    if isinstance(out.get("state"), dict):
        out["state"]["human_decision"] = final_status
        out["state"]["staff_notes"] = raw_note
        out["state"]["final_answer"] = formatted_student_msg
        out["state"]["reviewed_answer"] = formatted_student_msg

    norm_out = _normalize_ticket_record(out)
    TICKETS[ticket_id] = norm_out
    save_tickets()
    _dispatch_ticket_email(
        norm_out,
        fallback_answer=formatted_student_msg,
        stage_override=f"Staff Decision: {final_status.upper()}",
    )
    return norm_out


@app.get("/api/tickets")
def list_tickets():
    return [_normalize_ticket_record(dict(v)) for v in TICKETS.values()]
