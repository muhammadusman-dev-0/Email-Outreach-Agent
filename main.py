

from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, EmailStr, Field

from app.config import REMINDER_EMAIL, GEMINI_MODEL

from app.database import (
    init_db,
    create_task,
    list_tasks,
    complete_task,
    create_draft,
    get_draft,
    list_drafts,
    mark_draft_sent,
)

from app.gmail_service import (
    list_recent_emails,
    get_email,
    create_gmail_draft,
    send_gmail_draft,
    send_email,
)

from app.ai_service import (
    analyze_email,
    generate_outreach,
)

from app.agent import run_agent

from app.scheduler import (
    start_scheduler,
    stop_scheduler,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(
    title="Email Outreach Agent API",
    description="Gmail + OpenAI Agents SDK + Gemini AI outreach assistant with human approval.",
    version="3.0.0",
    lifespan=lifespan,
)


class TaskInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_at: str


class EmailInput(BaseModel):
    to: EmailStr
    subject: str = Field(min_length=1, max_length=250)
    body: str = Field(min_length=1)
    approved: bool = False


class OutreachInput(BaseModel):
    recipient_email: EmailStr
    recipient_name: str = ""
    company: str = ""
    context: str = Field(
        min_length=10,
        description="Verified details about the recipient or reason for contacting them",
    )
    goal: str = Field(
        min_length=3,
        description="What you want to achieve with this email",
    )
    tone: str = "professional and friendly"
    language: str = "English"


class ApprovalInput(BaseModel):
    approved: bool = False


class AgentChatInput(BaseModel):
    message: str = Field(min_length=2, max_length=5000)


@app.get("/")
def root():
    return {
        "message": "Email Outreach Agent is running",
        "docs": "/docs",
        "agent": "/agent/chat",
    }


@app.get("/health")
def health():
    return {
        "status": "ok",
        "gmail_reminder_address_configured": bool(REMINDER_EMAIL),
        "gemini_model": GEMINI_MODEL,
        "agent_framework": "OpenAI Agents SDK",
        "model_provider": "Google Gemini",
    }


@app.post("/agent/chat")
async def agent_chat(data: AgentChatInput):
    try:
        response = await run_agent(data.message)

        return {
            "status": "success",
            "response": response,
        }

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


@app.get("/emails")
def emails(limit: int = 10):
    try:
        safe_limit = max(1, min(limit, 25))
        return {
            "emails": list_recent_emails(max_results=safe_limit)
        }

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/emails/{email_id}")
def email_detail(email_id: str):
    try:
        return get_email(email_id)

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/emails/{email_id}/analyze")
def analyze_received_email(email_id: str):
    try:
        email_data = get_email(email_id)

        return {
            "email_id": email_id,
            "analysis": analyze_email(email_data),
        }

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/emails/send")
def email_send(data: EmailInput):
    if not data.approved:
        raise HTTPException(
            status_code=400,
            detail="Approval required. Review the email and set approved=true.",
        )

    try:
        return send_email(
            str(data.to),
            data.subject,
            data.body,
        )

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/outreach/generate")
def outreach_generate(data: OutreachInput):
    try:
        generated = generate_outreach(
            recipient_name=data.recipient_name,
            recipient_email=str(data.recipient_email),
            company=data.company,
            context=data.context,
            goal=data.goal,
            tone=data.tone,
            language=data.language,
        )

        gmail_result = create_gmail_draft(
            str(data.recipient_email),
            generated["subject"],
            generated["body"],
        )
        gmail_draft_id = gmail_result.get("gmail_draft_id")
        if not gmail_draft_id:
            raise RuntimeError("Gmail did not return a Draft ID.")

        try:
            draft_id = create_draft(
                str(data.recipient_email),
                data.recipient_name,
                data.company,
                generated["subject"],
                generated["body"],
                data.context,
                gmail_draft_id=gmail_draft_id,
            )
        except Exception as exc:
            raise RuntimeError(
                "Gmail draft was created but the MailPilot database record failed. "
                f"Gmail Draft ID: {gmail_draft_id}. Check Gmail Drafts before retrying."
            ) from exc

        return {
            "draft_id": draft_id,
            "gmail_draft_id": gmail_draft_id,
            "status": "pending_review",
            "recipient_email": str(data.recipient_email),
            "subject": generated["subject"],
            "body": generated["body"],
            "message": "Draft saved in Gmail and MailPilot. It has NOT been sent.",
        }

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/outreach/drafts")
def outreach_drafts():
    return {"drafts": list_drafts()}


@app.get("/outreach/drafts/{draft_id}")
def outreach_draft_detail(draft_id: int):
    draft = get_draft(draft_id)

    if not draft:
        raise HTTPException(
            status_code=404,
            detail="Draft not found",
        )

    return draft


@app.post("/outreach/drafts/{draft_id}/send")
def send_outreach_draft(
    draft_id: int,
    approval: ApprovalInput,
):
    if not approval.approved:
        raise HTTPException(
            status_code=400,
            detail="Human approval required. Set approved=true after reviewing the draft.",
        )

    draft = get_draft(draft_id)

    if not draft:
        raise HTTPException(
            status_code=404,
            detail="Draft not found",
        )

    if draft["status"] == "sent":
        raise HTTPException(
            status_code=409,
            detail="This draft has already been sent.",
        )

    if draft["status"] not in ("pending_review", "approved"):
        raise HTTPException(
            status_code=409,
            detail="This draft is not available for sending.",
        )

    try:
        gmail_draft_id = draft.get("gmail_draft_id")
        if not gmail_draft_id:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This is an older MailPilot-only draft with no Gmail Draft ID. "
                    "It was NOT sent. Create a new draft first."
                ),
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
            "gmail_message_id": gmail_message_id,
            "to": draft["recipient_email"],
        }

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/tasks")
def add_task(data: TaskInput):
    try:
        datetime.fromisoformat(data.due_at)

    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="due_at must be ISO format, e.g. 2026-11-24T09:00",
        )

    task_id = create_task(
        data.title,
        data.due_at,
    )

    return {
        "id": task_id,
        "title": data.title,
        "due_at": data.due_at,
        "status": "pending",
    }


@app.get("/tasks")
def tasks():
    return {"tasks": list_tasks()}


@app.patch("/tasks/{task_id}/complete")
def finish_task(task_id: int):
    if not complete_task(task_id):
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    return {
        "id": task_id,
        "status": "completed",
    }

