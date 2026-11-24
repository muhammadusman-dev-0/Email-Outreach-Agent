
# Personal Email & Reminder Agent 🤖

An AI-powered personal assistant that connects with Gmail to manage tasks, send reminders, automate outreach, and clean up unnecessary emails — with human approval.

## ✨ Key Features

- **Smart Task Management:** Create, track, and complete tasks using natural language.
- **Daily Agenda:** Receive an automated daily email at 8 AM with your pending tasks.
- **Email Task Extraction:** Analyze incoming emails and identify actionable tasks using AI.
- **Smart Reminders:** Get email reminders for scheduled tasks.
- **AI-Powered Outreach:** Generate professional outreach emails with human approval before sending.
- **Inbox Monitoring:** Automatically monitor Gmail for new emails every 5 minutes.
- **AI Inbox Cleanup:** Identify unnecessary emails, categorize them, and explain why they can be removed.
- **Duplicate Detection:** Find repeated cleanup suggestions.
- **Human-in-the-Loop:** Emails are moved to Gmail Trash only after user approval.

## 🛠️ Tech Stack

- **Language:** Python
- **AI:** Google Gemini
- **Interface:** Chainlit
- **Email Integration:** Gmail API (OAuth 2.0)
- **Database:** SQLite
- **Scheduling:** APScheduler

## 🚀 Run Locally

```bash
git clone YOUR_REPOSITORY_URL
cd Email-Outreach-Agent

python -m venv .venv
```

Activate virtual environment:

**Windows PowerShell**
```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Configure your environment variables in `.env` and add your Gmail OAuth credentials securely.

Start the application:

```bash
chainlit run chainlit_app.py
```

## 💬 Example Commands

| Command | Purpose |
|---|---|
| `/tasks` | View pending tasks |
| `/emails` | View recent Gmail emails |
| `/draft` | Generate outreach email |
| `/drafts` | View saved drafts |
| `/cleanup` | Scan unnecessary emails |
| `/cleanup-review` | Review cleanup suggestions |
| `/cleanup-stats` | View cleanup statistics |

You can also interact with the assistant using natural language.

## 🔐 Security

- Gmail access through OAuth 2.0.
- API keys and credentials stored outside source code.
- Human approval required before sending outreach emails or moving cleanup suggestions to Trash.
- No automatic permanent email deletion.

## 🎯 Project Goal

To build a practical AI assistant that reduces email overload, manages daily responsibilities, and automates repetitive email workflows while keeping the user in control.