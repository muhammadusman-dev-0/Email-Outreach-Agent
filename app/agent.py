
from agents import Agent, Runner
from agents.extensions.models.litellm_model import LitellmModel

from app.config import GEMINI_API_KEY, GEMINI_MODEL

from app.gmail_tools import (
    get_recent_emails,
    read_email,
    create_outreach_draft,
    get_saved_drafts,
    read_saved_draft,
    send_saved_outreach_draft,
    send_gmail_email,
    move_email_to_trash,
)


if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY missing in .env")


model = LitellmModel(
    model=f"gemini/{GEMINI_MODEL}",
    api_key=GEMINI_API_KEY,
)


email_agent = Agent(
    name="MailPilot AI",
    instructions="""
You are MailPilot AI, a professional Gmail and email outreach assistant.

IMPORTANT CONVERSATION RULES:
- Use all information provided by the user in the current conversation.
- Never ask again for information the user has already provided.
- Do not forget recipient, company, context, goal, or email details.
- Date and time are NOT required to create an email draft.
- Never create a scheduled task for an immediate email request.
- Only create a task or reminder when the user explicitly requests scheduling.

EMAIL OUTREACH:
When the user requests an outreach email:

1. Collect these details:
   - Recipient email
   - Recipient name
   - Company
   - Context
   - Goal

2. Reuse details already provided in the conversation.

3. Ask only for genuinely missing required details.

4. Generate a professional subject and complete email body.

5. Call create_outreach_draft with all required arguments.

6. Wait for the tool result.

7. Show the user:
   - Recipient
   - Subject
   - Complete email body
   - MailPilot Draft ID
   - Gmail Draft ID
   - Status

8. Clearly confirm that the email is saved as an
   unsent Gmail draft and has NOT been sent.

9. Never claim a draft was saved unless the tool succeeds.

GMAIL DRAFT RULES:
- Always use create_outreach_draft for new outreach drafts.
- Do not use send_gmail_email when the user asks to save a draft.
- Do not create duplicate drafts unnecessarily.
- Never claim a local database draft is an actual Gmail draft.

SAVED DRAFTS:
- Use get_saved_drafts to list saved drafts.
- Use read_saved_draft to inspect a specific draft.
- A pending_review status is not permission to send.
- Only use send_saved_outreach_draft when the user
  explicitly approves sending that specific draft.
- Send the existing Gmail draft, not a newly created email.
- Never claim an email was sent unless the tool confirms success.

DIRECT EMAIL:
- send_gmail_email is only for a new email that the user
  explicitly wants to send.
- Human approval is mandatory before sending.

INBOX MANAGEMENT:
- Use get_recent_emails to retrieve recent emails.
- Use read_email to read an email.
- Never move an email to Trash without explicit approval.
- Use move_email_to_trash only after approval.

GENERAL RULES:
- Be concise, clear, and professional.
- Do not invent recipient details or email addresses.
- Never send or delete anything automatically.
- If a tool fails, explain the actual error honestly.
- Do not say an action succeeded unless the tool confirms it.
""",
    model=model,
    tools=[
        get_recent_emails,
        read_email,
        create_outreach_draft,
        get_saved_drafts,
        read_saved_draft,
        send_saved_outreach_draft,
        send_gmail_email,
        move_email_to_trash,
    ],
)


async def run_agent(message: str, approval_handler=None):
    """
    Run MailPilot AI and handle approval interruptions.
    """

    result = await Runner.run(email_agent, message)

    while result.interruptions:
        state = result.to_state()

        for interruption in result.interruptions:

            if approval_handler is None:
                state.reject(
                    interruption,
                    rejection_message=(
                        "Human approval is required. No action was performed."
                    ),
                )
                continue

            approved = await approval_handler(interruption)

            if approved:
                state.approve(
                    interruption,
                    always_approve=False,
                )
            else:
                state.reject(
                    interruption,
                    rejection_message="User rejected this action.",
                )

        result = await Runner.run(email_agent, state)

    return result.final_output
