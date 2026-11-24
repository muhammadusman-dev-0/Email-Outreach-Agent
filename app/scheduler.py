
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler

from app.database import (
    due_tasks,
    list_tasks,
    mark_reminder_sent,
    email_monitor_initialized,
    set_email_monitor_initialized,
    is_email_monitored,
    save_monitored_email,
)
from app.gmail_service import (
    send_email,
    list_recent_emails,
)
from app.task_service import extract_email_task
from app.config import REMINDER_EMAIL, TIMEZONE


scheduler = BackgroundScheduler(timezone=TIMEZONE)


# -------------------------
# TASK REMINDERS
# -------------------------

def check_due_tasks():
    if not REMINDER_EMAIL:
        print("REMINDER_EMAIL is missing in .env")
        return

    now = datetime.now(ZoneInfo(TIMEZONE)).replace(tzinfo=None)
    now_iso = now.isoformat(timespec="minutes")

    for task in due_tasks(now_iso):
        try:
            send_email(
                REMINDER_EMAIL,
                f"Task reminder: {task['title']}",
                (
                    f"Reminder: {task['title']}\n\n"
                    f"Due time: {task['due_at']}\n\n"
                    "This is your automated task reminder."
                ),
            )

            mark_reminder_sent(task["id"])
            print(f"Reminder sent for task {task['id']}")

        except Exception as exc:
            print(f"Reminder failed for task {task['id']}: {exc}")


# -------------------------
# DAILY AGENDA
# -------------------------

def send_daily_summary():
    if not REMINDER_EMAIL:
        print("REMINDER_EMAIL is missing in .env")
        return

    try:
        now = datetime.now(ZoneInfo(TIMEZONE))
        today = now.date()

        tasks = list_tasks()

        today_tasks = [
            task for task in tasks
            if task["status"] == "pending"
            and datetime.fromisoformat(task["due_at"]).date() == today
        ]

        if not today_tasks:
            body = (
                f"Good morning!\n\n"
                f"You have no pending tasks for {today}.\n\n"
                "Have a productive day!"
            )

        else:
            lines = [
                "Good morning!\n",
                f"Here are your tasks for {today}:\n",
            ]

            for index, task in enumerate(today_tasks, start=1):
                due_time = datetime.fromisoformat(
                    task["due_at"]
                ).strftime("%I:%M %p")

                lines.append(
                    f"{index}. {task['title']} — {due_time}"
                )

            lines.append("\nHave a productive day!")
            body = "\n".join(lines)

        send_email(
            REMINDER_EMAIL,
            f"Your Daily Agenda - {today}",
            body,
        )

        print("Daily summary email sent.")

    except Exception as exc:
        print(f"Daily summary failed: {exc}")


# -------------------------
# AUTOMATIC EMAIL MONITOR
# -------------------------

def monitor_inbox():
    try:
        emails = list_recent_emails(max_results=50)

        # First run: mark existing emails as old.
        # Do not analyze old emails.
        if not email_monitor_initialized():

            for email in emails:
                save_monitored_email(
                    email_id=email["id"],
                    sender=email.get("from", ""),
                    subject=email.get("subject", ""),
                    reason="Existing email during initial inbox scan",
                    status="baseline",
                )

            set_email_monitor_initialized()

            print(
                f"Initial inbox scan complete. "
                f"{len(emails)} old emails skipped."
            )
            return

        # Process only emails not previously monitored.
        for email in emails:

            email_id = email["id"]

            if is_email_monitored(email_id):
                continue

            print(
                f"New email detected: {email.get('subject', '')}"
            )

            try:
                result = extract_email_task(email)

                if not result or not result.get("is_task"):

                    save_monitored_email(
                        email_id=email_id,
                        sender=email.get("from", ""),
                        subject=email.get("subject", ""),
                        reason=(
                            result.get("reason", "No actionable task found")
                            if result else "No task found"
                        ),
                        status="no_task",
                    )

                    print(f"No task found in email {email_id}")
                    continue

                title = result.get("title")
                due_at = result.get("due_at")
                reason = result.get("reason", "")

                if due_at:
                    status = "pending_approval"
                else:
                    status = "needs_deadline"

                save_monitored_email(
                    email_id=email_id,
                    sender=email.get("from", ""),
                    subject=email.get("subject", ""),
                    task_title=title,
                    due_at=due_at,
                    reason=reason,
                    status=status,
                )

                # Notify the user; do not create a task automatically.
                if REMINDER_EMAIL:
                    notification = (
                        "A new actionable task was found in your Gmail.\n\n"
                        f"From: {email.get('from', '')}\n"
                        f"Subject: {email.get('subject', '')}\n"
                        f"Task: {title}\n"
                        f"Deadline: {due_at or 'Not identified'}\n\n"
                        f"Reason: {reason}\n\n"
                        "Open your Email Outreach Agent and use:\n"
                        "/email-reviews\n\n"
                        "Review and approve the task before it is added."
                    )

                    send_email(
                        REMINDER_EMAIL,
                        "New Task Found in Your Email",
                        notification,
                    )

                print(
                    f"Email task saved for review: {email_id}"
                )

            except Exception as exc:
                print(
                    f"Email processing failed for {email_id}: {exc}"
                )

    except Exception as exc:
        print(f"Inbox monitoring failed: {exc}")


# -------------------------
# START SCHEDULER
# -------------------------

def start_scheduler():

    if scheduler.running:
        return

    scheduler.add_job(
        check_due_tasks,
        "interval",
        seconds=30,
        id="task_reminders",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.add_job(
        send_daily_summary,
        "cron",
        hour=8,
        minute=0,
        id="daily_summary",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.add_job(
        monitor_inbox,
        "interval",
        minutes=5,
        id="email_monitor",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.start()

    print(f"Scheduler started. Timezone: {TIMEZONE}")
    print("Inbox monitoring interval: 5 minutes")


# -------------------------
# STOP SCHEDULER
# -------------------------

def stop_scheduler():

    if scheduler.running:
        scheduler.shutdown(wait=False)
        print("Scheduler stopped.")

