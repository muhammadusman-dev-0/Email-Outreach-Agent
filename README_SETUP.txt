MAILPILOT AI - PATCHED FILES

This patch fixes the missing inbox scanner and routes Chainlit outreach drafts
through real Gmail Drafts. It does not send or delete any email automatically.

FILES
- app/inbox_cleaner.py: restores scan_inbox_for_cleanup and safety protections.
- app/duplicate_detector.py: fixes duplicate-group list initialization.
- app/gmail_tools.py: creates real Gmail drafts and sends the same Gmail draft
  only after Agents SDK approval. Legacy local-only drafts are refused.
- chainlit_app.py: updates the manual /draft flow and approval callback to use
  create_gmail_draft() and send_gmail_draft().

INSTALL
1. Stop Chainlit (Ctrl+C).
2. BACK UP your current files.
3. Extract the ZIP into the project root, preserving the app folder.
4. Replace the files when prompted.
5. Confirm app/database.py create_draft() accepts gmail_draft_id as a keyword
   and that the drafts table has a gmail_draft_id column. The earlier Gmail
   Draft update added this migration.
6. Confirm app/task_service.py contains classify_cleanup_email().
7. Run syntax check:
   python -m compileall app chainlit_app.py
8. Start Chainlit:
   chainlit run chainlit_app.py -w

SAFE TEST
- First type /draft and create a test draft addressed to your own email.
- Confirm it appears in Gmail > Drafts and MailPilot /drafts.
- Do NOT click Approve & Send during this test.
- /cleanup only analyzes and stores suggestions. It does not delete messages.
- Only the explicit cleanup approval action moves a message to Gmail Trash.

IMPORTANT
The ZIP intentionally does not include .env, token.json, credentials.json,
database files, or any Gmail secrets. Old MailPilot drafts without a Gmail Draft
ID will not be sent by the new approval callback; create a fresh /draft instead.

