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
    out = start_enquiry(question=req.question, student_email=req.student_email)
    out["updated_at"] = datetime.now(timezone.utc).isoformat()
    TICKETS[out["ticket_id"]] = out
    save_tickets()
    return out


@app.post("/api/tickets/{ticket_id}/approve")
def approve_ticket(ticket_id: str, req: ApprovalRequest):
    if ticket_id not in TICKETS:
        raise HTTPException(status_code=404, detail="Ticket not found")
    out = resume_enquiry(
        ticket_id=ticket_id,
        decision=req.decision,
        edited_answer=req.edited_answer,
        staff_notes=req.staff_notes,
    )
    out["updated_at"] = datetime.now(timezone.utc).isoformat()
    TICKETS[ticket_id] = out
    save_tickets()
    return out


@app.get("/api/tickets")
def list_tickets():
    return list(TICKETS.values())
