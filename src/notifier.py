import os
import smtplib
from email.message import EmailMessage
from pathlib import Path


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


def send_ticket_email(
    to_email: str,
    ticket_id: str,
    stage: str,
    question: str,
    answer: str,
    status: str,
) -> bool:
    _load_env()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "").strip()
    recipient = (to_email or smtp_user or "afeefaizma@gmail.com").strip()

    if not smtp_user or not smtp_pass or "your_16_char" in smtp_pass or not recipient:
        return False

    msg = EmailMessage()
    msg["Subject"] = f"[Campus Helpdesk • {ticket_id}] {stage}"
    msg["From"] = f"Campus Policy Helpdesk <{smtp_user}>"
    msg["To"] = recipient
    msg.set_content(
        f"Ticket ID : {ticket_id}\n"
        f"Status    : {status}\n"
        f"Question  : {question}\n\n"
        f"Response / Decision:\n{answer}\n\n"
        f"— Campus Policy & Circular Helpdesk"
    )

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True
    except Exception as exc:
        print(f"[notifier] Email skipped/failed: {exc}")
        return False
