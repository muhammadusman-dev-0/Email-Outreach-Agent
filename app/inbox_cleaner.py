
import time
from email.utils import parseaddr

from app.gmail_service import (
    list_recent_emails,
    get_gmail_service,
)

from app.task_service import classify_cleanup_email

from app.database import (
    is_cleanup_email_scanned,
    save_cleanup_email,
    get_cleanup_statistics,
    list_pending_cleanup_emails,
    update_cleanup_email_status,
)


def get_own_email():
    """Get the email address of the connected Gmail account."""

    service = get_gmail_service()

    profile = service.users().getProfile(
        userId="me"
    ).execute()

    email_address = profile.get("emailAddress", "").lower().strip()

    if not email_address:
        raise RuntimeError(
            "Could not identify your Gmail account. "
            "Inbox cleanup stopped for safety."
        )

    return email_address


def get_protection_reason(email_data, own_email):
    """
    Protect personal emails, agent notifications and LinkedIn emails.
    Return a reason if the email should be kept.
    """

    sender = email_data.get("from", "")
    subject = email_data.get("subject", "")

    sender_email = parseaddr(sender)[1].lower().strip()
    sender_domain = (
        sender_email.split("@")[-1]
        if "@" in sender_email
        else ""
    )

    subject_lower = subject.lower()

    # Never suggest emails sent from the connected Gmail account.
    if sender_email and sender_email == own_email:
        return (
            "Important",
            "This email was sent from your own Gmail account."
        )

    # Protect LinkedIn notifications and career opportunities.
    if (
        sender_domain == "linkedin.com"
        or sender_domain.endswith(".linkedin.com")
        or sender_domain == "linkedinmail.com"
        or sender_domain.endswith(".linkedinmail.com")
    ):
        return (
            "Useful",
            "LinkedIn notifications are protected because they may "
            "contain jobs, invitations or career opportunities."
        )

    # Protect agent-generated task and reminder emails.
    protected_subjects = [
        "new task found in your email",
        "daily agenda",
        "task reminder",
        "daily skill2startup",
        "skill2startup ai build plan",
    ]

    if any(
        keyword in subject_lower
        for keyword in protected_subjects
    ):
        return (
            "Important",
            "This appears to be an agent-generated task or reminder email."
        )

    return None


def protect_existing_suggestions(own_email):
    """
    Move previously suggested but protected emails
    from pending_review to kept.
    """

    protected_count = 0

    pending_emails = list_pending_cleanup_emails()

    for email in pending_emails:
        protection = get_protection_reason(
            {
                "from": email["sender"],
                "subject": email["subject"],
            },
            own_email,
        )

        if protection:
            update_cleanup_email_status(
                email["email_id"],
                "kept",
            )

            protected_count += 1

    return protected_count


def scan_inbox_for_cleanup(max_results: int = 50):
    """
    Scan inbox and save AI classification results.
    No emails are deleted or modified.
    """

    # Identify the account before scanning.
    own_email = get_own_email()

    # Correct old false-positive suggestions.
    previously_protected = protect_existing_suggestions(
        own_email
    )

    emails = list_recent_emails(
        max_results=max_results
    )

    new_scanned = 0
    unnecessary_found = 0
    protected_count = previously_protected
    errors = []
    processed_count = 0

    for email in emails:

        email_id = email.get("id")

        if not email_id:
            continue

        if is_cleanup_email_scanned(email_id):
            continue

        try:
            # Deterministic protection before Gemini.
            protection = get_protection_reason(
                email,
                own_email,
            )

            if protection:
                category, reason = protection
                status = "kept"

                result = {
                    "category": category,
                    "reason": reason,
                    "is_unnecessary": False,
                }

                protected_count += 1

            else:
                # First Gemini attempt.
                try:
                    result = classify_cleanup_email(email)

                except Exception as first_error:

                    error_text = str(first_error)

                    if (
                        "429" not in error_text
                        and "RESOURCE_EXHAUSTED" not in error_text
                    ):
                        raise

                    print(
                        "Gemini rate limit reached. "
                        "Waiting 55 seconds..."
                    )

                    time.sleep(55)

                    # Retry once.
                    result = classify_cleanup_email(email)

                if result["is_unnecessary"]:
                    status = "pending_review"
                else:
                    status = "kept"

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

            print(
                f"Analyzed {processed_count}: "
                f"{email.get('subject', 'No subject')}"
            )

            # Stay below Gemini free-tier rate limits.
            if not protection:
                time.sleep(5)

        except Exception as exc:

            errors.append({
                "email_id": email_id,
                "error": str(exc),
            })

            print(
                f"Email analysis failed: {email_id}: {exc}"
            )

    return {
        "new_scanned": new_scanned,
        "unnecessary_found": unnecessary_found,
        "protected": protected_count,
        "statistics": get_cleanup_statistics(),
        "errors": errors,
    }


