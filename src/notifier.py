import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, request

CANONICAL_FOOTER = (
    "---\n"
    "This email was sent automatically with n8n\n"
    "https://n8n.io"
)

ESCALATION_STUDENT_MSG = (
    "Your enquiry has been forwarded to Academic Administration for manual review."
)
ESCALATION_EMAIL_MSG = (
    "Your enquiry could not be verified against the available campus policy documents "
    "and has been forwarded to Academic Administration for manual review."
)

_FOOTER_BLOCK_RE = re.compile(
    r"(?:\r?\n)?-{3,}\r?\nThis email was sent automatically with n8n\r?\nhttps://n8n\.io\s*",
    flags=re.IGNORECASE,
)
_ATTRIBUTION_LINE_RE = re.compile(
    r"(?:\r?\n)?This email was sent automatically with n8n(?:\r?\nhttps://n8n\.io)?\s*",
    flags=re.IGNORECASE,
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


def strip_footer_text(text: str) -> str:
    """Remove any n8n footer block or attribution lines while preserving body content."""
    if not text:
        return ""
    cleaned = _FOOTER_BLOCK_RE.sub("\n", str(text))
    cleaned = _ATTRIBUTION_LINE_RE.sub("\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def clean_markdown_plaintext(text: str) -> str:
    """Convert Markdown-formatted text into clean, readable plaintext without raw symbols."""
    if not text:
        return ""
    s = strip_footer_text(str(text))
    s = s.replace("\r\n", "\n").replace("\n", "\n")

    for stop in (
        "\n\nA2A Verdict:",
        "\nA2A Verdict:",
        "\n\nPassages:",
        "\nPassages:",
        "\n\nMissing Evidence:",
        "\nMissing Evidence:",
    ):
        if stop in s:
            s = s.split(stop, 1)[0]

    s = re.sub(r"\[[^\]]*\.md\s*\|[^\]]*\]\s*", "", s)

    cleaned_lines = []
    for raw_line in s.splitlines():
        line = raw_line.strip()
        if not line:
            if cleaned_lines and cleaned_lines[-1] != "":
                cleaned_lines.append("")
            continue
        line = re.sub(r"^[>\s#]+", "", line).strip()
        if len(line) >= 2 and line[0] == line[-1] and line[0] in ('"', "'"):
            line = line[1:-1].strip()
        line = re.sub(r"\*\*(.*?)\*\*", r"\1", line)
        line = re.sub(r"__(.*?)__", r"\1", line)
        line = re.sub(r"(?<!\w)\*(?!\s)(.*?)(?<!\s)\*(?!\w)", r"\1", line)
        line = line.replace("`", "")
        line = line.replace("*", "")
        line = re.sub(r"\.{2,}", ".", line)
        line = re.sub(r"!{2,}", "!", line)
        line = re.sub(r"\?{2,}", "?", line)
        line = re.sub(r"\s{2,}", " ", line).strip()
        if line:
            cleaned_lines.append(line)

    while cleaned_lines and cleaned_lines[-1] == "":
        cleaned_lines.pop()
    return "\n".join(cleaned_lines).strip()


def strip_raw_chunks_and_footers(text: str) -> str:
    return clean_markdown_plaintext(text)


def _ensure_sentence(text: str) -> str:
    s = clean_markdown_plaintext(text)
    if not s:
        return ""
    s = s[0].upper() + s[1:] if len(s) > 1 else s.upper()
    s = re.sub(r"[.!?]+$", "", s).strip()
    return f"{s}."


def format_student_decision(
    decision: str,
    staff_note: str = "",
    edited_answer: str = "",
    verified_answer: str = "",
) -> str:
    norm = (decision or "").strip().lower()
    cleaned_edit = clean_markdown_plaintext(edited_answer)
    cleaned_note = clean_markdown_plaintext(staff_note)
    cleaned_verified = clean_markdown_plaintext(verified_answer)

    ignore_phrases = (
        "verified & approved by academic administration",
        "your enquiry has been forwarded to academic administration",
        "your enquiry could not be verified against the available campus policy",
        "your enquiry has been approved by academic administration",
    )
    if any(p in cleaned_verified.lower() for p in ignore_phrases):
        cleaned_verified = ""
    if any(p in cleaned_edit.lower() for p in ignore_phrases):
        cleaned_edit = ""

    if norm in ("approve", "approved"):
        confirmation = "Your enquiry has been approved by Academic Administration."
        detail_parts = []
        if cleaned_edit:
            detail_parts.append(_ensure_sentence(cleaned_edit))
        elif cleaned_verified:
            detail_parts.append(_ensure_sentence(cleaned_verified))

        if cleaned_note:
            note_sentence = _ensure_sentence(cleaned_note)
            if not detail_parts or note_sentence.lower() != detail_parts[0].lower():
                detail_parts.append(note_sentence)

        if detail_parts:
            return confirmation + "\n" + "\n".join(detail_parts)
        return confirmation

    if not cleaned_note:
        return "Your enquiry has been reviewed and rejected by Academic Administration."

    note_lower = cleaned_note.lower()
    if note_lower in ("invalid", "invalid enquiry", "invalid query"):
        reason = "the submitted enquiry is invalid"
    elif "manual policy clarification" in note_lower or "clarification" in note_lower:
        reason = "the enquiry requires manual policy clarification"
    else:
        reason_body = re.sub(r"[.!?]+$", "", cleaned_note).strip()
        if reason_body:
            reason_body = reason_body[0].lower() + reason_body[1:]
        reason = reason_body

    return f"Your enquiry has been reviewed and rejected by Academic Administration because {reason}."


def normalize_email_footer(body: str) -> str:
    """Ensure any full email preview ends with CANONICAL_FOOTER appearing exactly once."""
    base = strip_footer_text(body)
    return f"{base}\n\n{CANONICAL_FOOTER}" if base else CANONICAL_FOOTER


def sanitize_answer(text: str, status: str = "") -> str:
    st = (status or "").strip().lower()
    if st == "awaiting_human_approval":
        return ESCALATION_EMAIL_MSG
    cleaned = clean_markdown_plaintext(text)
    if not cleaned:
        return ESCALATION_EMAIL_MSG if st == "awaiting_human_approval" else "No response recorded."
    return cleaned


def build_email_body(ticket_id: str, stage: str, status: str, question: str, answer: str) -> str:
    clean_q = (question or "").replace(" [via-n8n]", "").strip()
    clean_a = sanitize_answer(answer, status=status)
    raw_body = (
        f"Ticket ID: {ticket_id}\n"
        f"Stage: {stage}\n"
        f"Status: {status}\n\n"
        f"Question:\n"
        f"{clean_q}\n\n"
        f"Response / Staff Decision:\n"
        f"{clean_a}"
    )
    return normalize_email_footer(raw_body)


def compute_event_key(ticket_id: str, stage: str, status: str, answer: str) -> str:
    clean_a = sanitize_answer(answer, status=status)
    payload_str = f"{ticket_id.strip()}|{stage.strip()}|{status.strip()}|{clean_a}"
    digest = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()[:16]
    return f"{ticket_id.strip()}:{status.strip()}:{digest}"


def _already_delivered(event_key: str) -> bool:
    log_path = Path("data/sent_emails.jsonl")
    if not log_path.exists():
        return False
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            if row.get("event_key") == event_key and row.get("delivered") is True:
                return True
        except json.JSONDecodeError:
            continue
    return False


def _record_delivery(
    event_key: str,
    to_email: str,
    ticket_id: str,
    stage: str,
    status: str,
    question: str,
    answer: str,
    delivered: bool,
) -> None:
    out = Path("data/sent_emails.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_key": event_key,
        "to": to_email,
        "subject": f"[Campus Helpdesk] {stage} ({ticket_id})",
        "ticket_id": ticket_id,
        "stage": stage,
        "status": status,
        "question": question,
        "answer": answer,
        "delivered": delivered,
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
    if "[via-n8n]" in (question or ""):
        return False

    clean_q = (question or "").replace(" [via-n8n]", "").strip()
    clean_a = sanitize_answer(answer, status=status)
    recipient = (to_email or "izzspamzfrr@gmail.com").strip() or "izzspamzfrr@gmail.com"
    tid = (ticket_id or "TICKET").strip()
    stg = (stage or "Ticket Update").strip()
    st = (status or "updated").strip()

    event_key = compute_event_key(tid, stg, st, clean_a)
    if _already_delivered(event_key):
        print(f"[n8n notifier] Duplicate event suppressed: {event_key}")
        return True

    webhook_url = os.getenv(
        "N8N_EMAIL_WEBHOOK_URL",
        "http://127.0.0.1:5678/webhook/campus-enquiry",
    ).strip()

    payload = {
        "event_key": event_key,
        "student_email": recipient,
        "question": f"{clean_q} [via-n8n]",
        "ticket_id": tid,
        "stage": stg,
        "status": st,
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
            _record_delivery(event_key, recipient, tid, stg, st, clean_q, clean_a, ok)
            print(f"[n8n notifier] {tid} | event={event_key} | stage={stg} -> HTTP {resp.status}")
            return ok
    except error.HTTPError as exc:
        _record_delivery(event_key, recipient, tid, stg, st, clean_q, clean_a, False)
        print(
            f"[n8n notifier] EMAIL NOT SENT for {tid}: n8n answered HTTP {exc.code}. "
            "The Gmail login has probably expired: open n8n > Credentials > Gmail account and reconnect it."
        )
        return False
    except error.URLError as exc:
        _record_delivery(event_key, recipient, tid, stg, st, clean_q, clean_a, False)
        print(f"[n8n notifier] Webhook unreachable ({webhook_url}) for {tid}: {exc}")
        return False
    except Exception as exc:
        _record_delivery(event_key, recipient, tid, stg, st, clean_q, clean_a, False)
        print(f"[n8n notifier] Error for {tid}: {exc}")
        return False
