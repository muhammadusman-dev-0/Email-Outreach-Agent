import time
from email.utils import parseaddr

from app.gmail_service import list_recent_emails, get_gmail_service
from app.task_service import classify_cleanup_email
from app.database import (
    is_cleanup_email_scanned,
    save_cleanup_email,
    get_cleanup_statistics,
    list_pending_cleanup_emails,
    update_cleanup_email_status,
)


def get_own_email():
    """Return the connected Gmail account address."""
    service = get_gmail_service()
    profile = service.users().getProfile(userId="me").execute()
    email_address = profile.get("emailAddress", "").lower().strip()
    if not email_address:
        raise RuntimeError(
            "Could not identify your Gmail account. Inbox cleanup stopped for safety."
        )
    return email_address


def get_protection_reason(email_data, own_email):
    """Return a category/reason when an email must be protected from cleanup."""
    sender = email_data.get("from", email_data.get("sender", ""))
    subject = email_data.get("subject", "")
    sender_email = parseaddr(sender)[1].lower().strip()
    sender_domain = sender_email.split("@")[-1] if "@" in sender_email else ""
    subject_lower = subject.lower()

    if sender_email and sender_email == own_email:
        return "Important", "This email was sent from your own Gmail account."

    if (
        sender_domain == "linkedin.com"
        or sender_domain.endswith(".linkedin.com")
        or sender_domain == "linkedinmail.com"
        or sender_domain.endswith(".linkedinmail.com")
    ):
        return (
            "Useful",
            "LinkedIn notifications are protected because they may contain jobs, invitations or career opportunities.",
        )

    protected_subjects = (
        "new task found in your email",
        "daily agenda",
        "task reminder",
        "daily skill2startup",
        "skill2startup ai build plan",
    )
    if any(keyword in subject_lower for keyword in protected_subjects):
        return "Important", "This appears to be an agent-generated task or reminder email."

    return None


def protect_existing_suggestions(own_email):
    """Mark previously suggested emails as kept if they match protection rules."""
    protected_count = 0
    for item in list_pending_cleanup_emails():
        protection = get_protection_reason(
            {"from": item.get("sender", ""), "subject": item.get("subject", "")},
            own_email,
        )
        if protection:
            update_cleanup_email_status(item["email_id"], "kept")
            protected_count += 1
    return protected_count


def scan_inbox_for_cleanup(max_results: int = 50):
    """Classify recent inbox emails and save review suggestions; never deletes emails."""
    max_results = max(1, min(int(max_results), 50))
    own_email = get_own_email()
    previously_protected = protect_existing_suggestions(own_email)
    emails = list_recent_emails(max_results=max_results)

    new_scanned = 0
    unnecessary_found = 0
    protected_count = previously_protected
    errors = []
    processed_count = 0

    for email in emails:
        email_id = email.get("id")
        if not email_id or is_cleanup_email_scanned(email_id):
            continue

        try:
            protection = get_protection_reason(email, own_email)
            if protection:
                category, reason = protection
                result = {
                    "category": category,
                    "reason": reason,
                    "is_unnecessary": False,
                }
                status = "kept"
                protected_count += 1
            else:
                try:
                    result = classify_cleanup_email(email)
                except Exception as first_error:
                    error_text = str(first_error)
                    if "429" not in error_text and "RESOURCE_EXHAUSTED" not in error_text:
                        raise
                    print("Gemini rate limit reached. Waiting 55 seconds before one retry...")
                    time.sleep(55)
                    result = classify_cleanup_email(email)

                status = "pending_review" if result.get("is_unnecessary") else "kept"

            saved = save_cleanup_email(
                email_id=email_id,
                sender=email.get("from", ""),
                subject=email.get("subject", ""),
                email_date=email.get("date", ""),
                category=result.get("category", "Useful"),
                reason=result.get("reason", ""),
                status=status,
            )

            if saved:
                new_scanned += 1
                if status == "pending_review":
                    unnecessary_found += 1

            processed_count += 1
            print(f"Analyzed {processed_count}: {email.get('subject', 'No subject')}")

            # Gemini free-tier pacing. Protected messages do not call Gemini.
            if not protection:
                time.sleep(4)

        except Exception as exc:
            errors.append({"email_id": email_id, "error": str(exc)})
            print(f"Email analysis failed: {email_id}: {exc}")

    return {
        "new_scanned": new_scanned,
        "unnecessary_found": unnecessary_found,
        "protected": protected_count,
        "statistics": get_cleanup_statistics(),
        "errors": errors,
    }

