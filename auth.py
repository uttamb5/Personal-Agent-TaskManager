"""Google OAuth handling using least-privilege scopes defined in config.py.

Usage (first-time browser consent via Docker — no local Python needed):
    docker run --rm -it -p 127.0.0.1:8080:8080 -v "${PWD}\\data:/app/data" uttam-personal-agent:dev python auth.py --docker --test-gmail

Usage (on a host PC with Python installed):
    python auth.py
    python auth.py --test-gmail   # lists 5 recent email subjects
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import config


class GoogleAuthError(RuntimeError):
    """Raised when Google credentials or token are missing/invalid."""


def _find_credentials_file() -> Path:
    """Locate credentials.json in data/ or the project root."""
    if config.GOOGLE_CREDENTIALS_FILE.exists():
        return config.GOOGLE_CREDENTIALS_FILE
    fallback = config.BASE_DIR / "credentials.json"
    if fallback.exists():
        return fallback
    raise GoogleAuthError(
        f"Missing Google OAuth credentials file. Place credentials.json at "
        f"'{config.GOOGLE_CREDENTIALS_FILE}' (see Uttam-Agent-ABOUT.md section 10)."
    )


def get_credentials(
    interactive: bool = False,
    docker_oauth: bool = False,
    port: int = 8080,
) -> Any:
    """Load, refresh, or (if interactive=True) create token.json.

    When docker_oauth=True, binds to 0.0.0.0:<port> inside the container while
    using localhost:<port> as the OAuth redirect URI and printing the URL for
    the user to open in their host browser.
    """
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_path = config.GOOGLE_TOKEN_FILE
    creds = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(
            str(token_path), config.GOOGLE_SCOPES
        )

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds

    if not interactive or (config.RUNNING_IN_DOCKER and not docker_oauth):
        raise GoogleAuthError(
            f"Valid Google token not found at '{token_path}'. "
            "Run `python auth.py --docker` via Docker (with -p 127.0.0.1:8080:8080) "
            "or `python auth.py` on your host machine once to complete browser consent "
            "and generate data/token.json."
        )

    from google_auth_oauthlib.flow import InstalledAppFlow

    creds_path = _find_credentials_file()
    flow = InstalledAppFlow.from_client_secrets_file(
        str(creds_path), config.GOOGLE_SCOPES
    )

    if docker_oauth:
        print(
            f"\nOpen the authorization URL below in your browser.\n"
            f"After consenting, Google will redirect to http://localhost:{port}/ "
            f"(forwarded into this container).\n"
        )
        creds = flow.run_local_server(
            host="localhost",
            bind_addr="0.0.0.0",
            port=port,
            open_browser=False,
        )
    else:
        creds = flow.run_local_server(port=0)

    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def build_service(api_name: str, version: str, interactive: bool = False) -> Any:
    """Build an authenticated Google API client service."""
    from googleapiclient.discovery import build

    creds = get_credentials(interactive=interactive)
    return build(api_name, version, credentials=creds, cache_discovery=False)


def _test_gmail(limit: int = 5) -> None:
    """Phase 1 smoke test: list subjects of the most recent emails."""
    service = build_service("gmail", "v1", interactive=True)
    resp = service.users().messages().list(userId="me", maxResults=limit).execute()
    messages = resp.get("messages", [])
    if not messages:
        print("No emails found.")
        return

    print(f"Found {len(messages)} recent emails:")
    for idx, msg in enumerate(messages, start=1):
        detail = (
            service.users()
            .messages()
            .get(userId="me", id=msg["id"], format="metadata", metadataHeaders=["From", "Subject", "Date"])
            .execute()
        )
        headers = {
            h["name"]: h["value"]
            for h in detail.get("payload", {}).get("headers", [])
        }
        print(
            f"{idx}. [{headers.get('Date', 'unknown date')}] "
            f"{headers.get('From', 'unknown sender')} — "
            f"{headers.get('Subject', '(no subject)')}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Google OAuth setup helper")
    parser.add_argument(
        "--docker",
        action="store_true",
        help="Run OAuth callback server bound to 0.0.0.0 for Docker port forwarding.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="Local port for Docker OAuth callback (default: 8080).",
    )
    parser.add_argument(
        "--test-gmail",
        action="store_true",
        help="After authorizing, list the 5 most recent email subjects.",
    )
    args = parser.parse_args()

    get_credentials(interactive=True, docker_oauth=args.docker, port=args.port)
    print(f"Google token ready at: {config.GOOGLE_TOKEN_FILE}")
    if args.test_gmail:
        _test_gmail(limit=5)


if __name__ == "__main__":
    main()
