
import base64
import re
from email.message import EmailMessage
from pathlib import Path

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

from app.config import SCOPES

TOKEN_FILE = Path("token.json")


def get_gmail_service():
    if not TOKEN_FILE.exists():
        raise RuntimeError(
            "Gmail is not connected. Run: python authorize_gmail.py"
        )

    creds = Credentials.from_authorized_user_file(
        str(TOKEN_FILE),
        SCOPES
    )

    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_FILE.write_text(
            creds.to_json(),
            encoding="utf-8"
        )

    if not creds.valid:
        raise RuntimeError(
            "Gmail token is invalid. Run: python authorize_gmail.py"
        )

    return build("gmail", "v1", credentials=creds)


def _decode_data(data: str) -> str:
    if not data:
        return ""

    decoded = base64.urlsafe_b64decode(
        data.encode("utf-8") + b"==="
    )

    return decoded.decode("utf-8", errors="replace")


def _extract_body(payload: dict) -> str:
    """Prefer text/plain; fall back to a basic HTML-to-text conversion."""

    plain_parts, html_parts = [], []

    def walk(part):
        mime = part.get("mimeType", "")
        body_data = (part.get("body") or {}).get("data")

        if body_data:
            content = _decode_data(body_data)

            if mime == "text/plain":
                plain_parts.append(content)

            elif mime == "text/html":
                html_parts.append(content)

        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)

    if plain_parts:
        return "\n".join(plain_parts).strip()

    if html_parts:
        html = "\n".join(html_parts)

        html = re.sub(
            r"(?is)<(script|style).*?>.*?</\1>",
            " ",
            html
        )

        html = re.sub(
            r"(?i)<br\s*/?>|</p>|</div>|</li>",
            "\n",
            html
        )

        return re.sub(
            r"<[^>]+>",
            " ",
            html
        ).replace("&nbsp;", " ").strip()

    return ""


def _message_to_dict(service, message_id: str) -> dict:
    msg = service.users().messages().get(
        userId="me",
        id=message_id,
        format="full"
    ).execute()

    payload = msg.get("payload", {})

    headers = {
        h["name"].lower(): h["value"]
        for h in payload.get("headers", [])
    }

    return {
        "id": message_id,
        "thread_id": msg.get("threadId", ""),
        "from": headers.get("from", ""),
        "to": headers.get("to", ""),
        "subject": headers.get("subject", "(no subject)"),
        "date": headers.get("date", ""),
        "snippet": msg.get("snippet", ""),
        "body": _extract_body(payload),
        "is_unread": "UNREAD" in msg.get("labelIds", []),
    }


def list_recent_emails(max_results: int = 10):
    service = get_gmail_service()

    result = service.users().messages().list(
        userId="me",
        maxResults=max_results,
        q="in:inbox"
    ).execute()

    output = []

    for item in result.get("messages", []):
        output.append(
            _message_to_dict(service, item["id"])
        )

    return output


def get_email(email_id: str):
    service = get_gmail_service()

    return _message_to_dict(
        service,
        email_id
    )


def send_email(to: str, subject: str, body: str):
    service = get_gmail_service()

    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    encoded = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode("utf-8")

    sent = service.users().messages().send(
        userId="me",
        body={"raw": encoded}
    ).execute()

    return {
        "id": sent.get("id"),
        "to": to,
        "subject": subject,
        "status": "sent"
    }


def trash_email(email_id: str):
    """Move an approved email to Gmail Trash."""

    if not email_id:
        raise ValueError("Email ID is required.")

    service = get_gmail_service()

    result = service.users().messages().trash(
        userId="me",
        id=email_id
    ).execute()

    return {
        "id": result.get("id"),
        "status": "moved_to_trash"
    }

