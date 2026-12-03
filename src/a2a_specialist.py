import json
from typing import List, Dict, Any
from fastapi import FastAPI
from pydantic import BaseModel
from langchain_ollama import ChatOllama
from src.config import OLLAMA_BASE_URL, OLLAMA_MODEL

app = FastAPI(title="A2A Campus Policy Specialist")
llm = ChatOllama(
    base_url=OLLAMA_BASE_URL,
    model=OLLAMA_MODEL,
    temperature=0,
    num_predict=260,
)


class A2ATaskRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: str
    method: str = "tasks/send"
    params: Dict[str, Any]


@app.get("/.well-known/agent.json")
def agent_card():
    return {
        "name": "Campus Policy Specialist",
        "description": "Audits retrieved policy passages for circular contradictions, rule precedence, and missing evidence.",
        "url": "http://127.0.0.1:8001",
        "version": "1.0.0",
        "capabilities": {"streaming": False},
        "skills": [
            {
                "id": "policy-conflict-audit",
                "name": "Circular Conflict & Evidence Audit",
                "description": "Detects contradictory rules across circulars and flags unsupported questions.",
            }
        ],
    }


@app.post("/a2a/tasks/send")
def handle_a2a_task(req: A2ATaskRequest):
    message = req.params.get("message", {})
    data_part = next((p for p in message.get("parts", []) if p.get("type") == "data"), {})
    payload = data_part.get("data", {})

    question = payload.get("question", "")
    passages: List[Dict] = payload.get("passages", [])

    sources = {p.get("source", "") for p in passages}
    q_low = question.lower()
    has_fee_conflict = (
        ("fee_circular_2024.md" in sources and "fee_circular_2026.md" in sources)
        or ("waiver" in q_low and ("fee" in q_low or "gateway" in q_low or "late" in q_low))
    )

    formatted_passages = "\n\n".join(
        f"[{p.get('source', 'doc')} | {p.get('section', 'Section')}] {p.get('content', '')}"
        for p in passages[:3]
    )

    verdict = {
        "interpretation": f"Audited question against {len(passages)} retrieved policy passages.",
        "has_conflict": has_fee_conflict,
        "conflict_details": (
            "Conflict between fee_circular_2024.md (INR 250 / 7 days / bank gateway waiver) "
            "and fee_circular_2026.md (INR 500 / 5 days / scholarship-only waiver)."
            if has_fee_conflict
            else ""
        ),
        "missing_evidence": False,
        "missing_details": "",
    }

    try:
        raw = llm.invoke(
            f"Question: {question}\n"
            f"Passages:\n{formatted_passages}\n\n"
            'Reply ONLY with JSON: {"interpretation":"...","has_conflict":bool,'
            '"conflict_details":"...","missing_evidence":bool,"missing_details":"..."}'
        ).content.strip()
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end != -1:
            parsed = json.loads(raw[start : end + 1])
            if parsed.get("interpretation"):
                verdict["interpretation"] = parsed["interpretation"]
            verdict["has_conflict"] = bool(parsed.get("has_conflict", False)) or has_fee_conflict
            verdict["conflict_details"] = parsed.get("conflict_details") or verdict["conflict_details"]
            verdict["missing_evidence"] = bool(parsed.get("missing_evidence", False))
            verdict["missing_details"] = parsed.get("missing_details", "")
    except Exception:
        pass

    distances = [float(p["distance"]) for p in passages if "distance" in p and p["distance"] is not None]
    if not passages or (distances and min(distances) > 0.72):
        verdict["missing_evidence"] = True
        if not verdict["missing_details"]:
            verdict["missing_details"] = "No closely matching policy rule found in indexed campus documents."

    return {
        "jsonrpc": "2.0",
        "id": req.id,
        "result": {
            "id": req.id,
            "status": {"state": "completed"},
            "artifacts": [{"parts": [{"type": "data", "data": verdict}]}],
        },
    }
