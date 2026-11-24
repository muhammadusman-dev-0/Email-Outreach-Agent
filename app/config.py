

import os
from dotenv import load_dotenv

load_dotenv()

REMINDER_EMAIL = os.getenv("REMINDER_EMAIL", "").strip()
TIMEZONE = os.getenv("TIMEZONE", "Asia/Karachi").strip()
DATABASE_PATH = os.getenv("DATABASE_PATH", "tasks.db").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip()

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]
