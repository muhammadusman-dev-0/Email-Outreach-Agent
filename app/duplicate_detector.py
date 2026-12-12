import re
from email.utils import parseaddr

from app.database import list_pending_cleanup_emails


def normalize_subject(subject):
    """Normalize subjects by removing repeated reply/forward prefixes."""
    subject = str(subject or "").lower().strip()
    while True:
        cleaned = re.sub(r"^(re|fw|fwd)\s*:\s*", "", subject, flags=re.IGNORECASE)
        if cleaned == subject:
            break
        subject = cleaned
    return " ".join(subject.split())


def get_pending_duplicate_groups():
    """Group pending suggestions by sender and normalized subject."""
    groups = {}
    for item in list_pending_cleanup_emails():
        sender = parseaddr(item.get("sender", ""))[1].lower().strip()
        subject = normalize_subject(item.get("subject", ""))
        if not sender or not subject:
            continue

        key = (sender, subject)
        if key not in groups:
            groups[key] = {
                "sender": item.get("sender", ""),
                "subject": item.get("subject", ""),
                "email_ids": [],
                "emails": [],
            }
        groups[key]["email_ids"].append(item["email_id"])
        groups[key]["emails"].append(item)

    return [group for group in groups.values() if len(group["email_ids"]) >= 2]

