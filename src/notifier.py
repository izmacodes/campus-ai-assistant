import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, request

FOOTER = "\n---\nThis email was sent automatically with n8n\nhttps://n8n.io"
ESCALATION_MSG = (
    "No matching policy details were found in the campus documents, "
    "so your enquiry has been forwarded to staff for review and approval."
)


def _load_env() -> None:
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def sanitize_answer(text: str, status: str = "") -> str:
    if (status or "").strip() == "awaiting_human_approval":
        return ESCALATION_MSG
    if not text:
        return ESCALATION_MSG
    s = str(text)
    for stop in (
        "\n---\nThis email was sent automatically with n8n",
        "---\nThis email was sent automatically with n8n",
        "This email was sent automatically with n8n",
    ):
        if stop in s:
            s = s.split(stop, 1)[0]
    s = re.sub(r"\[[^\]]*\.md\s*\|[^\]]*\]\s*", "", s)
    s = " ".join(part.strip() for part in s.splitlines() if part.strip()).strip()
    if not s:
        return ESCALATION_MSG
    if len(s) > 260:
        s = s[:257].rsplit(" ", 1)[0].strip() + "..."
    return s


def build_email_body(ticket_id: str, stage: str, status: str, question: str, answer: str) -> str:
    clean_q = (question or "").replace(" [via-n8n]", "").strip()
    clean_a = sanitize_answer(answer, status=status)
    return (
        f"Ticket ID: {ticket_id}\n"
        f"Stage: {stage}\n"
        f"Status: {status}\n\n"
        f"Question:\n"
        f"{clean_q}\n\n"
        f"Response / Staff Decision:\n"
        f"{clean_a}"
        f"{FOOTER}"
    )


def _log_local_email(student_email: str, ticket_id: str, stage: str, question: str, answer: str, status: str) -> None:
    out = Path("data/sent_emails.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "to": student_email,
        "subject": f"[Campus Helpdesk] {stage} ({ticket_id})",
        "ticket_id": ticket_id,
        "stage": stage,
        "status": status,
        "question": question.replace(" [via-n8n]", ""),
        "body": sanitize_answer(answer, status=status),
    }
    with out.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def send_ticket_email(
    to_email: str,
    ticket_id: str,
    stage: str,
    question: str,
    answer: str,
    status: str,
) -> bool:
    _load_env()
    clean_q = (question or "").replace(" [via-n8n]", "").strip()
    clean_a = sanitize_answer(answer, status=status)
    recipient = (to_email or "izzspamzfrr@gmail.com").strip() or "izzspamzfrr@gmail.com"
    _log_local_email(recipient, ticket_id, stage, clean_q, clean_a, status)

    if "[via-n8n]" in (question or ""):
        return False

    webhook_url = os.getenv(
        "N8N_EMAIL_WEBHOOK_URL",
        "http://127.0.0.1:5678/webhook/campus-enquiry",
    ).strip()

    payload = {
        "student_email": recipient,
        "question": f"{clean_q} [via-n8n]",
        "ticket_id": ticket_id or "TICKET",
        "stage": stage or "Ticket Update",
        "status": status or "updated",
        "answer": clean_a,
    }

    req = request.Request(
        webhook_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=15) as resp:
            ok = 200 <= resp.status < 300
            print(f"[n8n notifier] {ticket_id} | stage={stage} | to={recipient} -> HTTP {resp.status}")
            return ok
    except error.URLError as exc:
        print(f"[n8n notifier] Webhook unreachable ({webhook_url}) for {ticket_id}: {exc}")
        return False
    except Exception as exc:
        print(f"[n8n notifier] Error for {ticket_id}: {exc}")
        return False
