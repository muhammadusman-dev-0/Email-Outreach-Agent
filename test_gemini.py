
from google import genai
from app.config import GEMINI_API_KEY, GEMINI_MODEL

if not GEMINI_API_KEY:
    raise SystemExit("GEMINI_API_KEY missing. Add it to .env.")

client = genai.Client(api_key=GEMINI_API_KEY)

print(f"Testing model: {GEMINI_MODEL}")

try:
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents="Reply exactly: Gemini connected successfully!"
    )
    print("\nGemini Response:")
    print(response.text)
except Exception as exc:
    print("\nGemini Error:")
    print(type(exc).__name__, str(exc))
