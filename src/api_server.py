import threading
from src.notifier import send_ticket_email
import json
import os
import re
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from typing import Dict
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from src.config import TICKETS_LOG_PATH, DOCS_DIR
from src.rag_store import index_documents, get_chroma_collection
from src.graph_workflow import start_enquiry, resume_enquiry

TICKETS: Dict[str, dict] = {}
FRONTEND_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "index.html")


def safe_filename(name: str) -> str:
    base = os.path.basename(name.strip())
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    if not base.endswith((".md", ".txt")):
        base = f"{base}.md"
    return base


def load_tickets():
    if os.path.exists(TICKETS_LOG_PATH):
        with open(TICKETS_LOG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                TICKETS.update(data)


def save_tickets():
    os.makedirs(os.path.dirname(TICKETS_LOG_PATH), exist_ok=True)
    with open(TICKETS_LOG_PATH, "w", encoding="utf-8") as f:
        json.dump(TICKETS, f, indent=2)


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_tickets()
    index_documents()
    yield
    save_tickets()



def _clean_email_answer(text: str) -> str:
    if not text:
        return ""
    s = str(text)
    for marker in (
        "\n\nA2A Verdict:", "\nA2A Verdict:",
        "\n\nPassages:", "\nPassages:",
        "\n\nMissing Evidence:", "\nMissing Evidence:",
        "\n---\nThis email was sent automatically with n8n",
        "---\nThis email was sent automatically with n8n",
        "This email was sent automatically with n8n",
    ):
        if marker in s:
            s = s.split(marker, 1)[0]
    s = re.sub(r"\[[^\]]*\.md\s*\|[^\]]*\]\s*", "", s)
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    concise = " ".join(lines).strip()
    if len(concise) > 260:
        concise = concise[:257].rsplit(" ", 1)[0].strip() + "..."
    return concise


def _dispatch_ticket_email(rec: dict, fallback_email: str = "", fallback_question: str = "", fallback_answer: str = "", stage_override: str = "") -> None:
    st = rec.get("state") if isinstance(rec.get("state"), dict) else {}
    to_addr = (st.get("student_email") or rec.get("student_email") or fallback_email or "izzspamzfrr@gmail.com").strip()
    q_text = (st.get("question") or rec.get("question") or fallback_question or "").strip()
    t_id = (rec.get("ticket_id") or "TICKET").strip()
    status_val = (rec.get("status") or "updated").strip()
    if stage_override:
        stage_val = stage_override
    elif status_val == "awaiting_human_approval" or st.get("needs_human_approval"):
        stage_val = "Escalated to Staff Review"
    else:
        stage_val = "Enquiry Submitted"
    if status_val == "awaiting_human_approval":
        raw_ans = _clean_email_answer(fallback_answer) or "No matching policy details were found in the campus documents, so your enquiry has been forwarded to staff for review and approval."
    else:
        raw_ans = _clean_email_answer(
            fallback_answer
            or st.get("reviewed_answer")
            or st.get("final_answer")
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


app = FastAPI(title="Campus Helpdesk Multi-Agent Orchestrator", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class EnquiryRequest(BaseModel):
    student_email: str
    question: str


class ApprovalRequest(BaseModel):
    decision: str
    edited_answer: str = ""
    staff_notes: str = ""


class DocumentUploadRequest(BaseModel):
    filename: str
    content: str


@app.get("/")
def serve_ui():
    return FileResponse(
        FRONTEND_PATH,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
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
    out = start_enquiry(question=req.question, student_email=req.student_email)
    if isinstance(out.get("state"), dict):
        for _k in ("final_answer", "reviewed_answer"):
            if out["state"].get(_k):
                out["state"][_k] = _clean_email_answer(out["state"][_k])
    out["updated_at"] = datetime.now(timezone.utc).isoformat()
    TICKETS[out["ticket_id"]] = out
    save_tickets()
    _dispatch_ticket_email(out, fallback_email=getattr(req, 'student_email', ''), fallback_question=getattr(req, 'question', ''))
    return out


@app.post("/api/tickets/{ticket_id}/approve")
def approve_ticket(ticket_id: str, req: ApprovalRequest):
    if ticket_id not in TICKETS:
        raise HTTPException(status_code=404, detail="Ticket not found")
    out = resume_enquiry(
        ticket_id=ticket_id,
        decision=req.decision,
        edited_answer=_clean_email_answer(req.edited_answer),
        staff_notes=req.staff_notes,
    )
    if isinstance(out.get("state"), dict):
        for _k in ("final_answer", "reviewed_answer"):
            if out["state"].get(_k):
                out["state"][_k] = _clean_email_answer(out["state"][_k])
    out["updated_at"] = datetime.now(timezone.utc).isoformat()
    TICKETS[ticket_id] = out
    save_tickets()
    _dispatch_ticket_email(out, fallback_answer=(getattr(req, 'edited_answer', '') or getattr(req, 'staff_notes', '') or ''), stage_override=f"Staff Decision: {(out.get('status') or getattr(req, 'decision', '') or 'UPDATED').upper()}")
    return out


@app.get("/api/tickets")
def list_tickets():
    return list(TICKETS.values())
