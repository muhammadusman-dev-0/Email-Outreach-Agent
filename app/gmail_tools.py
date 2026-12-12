from agents import function_tool

from app.gmail_service import (
    list_recent_emails,
    get_email,
    create_gmail_draft,
    send_gmail_draft,
    send_email,
    trash_email,
)
from app.database import create_draft, get_draft, list_drafts, mark_draft_sent


@function_tool
def get_recent_emails(max_results: int = 5) -> list:
    """Get recent emails from the Gmail inbox."""
    return list_recent_emails(max(1, min(max_results, 20)))


@function_tool
def read_email(email_id: str) -> dict:
    """Read complete details of a Gmail email."""
    return get_email(email_id)


@function_tool
def create_outreach_draft(
    recipient_email: str,
    recipient_name: str,
    company: str,
    context: str,
    goal: str,
    subject: str,
    body: str,
) -> dict:
    """Create a real unsent Gmail draft and store its ID in MailPilot."""
    if not recipient_email or "@" not in recipient_email:
        raise ValueError("A valid recipient email is required.")
    if not subject or not subject.strip() or not body or not body.strip():
        raise ValueError("Email subject and body are required.")

    gmail_result = create_gmail_draft(recipient_email, subject.strip(), body.strip())
    gmail_draft_id = gmail_result.get("gmail_draft_id")
    if not gmail_draft_id:
        raise RuntimeError("Gmail did not return a Draft ID; local record was not created.")

    try:
        local_draft_id = create_draft(
            recipient_email,
            recipient_name or "",
            company or "",
            subject.strip(),
            body.strip(),
            context or "",
            gmail_draft_id=gmail_draft_id,
        )
    except Exception as exc:
        raise RuntimeError(
            "Gmail draft exists but MailPilot could not save its database record. "
            f"Gmail Draft ID: {gmail_draft_id}. Check Gmail Drafts before retrying."
        ) from exc

    return {
        "draft_id": local_draft_id,
        "gmail_draft_id": gmail_draft_id,
        "recipient_email": recipient_email,
        "subject": subject.strip(),
        "status": "pending_review",
        "message": "Saved in Gmail Drafts and MailPilot. Not sent; approval is required.",
    }


@function_tool
def get_saved_drafts() -> list:
    """List outreach drafts saved in MailPilot."""
    return list_drafts()


@function_tool
def read_saved_draft(draft_id: int) -> dict:
    """Read a saved outreach draft by its MailPilot ID."""
    draft = get_draft(draft_id)
    return draft if draft else {"error": "Draft not found"}


@function_tool(needs_approval=True)
def send_saved_outreach_draft(draft_id: int) -> dict:
    """Send the exact Gmail draft only after human approval."""
    draft = get_draft(draft_id)
    if not draft:
        raise ValueError("Draft not found.")
    if draft.get("status") != "pending_review":
        raise ValueError(f"Draft cannot be sent. Current status: {draft.get('status')}")

    gmail_draft_id = draft.get("gmail_draft_id")
    if not gmail_draft_id:
        raise ValueError(
            "This is an older MailPilot-only draft and has no Gmail Draft ID. "
            "It was NOT sent. Create a new Gmail-backed draft first."
        )

    result = send_gmail_draft(gmail_draft_id)
    gmail_message_id = result.get("id")
    if not gmail_message_id:
        raise RuntimeError("Gmail did not confirm sending the existing draft.")

    updated = mark_draft_sent(draft_id, gmail_message_id)
    if not updated:
        raise RuntimeError(
            "Gmail confirmed sending, but MailPilot could not update its status. "
            "Check Gmail Sent before retrying."
        )
    return {
        "draft_id": draft_id,
        "gmail_draft_id": gmail_draft_id,
        "status": "sent",
        "to": draft["recipient_email"],
        "gmail_message_id": gmail_message_id,
    }


@function_tool(needs_approval=True)
def send_gmail_email(to: str, subject: str, body: str) -> dict:
    """Send a new direct Gmail email only after human approval."""
    if not to or "@" not in to:
        raise ValueError("A valid recipient email is required.")
    if not subject or not subject.strip() or not body or not body.strip():
        raise ValueError("Subject and body are required.")
    return send_email(to, subject.strip(), body.strip())


@function_tool(needs_approval=True)
def move_email_to_trash(email_id: str) -> dict:
    """Move a Gmail email to Trash only after human approval."""
    if not email_id:
        raise ValueError("Email ID is required.")
    return trash_email(email_id)

