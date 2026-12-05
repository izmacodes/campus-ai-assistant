import json
import os
from datetime import datetime, timezone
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


def _clean_email_answer(text: str) -> str:
    if not text:
        return ""
    for marker in (
        "\n\nA2A Verdict:", "\nA2A Verdict:",
        "\n\nPassages:", "\nPassages:",
        "\n\nMissing Evidence:", "\nMissing Evidence:",
    ):
        if marker in text:
            head = text.split(marker, 1)[0].strip()
            if head:
                text = head
    return text.strip()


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
    clean_a = _clean_email_answer(answer)
    recipient = (to_email or "izzspamzfrr@gmail.com").strip()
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
        "ticket_id": ticket_id,
        "stage": stage,
        "status": status,
        "answer": clean_a,
    }

    req = request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=12) as resp:
            ok = 200 <= resp.status < 300
            print(f"[n8n notifier] {ticket_id} ({stage}) -> HTTP {resp.status} (ok={ok})")
            return ok
    except error.URLError as exc:
        print(f"[n8n notifier] Webhook unreachable ({webhook_url}): {exc}")
        return False
    except Exception as exc:
        print(f"[n8n notifier] Error ({webhook_url}): {exc}")
        return False
