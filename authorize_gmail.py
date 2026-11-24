

from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow
from app.config import SCOPES


def main():
    credentials_file = Path("credentials.json")
    token_file = Path("token.json")

    if not credentials_file.exists():
        raise SystemExit(
            "credentials.json missing. Place your Gmail OAuth credentials "
            "in the project folder."
        )

    flow = InstalledAppFlow.from_client_secrets_file(
        str(credentials_file),
        SCOPES,
    )

    creds = flow.run_local_server(port=0)

    token_file.write_text(
        creds.to_json(),
        encoding="utf-8",
    )

    print("Gmail connected successfully with updated permissions.")


if __name__ == "__main__":
    main()

