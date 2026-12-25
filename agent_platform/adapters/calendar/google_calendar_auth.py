"""Google Calendar Desktop OAuth helper storing tokens in OS keyring (0600 fallback)."""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
from typing import Any

KEYRING_SERVICE = "agent-platform"
KEYRING_ACCOUNT = "google-calendar:oauth-token"
CALENDAR_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
)
DEFAULT_CREDENTIALS_PATH = Path(".local/google_credentials.json")
DEFAULT_TOKEN_FALLBACK_PATH = Path(".local/google_calendar_token.json")


def _write_private_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)


def save_token_json(
    token_json: str,
    *,
    fallback_path: Path = DEFAULT_TOKEN_FALLBACK_PATH,
) -> str:
    """Persist OAuth token JSON in OS keyring, falling back to a 0600 local file if unavailable."""
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError:
        _write_private_file(fallback_path, token_json)
        return "file_0600"
    try:
        keyring.set_password(KEYRING_SERVICE, KEYRING_ACCOUNT, token_json)
        return "keyring"
    except KeyringError:
        _write_private_file(fallback_path, token_json)
        return "file_0600"


def load_token_json(*, fallback_path: Path = DEFAULT_TOKEN_FALLBACK_PATH) -> str | None:
    """Load OAuth token JSON from OS keyring, falling back to the private 0600 file."""
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError:
        keyring = None
        KeyringError = None  # type: ignore[assignment,misc]
    if keyring is not None and KeyringError is not None:
        try:
            stored = keyring.get_password(KEYRING_SERVICE, KEYRING_ACCOUNT)
            if stored:
                return stored
        except KeyringError:
            pass
    if fallback_path.is_file():
        return fallback_path.read_text(encoding="utf-8")
    return None


def delete_saved_token(*, fallback_path: Path = DEFAULT_TOKEN_FALLBACK_PATH) -> None:
    """Revoke local stored token from both OS keyring and fallback file."""
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError:
        keyring = None
        KeyringError = None  # type: ignore[assignment,misc]
    if keyring is not None and KeyringError is not None:
        with contextlib.suppress(KeyringError):
            keyring.delete_password(KEYRING_SERVICE, KEYRING_ACCOUNT)
    fallback_path.unlink(missing_ok=True)


def authorize_google_calendar(
    *,
    credentials_path: Path = DEFAULT_CREDENTIALS_PATH,
    fallback_path: Path = DEFAULT_TOKEN_FALLBACK_PATH,
    open_browser: bool = True,
) -> str:
    """Run loopback Desktop OAuth consent and store the resulting token securely."""
    if not credentials_path.is_file():
        raise FileNotFoundError(
            f"Google OAuth credentials not found at {credentials_path}. "
            "Place downloaded Desktop OAuth JSON there (gitignored)."
        )
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), list(CALENDAR_SCOPES))
    creds = flow.run_local_server(host="127.0.0.1", port=0, open_browser=open_browser)
    return save_token_json(creds.to_json(), fallback_path=fallback_path)


def load_google_calendar_credentials(
    *,
    fallback_path: Path = DEFAULT_TOKEN_FALLBACK_PATH,
) -> Any:
    """Load and transparently refresh stored Google Calendar OAuth credentials."""
    raw = load_token_json(fallback_path=fallback_path)
    if not raw:
        raise RuntimeError("Google Calendar is not connected yet. Run the OAuth login first.")
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    info = json.loads(raw)
    creds = Credentials.from_authorized_user_info(info, list(CALENDAR_SCOPES))
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        save_token_json(creds.to_json(), fallback_path=fallback_path)
    if not creds.valid:
        raise RuntimeError("Google Calendar token is invalid or expired. Re-run OAuth login.")
    return creds
