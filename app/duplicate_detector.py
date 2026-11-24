
import re
from email.utils import parseaddr

from app.database import list_pending_cleanup_emails


def normalize_subject(subject):
    """Normalize email subjects to detect repeated messages."""

    subject = str(subject or "").lower().strip()

    # Remove repeated reply/forward prefixes.
    while True:
        cleaned = re.sub(
            r"^(re|fw|fwd)\s*:\s*",
            "",
            subject,
            flags=re.IGNORECASE,
        )

        if cleaned == subject:
            break

        subject = cleaned

    return " ".join(subject.split())


def get_pending_duplicate_groups():
    """
    Group pending cleanup suggestions by sender and subject.
    Only groups with at least two pending emails are returned.
    """

    pending = list_pending_cleanup_emails()

    groups = {}

    for item in pending:

        sender = parseaddr(
            item.get("sender", "")
        )[1].lower().strip()

        subject = normalize_subject(
            item.get("subject", "")
        )

        if not sender or not subject:
            continue

        key = (sender, subject)

        if key not in groups:
            groups[key] = {
                "sender": item["sender"],
                "subject": item["subject"],
                "email_ids": [],
                "emails": [],
            }

        groups[key]["email_ids"].append(
            item["email_id"]
        )

        groups[key]["emails"].append(item)

    return [
        group
        for group in groups.values()
        if len(group["email_ids"]) >= 2
    ]


