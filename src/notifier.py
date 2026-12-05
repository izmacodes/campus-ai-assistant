import json
import os
from pathlib import Path
from urllib import request, error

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

def _log_local_email(student_email: str, ticket_id: str, stage: str, question: str, answer: str, status: str) -> None:
    import json
    from datetime import datetime, timezone
    from pathlib import Path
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
        "body": answer,
    }
    with out.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

— Verified & Approved" in text:
        text, tail = text.split("

— Verified & Approved", 1)
        staff_suffix = "

— Verified & Approved" + tail
    for marker in ("

A2A Verdict:", "
A2A Verdict:", "

Passages:", "
Passages:", "

Note:", "
Note:", "**A2A Verdict:**", "**Passages:**", "**Note:**"):
        if marker in text:
            text = text.split(marker, 1)[0]
    return (text.strip() + staff_suffix).strip()

def _clean_email_answer(text: str) -> str:
    if not text:
        return ""
    staff_suffix = ""
    tag = "Verified & Approved"
    if tag in text:
        idx = text.rfind(chr(10) + chr(10))
        if idx != -1 and tag in text[idx:]:
            text, tail = text[:idx], text[idx:]
            staff_suffix = tail
    markers = (
        chr(10) + chr(10) + "A2A Verdict:",
        chr(10) + "A2A Verdict:",
        chr(10) + chr(10) + "Passages:",
        chr(10) + "Passages:",
        chr(10) + chr(10) + "Note:",
        chr(10) + "Note:",
        "**A2A Verdict:**",
        "**Passages:**",
        "**Note:**",
    )
    for marker in markers:
        if marker in text:
            text = text.split(marker, 1)[0]
    return (text.strip() + staff_suffix).strip()


def send_ticket_email(
    to_email: str,
    ticket_id: str,
    stage: str,
    question: str,
    answer: str,
    status: str,
) -> bool:
    _log_local_email(to_email, ticket_id, stage, question, answer, status)
    _load_env()
    if "[via-n8n]" in question:
        return False

    webhook_url = os.getenv(
        "N8N_EMAIL_WEBHOOK_URL",
        "http://127.0.0.1:5678/webhook/campus-enquiry",
    ).strip()
    recipient = (to_email or "izzspamzfrr@gmail.com").strip()

    payload = {
        "student_email": recipient,
        "question": f"{question} [via-n8n]",
        "ticket_id": ticket_id,
        "stage": stage,
        "status": status,
        "answer":_clean_email_answer( _clean_email_answer(answer)),
    }

    req = request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=60) as resp:
            return 200 <= resp.status < 300
    except error.URLError as exc:
        print(f"[n8n notifier] Webhook unreachable ({webhook_url}): {exc}")
        return False
    except Exception as exc:
        print(f"[n8n notifier] Error: {exc}")
        return False
