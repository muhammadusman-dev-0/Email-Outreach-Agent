



import json
import chainlit as cl

from app.database import (
    init_db,
    create_task,
    list_tasks,
    complete_task,
    create_draft,
    get_draft,
    list_drafts,
    mark_draft_sent,
    list_pending_email_tasks,
    get_monitored_email,
    update_monitored_email_status,
    list_pending_cleanup_emails,
    get_cleanup_email,
    update_cleanup_email_status,
    get_cleanup_statistics,
)

from app.gmail_service import (
    list_recent_emails,
    get_email,
    create_gmail_draft,
    send_gmail_draft,
    trash_email,
)

from app.task_service import (
    extract_task,
    extract_email_task,
)

from app.ai_service import generate_outreach
from app.scheduler import start_scheduler
from app.inbox_cleaner import scan_inbox_for_cleanup
from app.duplicate_detector import get_pending_duplicate_groups
from app.agent import run_agent


# ==========================================
# START APPLICATION
# ==========================================


@cl.on_chat_start
async def start():
    init_db()
    start_scheduler()
    cl.user_session.set("agent_history", [])
    cl.user_session.set("agent_conversation_active", False)

    await cl.Message(
        content=(
            "# 🚀 MailPilot AI\n\n"
            "### Your Intelligent Email Outreach & Management Assistant\n\n"
            "Assalam-o-Alaikum! Welcome to MailPilot AI.\n\n"
            "I help you manage your Gmail workflow, create "
            "professional outreach emails, organize tasks "
            "and keep your inbox clean.\n\n"
            "---\n\n"
            "## ✨ What I Can Do\n\n"
            "- **Email Outreach:** Generate personalized professional emails.\n"
            "- **Gmail Management:** Read and organize your emails.\n"
            "- **Draft Management:** Review and manage saved drafts.\n"
            "- **Human Approval:** Review emails before sending.\n"
            "- **Task Management:** Create tasks and reminders.\n"
            "- **Inbox Cleanup:** Identify unnecessary and duplicate emails.\n\n"
            "---\n\n"
            "## 📌 Quick Commands\n\n"
            "| Command | Description |\n"
            "|---|---|\n"
            "| `/draft` | Create an outreach email |\n"
            "| `/drafts` | View saved drafts |\n"
            "| `/emails` | View recent Gmail emails |\n"
            "| `/tasks` | View pending tasks |\n"
            "| `/cleanup` | Scan your inbox |\n"
            "| `/cleanup-review` | Review cleanup suggestions |\n"
            "| `/help` | View all commands |\n\n"
            "---\n\n"
            "**Powered by Google Gemini, OpenAI Agents SDK & Chainlit.**\n\n"
            "Your emails. Your approval. Your control."
        )
    ).send()


# ==========================================
# AGENT CONVERSATION HELPERS
# ==========================================

def is_outreach_request(user_text: str) -> bool:
    """Detect email-draft requests before task/reminder extraction."""
    text = user_text.lower()
    keywords = (
    "email draft", "draft email", "outreach email",
    "generate an email", "generate email",
    "write an email", "write email",
    "application email", "internship application",
    "apply for", "recipient:", "subject:",
    "approve draft", "i approve",
    "send existing gmail draft",
    "send the exact existing",
)
    return any(keyword in text for keyword in keywords)


async def run_agent_with_history(user_text: str):
    """Pass recent conversation context to the Agent on every turn."""
    history = cl.user_session.get("agent_history") or []
    previous = [
        f"{item.get('role', 'User')}: {item.get('content', '')}"
        for item in history[-12:]
    ]
    previous.append(f"User: {user_text}")

    agent_input = (
        "Conversation context (use previously supplied details; do not ask "
        "for them again):\n\n" + "\n".join(previous)
    )

    response = await run_agent(
        agent_input,
        approval_handler=chainlit_approval_handler,
    )
    response_text = str(response)

    history.extend([
        {"role": "User", "content": user_text},
        {"role": "Assistant", "content": response_text},
    ])
    cl.user_session.set("agent_history", history[-16:])

    lowered = response_text.lower()
    if "gmail draft id" in lowered and "draft" in lowered:
        cl.user_session.set("agent_conversation_active", False)
    else:
        cl.user_session.set("agent_conversation_active", True)

    return response_text


# ==========================================
# OUTREACH CONVERSATION
# ==========================================

async def handle_outreach_input(user_text):

    flow = cl.user_session.get("outreach_flow")

    if not flow:
        return

    step = flow["step"]
    data = flow["data"]

    if step == "recipient_name":

        data["recipient_name"] = user_text
        flow["step"] = "recipient_email"

        await cl.Message(
            content="Enter recipient's email address:"
        ).send()

        return

    if step == "recipient_email":

        if "@" not in user_text or "." not in user_text:
            await cl.Message(
                content="Please enter a valid email address."
            ).send()
            return

        data["recipient_email"] = user_text
        flow["step"] = "company"

        await cl.Message(
            content="Enter company name (or type None):"
        ).send()

        return

    if step == "company":

        data["company"] = (
            "" if user_text.lower() == "none" else user_text
        )

        flow["step"] = "context"

        await cl.Message(
            content=(
                "Tell me why you want to contact this person.\n\n"
                "Example: I saw their company is hiring Python developers."
            )
        ).send()

        return

    if step == "context":

        data["context"] = user_text
        flow["step"] = "goal"

        await cl.Message(
            content=(
                "What is your goal?\n\n"
                "Example: I want to apply for a Python internship."
            )
        ).send()

        return

    if step == "goal":

        data["goal"] = user_text

        await cl.Message(
            content="Gemini is generating your personalized outreach email..."
        ).send()

        result = generate_outreach(
            recipient_name=data["recipient_name"],
            recipient_email=data["recipient_email"],
            company=data["company"],
            context=data["context"],
            goal=data["goal"],
        )

        subject = result.get("subject", "").strip()
        body = result.get("body", "").strip()

        if not subject or not body:
            raise ValueError(
                "Gemini returned an empty email. Please try again."
            )

        # Create the actual Gmail draft first. This does NOT send the email.
        gmail_result = create_gmail_draft(
            data["recipient_email"],
            subject,
            body,
        )
        gmail_draft_id = gmail_result.get("gmail_draft_id")
        if not gmail_draft_id:
            raise RuntimeError("Gmail did not return a Draft ID. No MailPilot draft was saved.")

        try:
            draft_id = create_draft(
                recipient_email=data["recipient_email"],
                recipient_name=data["recipient_name"],
                company=data["company"],
                subject=subject,
                body=body,
                context=data["context"],
                gmail_draft_id=gmail_draft_id,
            )
        except Exception as exc:
            raise RuntimeError(
                "Gmail draft was created but MailPilot could not save its record. "
                f"Gmail Draft ID: {gmail_draft_id}. Check Gmail Drafts before retrying."
            ) from exc

        cl.user_session.set("outreach_flow", None)

        await cl.Message(
            content=(
                "# Outreach Draft Generated!\n\n"
                f"**MailPilot Draft ID:** {draft_id}\n\n"
                f"**Gmail Draft ID:** `{gmail_draft_id}`\n\n"
                f"**To:** {data['recipient_email']}\n\n"
                f"**Company:** {data['company'] or 'Not provided'}\n\n"
                f"**Subject:** {subject}\n\n"
                "## Email Body\n\n"
                f"{body}\n\n"
                "---\n\n"
                "Your draft has been saved. It has NOT been sent.\n\n"
                "Review it and approve if you want to send it."
            ),
            actions=[
                cl.Action(
                    name="send_outreach_draft",
                    label="Approve & Send",
                    payload={"draft_id": draft_id},
                ),
                cl.Action(
                    name="keep_outreach_draft",
                    label="Keep as Draft",
                    payload={"draft_id": draft_id},
                ),
            ],
        ).send()


# ==========================================
# AGENT TOOL HUMAN APPROVAL
# ==========================================

async def chainlit_approval_handler(interruption):
    """Ask the user before an Agents SDK tool marked needs_approval runs."""

    tool_name = getattr(interruption, "tool_name", None) or "Sensitive action"
    tool_arguments = getattr(interruption, "arguments", None) or "{}"

    try:
        parsed_arguments = (
            json.loads(tool_arguments)
            if isinstance(tool_arguments, str)
            else tool_arguments
        )
        formatted_arguments = json.dumps(
            parsed_arguments,
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    except (TypeError, ValueError):
        formatted_arguments = str(tool_arguments)

    approval = await cl.AskActionMessage(
        content=(
            "## Human approval required\n\n"
            f"**Action:** `{tool_name}`\n\n"
            "**Requested details:**\n"
            f"```json\n{formatted_arguments}\n```\n\n"
            "This action will only run if you approve it."
        ),
        actions=[
            cl.Action(
                name="approve_agent_tool",
                label="Approve action",
                payload={"approved": True},
            ),
            cl.Action(
                name="reject_agent_tool",
                label="Reject action",
                payload={"approved": False},
            ),
        ],
        timeout=120,
        raise_on_timeout=False,
    ).send()

    return bool(
        approval
        and approval.get("payload", {}).get("approved") is True
    )


# ==========================================
# MAIN MESSAGE HANDLER
# ==========================================

@cl.on_message
async def handle_message(message: cl.Message):

    user_text = message.content.strip()

    try:

        # CANCEL
        if user_text.lower() == "/cancel":

            cl.user_session.set("outreach_flow", None)
            cl.user_session.set("agent_conversation_active", False)
            cl.user_session.set("agent_history", [])

            await cl.Message(
                content="Current operation cancelled."
            ).send()

            return

        # CONTINUE OUTREACH
        if cl.user_session.get("outreach_flow"):

            await handle_outreach_input(user_text)
            return

        # HELP
        if user_text.lower() == "/help":

            await cl.Message(
                content=(
                    "## Available Commands\n\n"
                    "`/tasks` - View pending tasks\n\n"
                    "`/complete 1` - Complete task ID 1\n\n"
                    "`/emails` - View recent Gmail emails\n\n"
                    "`/email-task EMAIL_ID` - Analyze email for tasks\n\n"
                    "`/email-reviews` - Review automatically detected tasks\n\n"
                    "`/draft` - Generate outreach email\n\n"
                    "`/drafts` - View saved outreach drafts\n\n"
                    "`/send ID` - Review and approve draft\n\n"
                    "`/cleanup` - Scan inbox for unnecessary emails\n\n"
                    "`/cleanup-review` - Review cleanup suggestions\n\n"
                    "`/cleanup-stats` - View cleanup statistics\n\n"
                    "`/cleanup-duplicates` - Find repeated cleanup suggestions\n\n"
                    "`/cancel` - Cancel current operation\n\n"
                    "Or simply type your task in normal language."
                )
            ).send()

            return

        # ======================================
        # INBOX CLEANUP SCAN
        # ======================================

        if user_text.lower() == "/cleanup":

            await cl.Message(
                content=(
                    "## Inbox Cleanup Started\n\n"
                    "Gemini is analyzing your recent inbox emails.\n\n"
                    "This may take some time because emails are "
                    "analyzed carefully to avoid marking important "
                    "messages as unnecessary."
                )
            ).send()

            result = scan_inbox_for_cleanup(20)

            stats = result.get(
                "statistics",
                get_cleanup_statistics()
            )

            output = (
                "# Inbox Scan Completed\n\n"
                f"**New emails analyzed:** {result.get('new_scanned', 0)}\n\n"
                f"**Unnecessary emails identified:** "
                f"{result.get('unnecessary_found', 0)}\n\n"
                f"**Waiting for your approval:** "
                f"{stats.get('pending_review', 0)}\n\n"
                "---\n\n"
                "No emails were deleted during this scan.\n\n"
                "Use `/cleanup-review` to review suggestions."
            )

            errors = result.get("errors", [])

            if errors:
                output += (
                    f"\n\n**Warnings:** {len(errors)} email(s) "
                    "could not be analyzed. They were not deleted."
                )

            await cl.Message(content=output).send()

            return

        # ======================================
        # REVIEW CLEANUP SUGGESTIONS
        # ======================================

        if user_text.lower() == "/cleanup-review":

            pending = list_pending_cleanup_emails()

            if not pending:

                await cl.Message(
                    content=(
                        "## Inbox Cleanup Review\n\n"
                        "No emails are waiting for approval.\n\n"
                        "Use `/cleanup` to scan your inbox."
                    )
                ).send()

                return

            await cl.Message(
                content=(
                    "# Inbox Cleanup Review\n\n"
                    f"Found **{len(pending)}** email(s) "
                    "suggested for cleanup.\n\n"
                    "Review each email. Only approved emails "
                    "will be moved to Gmail Trash."
                )
            ).send()

            for item in pending:

                await cl.Message(
                    content=(
                        "## Suggested Unnecessary Email\n\n"
                        f"**Sender:** {item['sender']}\n\n"
                        f"**Subject:** {item['subject']}\n\n"
                        f"**Date:** {item['email_date']}\n\n"
                        f"**Category:** {item['category']}\n\n"
                        f"**Gemini's Reason:** {item['reason']}\n\n"
                        "---\n\n"
                        "Do you approve moving this email to Gmail Trash?"
                    ),
                    actions=[
                        cl.Action(
                            name="approve_cleanup_email",
                            label="Approve & Move to Trash",
                            payload={
                                "email_id": item["email_id"]
                            },
                        ),
                        cl.Action(
                            name="keep_cleanup_email",
                            label="Keep Email",
                            payload={
                                "email_id": item["email_id"]
                            },
                        ),
                    ],
                ).send()

            return

        # ======================================
        # CLEANUP STATISTICS
        # ======================================

        if user_text.lower() == "/cleanup-stats":

            stats = get_cleanup_statistics()

            await cl.Message(
                content=(
                    "# Inbox Cleanup Statistics\n\n"
                    f"**Emails analyzed:** "
                    f"{stats.get('total_scanned', 0)}\n\n"
                    f"**Waiting for approval:** "
                    f"{stats.get('pending_review', 0)}\n\n"
                    f"**Moved to Gmail Trash:** "
                    f"{stats.get('moved_to_trash', 0)}\n\n"
                    f"**Kept emails:** "
                    f"{stats.get('kept', 0)}\n\n"
                    f"**Failed operations:** "
                    f"{stats.get('failed', 0)}\n\n"
                    "---\n\n"
                    "Emails are only moved to Trash after your approval."
                )
            ).send()

            return

        # ======================================
        # FIND DUPLICATE CLEANUP SUGGESTIONS
        # ======================================

        if user_text.lower() == "/cleanup-duplicates":

            groups = get_pending_duplicate_groups()

            if not groups:

                await cl.Message(
                    content=(
                        "# Duplicate Email Detection\n\n"
                        "No duplicate cleanup suggestions found.\n\n"
                        "Duplicates are grouped using the same sender "
                        "email address and normalized subject."
                    )
                ).send()

                return

            total_emails = sum(
                len(group["email_ids"])
                for group in groups
            )

            await cl.Message(
                content=(
                    "# Duplicate Email Detection\n\n"
                    f"**Duplicate groups found:** {len(groups)}\n\n"
                    f"**Emails inside these groups:** {total_emails}\n\n"
                    "Review each group carefully. Group approval "
                    "moves every pending email in that group to Gmail Trash.\n\n"
                    "**Note:** Same sender and subject does not always "
                    "mean identical email content."
                )
            ).send()

            for index, group in enumerate(groups, start=1):

                email_ids = group["email_ids"]

                await cl.Message(
                    content=(
                        f"## Duplicate Group {index}\n\n"
                        f"**Sender:** {group['sender']}\n\n"
                        f"**Subject:** {group['subject']}\n\n"
                        f"**Matching emails:** {len(email_ids)}\n\n"
                        "**Email IDs:**\n"
                        + "\n".join(
                            f"- `{email_id}`"
                            for email_id in email_ids
                        )
                        + "\n\n"
                        "Do you want to move all these emails to Trash?"
                    ),
                    actions=[
                        cl.Action(
                            name="approve_duplicate_group",
                            label="Approve Group & Move to Trash",
                            payload={
                                "email_ids": email_ids
                            },
                        ),
                        cl.Action(
                            name="keep_duplicate_group",
                            label="Keep All Emails",
                            payload={
                                "email_ids": email_ids
                            },
                        ),
                    ],
                ).send()

            return

        # ======================================
        # START OUTREACH
        # ======================================

        if user_text.lower() == "/draft":
            cl.user_session.set("outreach_flow", None)
            cl.user_session.set("agent_conversation_active", True)
            cl.user_session.set("agent_history", [])

            await cl.Message(
                content=(
                    "## Create Outreach Email\\n\\n"
                    "Tell me the recipient, company, and purpose. "
                    "I will use the details you provide and save an "
                    "unsent Gmail draft."
                )
            ).send()

            return

        # ======================================
        # VIEW AUTOMATIC EMAIL TASK REVIEWS
        # ======================================

        if user_text.lower() == "/email-reviews":

            pending_emails = list_pending_email_tasks()

            if not pending_emails:

                await cl.Message(
                    content=(
                        "No email tasks are waiting for review.\n\n"
                        "New actionable emails will appear here "
                        "after automatic inbox monitoring."
                    )
                ).send()

                return

            await cl.Message(
                content=(
                    f"## Email Task Reviews\n\n"
                    f"Found {len(pending_emails)} email suggestion(s).\n\n"
                    "Review each suggestion below."
                )
            ).send()

            for item in pending_emails:

                if item["status"] == "needs_deadline":

                    await cl.Message(
                        content=(
                            "### Deadline Required\n\n"
                            f"**Email ID:** `{item['email_id']}`\n\n"
                            f"**From:** {item['sender']}\n\n"
                            f"**Subject:** {item['subject']}\n\n"
                            f"**Possible task:** {item['task_title']}\n\n"
                            f"**Reason:** {item['reason']}\n\n"
                            "Gemini could not identify a clear deadline. "
                            "This task cannot be approved until a deadline "
                            "is provided."
                        ),
                        actions=[
                            cl.Action(
                                name="ignore_email_review",
                                label="Ignore",
                                payload={
                                    "email_id": item["email_id"]
                                },
                            ),
                        ],
                    ).send()

                    continue

                await cl.Message(
                    content=(
                        "### Task Found in Email\n\n"
                        f"**Email ID:** `{item['email_id']}`\n\n"
                        f"**From:** {item['sender']}\n\n"
                        f"**Subject:** {item['subject']}\n\n"
                        f"**Task:** {item['task_title']}\n\n"
                        f"**Deadline:** {item['due_at']}\n\n"
                        f"**Reason:** {item['reason']}\n\n"
                        "Do you approve adding this task?"
                    ),
                    actions=[
                        cl.Action(
                            name="approve_email_review",
                            label="Approve & Save",
                            payload={
                                "email_id": item["email_id"]
                            },
                        ),
                        cl.Action(
                            name="ignore_email_review",
                            label="Ignore",
                            payload={
                                "email_id": item["email_id"]
                            },
                        ),
                    ],
                ).send()

            return

        # ======================================
        # VIEW OUTREACH DRAFTS
        # ======================================

        if user_text.lower() == "/drafts":

            drafts = list_drafts()

            if not drafts:

                await cl.Message(
                    content="No outreach drafts found."
                ).send()

                return

            output = "## Your Outreach Drafts\n\n"

            for draft in drafts:

                output += (
                    f"**Draft ID:** {draft['id']}\n\n"
                    f"**Recipient:** {draft['recipient_name']}\n\n"
                    f"**Email:** {draft['recipient_email']}\n\n"
                    f"**Subject:** {draft['subject']}\n\n"
                    f"**Gmail Draft ID:** {draft.get('gmail_draft_id') or 'Legacy local draft'}\n\n"
                    f"**Status:** {draft['status']}\n\n"
                    "---\n\n"
                )

            await cl.Message(content=output).send()

            return

        # ======================================
        # REVIEW OUTREACH DRAFT
        # ======================================

        if user_text.lower().startswith("/send"):

            parts = user_text.split()

            if len(parts) != 2 or not parts[1].isdigit():

                await cl.Message(
                    content="Use this format: `/send 1`"
                ).send()

                return

            draft_id = int(parts[1])
            draft = get_draft(draft_id)

            if not draft:

                await cl.Message(
                    content="Draft not found."
                ).send()

                return

            if draft["status"] != "pending_review":

                await cl.Message(
                    content=(
                        f"This draft cannot be sent.\n\n"
                        f"Current status: {draft['status']}"
                    )
                ).send()

                return

            await cl.Message(
                content=(
                    "## Review Outreach Email\n\n"
                    f"**Draft ID:** {draft['id']}\n\n"
                    f"**To:** {draft['recipient_email']}\n\n"
                    f"**Subject:** {draft['subject']}\n\n"
                    "### Email Body\n\n"
                    f"{draft['body']}\n\n"
                    "---\n\n"
                    "Do you approve sending this email?"
                ),
                actions=[
                    cl.Action(
                        name="send_outreach_draft",
                        label="Approve & Send",
                        payload={"draft_id": draft_id},
                    ),
                    cl.Action(
                        name="keep_outreach_draft",
                        label="Keep as Draft",
                        payload={"draft_id": draft_id},
                    ),
                ],
            ).send()

            return

        # ======================================
        # VIEW TASKS
        # ======================================

        if user_text.lower() == "/tasks":

            tasks = list_tasks()

            pending = [
                task for task in tasks
                if task["status"] == "pending"
            ]

            if not pending:

                await cl.Message(
                    content="You have no pending tasks."
                ).send()

                return

            output = "## Your Pending Tasks\n\n"

            for task in pending:

                output += (
                    f"**ID:** {task['id']}\n\n"
                    f"**Task:** {task['title']}\n\n"
                    f"**Due:** {task['due_at']}\n\n"
                    "---\n\n"
                )

            await cl.Message(content=output).send()

            return

        # ======================================
        # COMPLETE TASK
        # ======================================

        if user_text.lower().startswith("/complete"):

            parts = user_text.split()

            if len(parts) != 2 or not parts[1].isdigit():

                await cl.Message(
                    content="Use this format: `/complete 1`"
                ).send()

                return

            task_id = int(parts[1])
            updated = complete_task(task_id)

            if not updated:
                await cl.Message(
                    content="Task not found."
                ).send()
                return

            await cl.Message(
                content=f"Task {task_id} marked as completed."
            ).send()

            return

        # ======================================
        # VIEW GMAIL INBOX
        # ======================================

        if user_text.lower() == "/emails":

            emails = list_recent_emails(10)

            if not emails:

                await cl.Message(
                    content="Your Gmail inbox is empty."
                ).send()

                return

            output = "## Recent Gmail Emails\n\n"

            for email in emails:

                output += (
                    f"**Subject:** {email.get('subject', 'No subject')}\n\n"
                    f"**From:** {email.get('from', 'Unknown')}\n\n"
                    f"**Email ID:** `{email['id']}`\n\n"
                    "---\n\n"
                )

            await cl.Message(content=output).send()

            return

        # ======================================
        # ANALYZE EMAIL FOR TASKS
        # ======================================

        if user_text.lower().startswith("/email-task"):

            parts = user_text.split(maxsplit=1)

            if len(parts) != 2:

                await cl.Message(
                    content="Use: `/email-task EMAIL_ID`"
                ).send()

                return

            email_id = parts[1]

            await cl.Message(
                content="Gemini is analyzing your email..."
            ).send()

            email_data = get_email(email_id)
            result = extract_email_task(email_data)

            if not result.get("is_task"):

                await cl.Message(
                    content="No actionable task found in this email."
                ).send()

                return

            title = result["title"]
            due_at = result.get("due_at")

            if not due_at:

                await cl.Message(
                    content=(
                        f"**Possible task:** {title}\n\n"
                        f"**Reason:** {result.get('reason', '')}\n\n"
                        "No clear deadline was found. "
                        "Please provide a deadline before saving."
                    )
                ).send()

                return

            cl.user_session.set(
                "pending_email_task",
                {
                    "title": title,
                    "due_at": due_at,
                },
            )

            await cl.Message(
                content=(
                    "## Task Found in Email\n\n"
                    f"**Task:** {title}\n\n"
                    f"**Deadline:** {due_at}\n\n"
                    f"**Reason:** {result.get('reason', '')}\n\n"
                    "Do you approve saving this task?"
                ),
                actions=[
                    cl.Action(
                        name="save_email_task",
                        label="Approve & Save",
                        payload={"email_id": email_id},
                    ),
                    cl.Action(
                        name="cancel_email_task",
                        label="Cancel",
                        payload={},
                    ),
                ],
            ).send()

            return

        # ======================================
        # NORMAL LANGUAGE TASK CREATION
        # ======================================

        # Route outreach and ongoing agent conversations BEFORE task extraction.
        # This prevents email requests being mistaken for scheduled reminders.
        agent_active = cl.user_session.get("agent_conversation_active", False)

        if is_outreach_request(user_text) or agent_active:
            await cl.Message(
                content="MailPilot AI is preparing your email request..."
            ).send()

            response = await run_agent_with_history(user_text)
            await cl.Message(content=response).send()
            return

        await cl.Message(
            content="I'm understanding your task..."
        ).send()

        task = extract_task(user_text)

        if not task.get("is_task"):
            await cl.Message(
                content="MailPilot AI is thinking..."
            ).send()

            response = await run_agent_with_history(user_text)
            await cl.Message(content=response).send()
            return

        if not task.get("due_at"):

            await cl.Message(
                content=(
                    f"I understood your task: **{task['title']}**\n\n"
                    "Please mention its date and time too."
                )
            ).send()

            return

        task_id = create_task(
            title=task["title"],
            due_at=task["due_at"],
        )

        await cl.Message(
            content=(
                "## Task Saved Successfully!\n\n"
                f"**Task ID:** {task_id}\n\n"
                f"**Task:** {task['title']}\n\n"
                f"**Due:** {task['due_at']}\n\n"
                "I'll send you an email reminder when it's due."
            )
        ).send()

    except Exception as exc:

        await cl.Message(
            content=f"Something went wrong: {str(exc)}"
        ).send()


# ==========================================
# APPROVE AUTOMATIC EMAIL TASK
# ==========================================

@cl.action_callback("approve_email_review")
async def approve_email_review(action):

    email_id = action.payload.get("email_id")
    item = get_monitored_email(email_id)

    if not item:

        await cl.Message(
            content="Email review not found."
        ).send()

        return

    if item["status"] != "pending_approval":

        await cl.Message(
            content=(
                "This email suggestion is no longer waiting "
                "for approval."
            )
        ).send()

        return

    if not item["due_at"]:

        await cl.Message(
            content="Cannot approve this task because its deadline is missing."
        ).send()

        return

    task_id = create_task(
        title=item["task_title"],
        due_at=item["due_at"],
    )

    update_monitored_email_status(
        email_id,
        "approved",
    )

    await cl.Message(
        content=(
            "# Email Task Approved & Saved!\n\n"
            f"**Task ID:** {task_id}\n\n"
            f"**Task:** {item['task_title']}\n\n"
            f"**Deadline:** {item['due_at']}\n\n"
            "You will receive a reminder when it is due."
        )
    ).send()


# ==========================================
# IGNORE AUTOMATIC EMAIL TASK
# ==========================================

@cl.action_callback("ignore_email_review")
async def ignore_email_review(action):

    email_id = action.payload.get("email_id")
    item = get_monitored_email(email_id)

    if not item:

        await cl.Message(
            content="Email review not found."
        ).send()

        return

    if item["status"] not in (
        "pending_approval",
        "needs_deadline",
    ):

        await cl.Message(
            content="This email suggestion has already been processed."
        ).send()

        return

    update_monitored_email_status(
        email_id,
        "ignored",
    )

    await cl.Message(
        content="Email task suggestion ignored. Nothing was added to your tasks."
    ).send()


# ==========================================
# APPROVE AND SAVE MANUAL EMAIL TASK
# ==========================================

@cl.action_callback("save_email_task")
async def save_email_task(action):

    pending = cl.user_session.get("pending_email_task")

    if not pending:

        await cl.Message(
            content="No pending email task found. Please analyze the email again."
        ).send()

        return

    task_id = create_task(
        title=pending["title"],
        due_at=pending["due_at"],
    )

    cl.user_session.set("pending_email_task", None)

    await cl.Message(
        content=(
            "## Task Approved & Saved!\n\n"
            f"**Task ID:** {task_id}\n\n"
            f"**Task:** {pending['title']}\n\n"
            f"**Due:** {pending['due_at']}\n\n"
            "I will remind you when it is due."
        )
    ).send()


# ==========================================
# CANCEL MANUAL EMAIL TASK
# ==========================================

@cl.action_callback("cancel_email_task")
async def cancel_email_task(action):

    cl.user_session.set("pending_email_task", None)

    await cl.Message(
        content="Task cancelled. Nothing was saved."
    ).send()


# ==========================================
# APPROVE AND MOVE EMAIL TO GMAIL TRASH
# ==========================================

@cl.action_callback("approve_cleanup_email")
async def approve_cleanup_email(action):

    email_id = action.payload.get("email_id")

    if not email_id:
        await cl.Message(
            content="Email ID is missing."
        ).send()
        return

    item = get_cleanup_email(email_id)

    if not item:
        await cl.Message(
            content="Cleanup review not found."
        ).send()
        return

    if item["status"] != "pending_review":
        await cl.Message(
            content=(
                "This email has already been processed.\n\n"
                f"Current status: {item['status']}"
            )
        ).send()
        return

    try:
        update_cleanup_email_status(
            email_id,
            "processing"
        )

        result = trash_email(email_id)

        if not result.get("id"):
            raise RuntimeError(
                "Gmail did not confirm the Trash operation."
            )

        update_cleanup_email_status(
            email_id,
            "moved_to_trash"
        )

        await cl.Message(
            content=(
                "# Email Moved to Gmail Trash\n\n"
                f"**Subject:** {item['subject']}\n\n"
                f"**Sender:** {item['sender']}\n\n"
                "The email was successfully moved to Gmail Trash.\n\n"
                "It has NOT been permanently deleted."
            )
        ).send()

    except Exception as exc:

        update_cleanup_email_status(
            email_id,
            "pending_review"
        )

        await cl.Message(
            content=(
                "Could not move this email to Trash.\n\n"
                f"**Error:** {str(exc)}\n\n"
                "The email remains available for review."
            )
        ).send()


# ==========================================
# KEEP CLEANUP EMAIL
# ==========================================

@cl.action_callback("keep_cleanup_email")
async def keep_cleanup_email(action):

    email_id = action.payload.get("email_id")

    if not email_id:
        await cl.Message(
            content="Email ID is missing."
        ).send()
        return

    item = get_cleanup_email(email_id)

    if not item:
        await cl.Message(
            content="Cleanup review not found."
        ).send()
        return

    if item["status"] != "pending_review":
        await cl.Message(
            content=(
                "This email has already been processed.\n\n"
                f"Current status: {item['status']}"
            )
        ).send()
        return

    update_cleanup_email_status(
        email_id,
        "kept"
    )

    await cl.Message(
        content=(
            "# Email Kept\n\n"
            f"**Subject:** {item['subject']}\n\n"
            "This email will remain in your Gmail inbox."
        )
    ).send()


# ==========================================
# APPROVE DUPLICATE EMAIL GROUP
# ==========================================

@cl.action_callback("approve_duplicate_group")
async def approve_duplicate_group(action):

    email_ids = action.payload.get("email_ids", [])

    if not email_ids:
        await cl.Message(
            content="No email IDs were provided."
        ).send()
        return

    moved = 0
    failed = 0
    skipped = 0

    for email_id in email_ids:

        item = get_cleanup_email(email_id)

        if not item or item["status"] != "pending_review":
            skipped += 1
            continue

        try:
            update_cleanup_email_status(
                email_id,
                "processing"
            )

            result = trash_email(email_id)

            if not result.get("id"):
                raise RuntimeError(
                    "Gmail did not confirm the Trash operation."
                )

            update_cleanup_email_status(
                email_id,
                "moved_to_trash"
            )

            moved += 1

        except Exception:
            update_cleanup_email_status(
                email_id,
                "pending_review"
            )
            failed += 1

    await cl.Message(
        content=(
            "# Duplicate Group Processing Completed\n\n"
            f"**Moved to Gmail Trash:** {moved}\n\n"
            f"**Failed:** {failed}\n\n"
            f"**Skipped:** {skipped}\n\n"
            "Emails moved to Trash are not permanently deleted."
        )
    ).send()


# ==========================================
# KEEP DUPLICATE EMAIL GROUP
# ==========================================

@cl.action_callback("keep_duplicate_group")
async def keep_duplicate_group(action):

    email_ids = action.payload.get("email_ids", [])

    if not email_ids:
        await cl.Message(
            content="No email IDs were provided."
        ).send()
        return

    kept = 0
    skipped = 0

    for email_id in email_ids:

        item = get_cleanup_email(email_id)

        if not item or item["status"] != "pending_review":
            skipped += 1
            continue

        update_cleanup_email_status(
            email_id,
            "kept"
        )

        kept += 1

    await cl.Message(
        content=(
            "# Duplicate Group Kept\n\n"
            f"**Emails marked as kept:** {kept}\n\n"
            f"**Skipped:** {skipped}\n\n"
            "These emails were not moved to Trash."
        )
    ).send()


# ==========================================
# APPROVE AND SEND OUTREACH EMAIL
# ==========================================

@cl.action_callback("send_outreach_draft")
async def send_outreach_draft(action):

    try:

        draft_id = int(action.payload["draft_id"])
        draft = get_draft(draft_id)

        if not draft:

            await cl.Message(
                content="Draft not found."
            ).send()

            return

        if draft["status"] != "pending_review":

            await cl.Message(
                content=(
                    "This draft has already been processed "
                    f"(status: {draft['status']})."
                )
            ).send()

            return

        gmail_draft_id = draft.get("gmail_draft_id")
        if not gmail_draft_id:
            await cl.Message(
                content=(
                    "This is an older MailPilot-only draft and has no Gmail Draft ID.\n\n"
                    "It was NOT sent. Please create a new draft using `/draft`."
                )
            ).send()
            return

        # Send the exact draft already present in Gmail; never create a second message.
        result = send_gmail_draft(gmail_draft_id)
        gmail_message_id = result.get("id")

        if not gmail_message_id:

            raise ValueError(
                "Gmail did not return a message ID."
            )

        updated = mark_draft_sent(
            draft_id=draft_id,
            gmail_message_id=gmail_message_id,
        )

        if not updated:

            await cl.Message(
                content=(
                    "Email was sent through Gmail, but the database "
                    "could not update its status. Please check Gmail "
                    "before attempting another send.\n\n"
                    f"Gmail Message ID: {gmail_message_id}"
                )
            ).send()

            return

        await cl.Message(
            content=(
                "# Outreach Email Sent Successfully!\n\n"
                f"**MailPilot Draft ID:** {draft_id}\n\n"
                f"**Gmail Draft ID:** `{gmail_draft_id}`\n\n"
                f"**To:** {draft['recipient_email']}\n\n"
                f"**Subject:** {draft['subject']}\n\n"
                f"**Gmail Message ID:** `{gmail_message_id}`\n\n"
                "**Status:** Sent"
            )
        ).send()

    except Exception as exc:

        await cl.Message(
            content=f"Email sending failed: {str(exc)}"
        ).send()


# ==========================================
# KEEP OUTREACH DRAFT
# ==========================================

@cl.action_callback("keep_outreach_draft")
async def keep_outreach_draft(action):

    await cl.Message(
        content=(
            "Your outreach draft is safely saved.\n\n"
            "It has NOT been sent. You can review it later "
            "using `/drafts` and `/send ID`."
        )
    ).send()

