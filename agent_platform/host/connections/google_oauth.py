"""Google-specific web OAuth adapter and deployment configuration."""

from __future__ import annotations

import json
import logging
import os
from typing import Any
from urllib.parse import urlencode, urlparse

from sqlalchemy import Engine

from agent_platform.host.connections.contracts import ConnectionServiceError, OAuthGrant
from agent_platform.host.connections.credentials import (
    AesGcmSecretCipher,
    CredentialEncryptionError,
    StaticEncryptionKeyRing,
)
from agent_platform.host.connections.service import OAuthConnectionService

# Stable credential namespace preserves existing encrypted Calendar grants.
# Workspace services now share this account; changing the ID needs AAD migration.
GOOGLE_PROVIDER = "google-calendar"
GOOGLE_SCOPES = (
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
)


class GoogleWebOAuthProvider:
    """Google web-server OAuth adapter. Provider libraries load only when used."""

    def __init__(self, *, client_id: str, client_secret: str, redirect_uri: str) -> None:
        parsed_redirect = urlparse(redirect_uri)
        loopback_http = parsed_redirect.scheme == "http" and parsed_redirect.hostname in {
            "localhost",
            "127.0.0.1",
            "::1",
        }
        if (
            not client_id
            or not client_secret
            or not parsed_redirect.netloc
            or (parsed_redirect.scheme != "https" and not loopback_http)
        ):
            raise ValueError("Google OAuth requires an HTTPS callback, except local loopback.")
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri

    @classmethod
    def from_environment(cls) -> GoogleWebOAuthProvider:
        return cls(
            client_id=os.environ.get("GOOGLE_OAUTH_CLIENT_ID", ""),
            client_secret=os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", ""),
            redirect_uri=os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", ""),
        )

    def _flow(self, *, state: str, code_verifier: str, scopes: tuple[str, ...] = ()) -> Any:
        from google_auth_oauthlib.flow import Flow

        client_config = {
            "web": {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [self.redirect_uri],
            }
        }
        flow = Flow.from_client_config(
            client_config,
            scopes=list(scopes or GOOGLE_SCOPES),
            state=state,
            code_verifier=code_verifier,
            autogenerate_code_verifier=False,
        )
        flow.redirect_uri = self.redirect_uri
        return flow

    def authorization_url(
        self, *, state: str, code_verifier: str, scopes: tuple[str, ...] = ()
    ) -> str:
        flow = self._flow(state=state, code_verifier=code_verifier, scopes=scopes)
        url, _ = flow.authorization_url(
            access_type="offline",
            prompt="consent",
        )
        return url

    def exchange_code(
        self, *, state: str, code: str, code_verifier: str, scopes: tuple[str, ...] = ()
    ) -> OAuthGrant:
        from google.auth.transport.requests import Request
        from google.oauth2 import id_token

        flow = self._flow(state=state, code_verifier=code_verifier, scopes=scopes)
        step = "fetch_token"
        try:
            flow.fetch_token(code=code)
            step = "read_credentials"
            credentials = flow.credentials
            granted_scopes = tuple(credentials.granted_scopes or ())
            if not set(scopes or GOOGLE_SCOPES).issubset(granted_scopes):
                raise ConnectionServiceError("Google did not grant the requested service access.")
            if not credentials.refresh_token:
                raise ConnectionServiceError(
                    "Google did not provide a refresh token. Try connecting again."
                )
            if not credentials.id_token:
                raise ConnectionServiceError("Google did not return a verified account identity.")
            step = "verify_id_token"
            claims = id_token.verify_oauth2_token(credentials.id_token, Request(), self.client_id)
            subject = claims.get("sub")
            email = claims.get("email")
            if (
                not isinstance(subject, str)
                or not subject
                or not isinstance(email, str)
                or not email
                or claims.get("email_verified") is not True
            ):
                raise ConnectionServiceError("Google account identity is incomplete.")
            step = "serialize_credentials"
            return OAuthGrant(
                provider_subject=subject,
                display_account=email,
                granted_scopes=granted_scopes,
                token_json=credentials.to_json(),
            )
        except ConnectionServiceError:
            raise
        except Warning as exc:
            logging.getLogger(__name__).warning("Google OAuth scope mismatch at step=%s", step)
            raise ConnectionServiceError(
                "Google returned different permissions than requested. "
                "Approve Calendar access and try again."
            ) from exc
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "Google OAuth exchange failed at step=%s error=%s", step, type(exc).__name__
            )
            raise ConnectionServiceError(
                "Google sign-in could not be verified. Start again in Tools."
            ) from exc

    def credentials_from_json(self, token_json: str) -> tuple[Any, str | None]:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        try:
            info = json.loads(token_json)
            credentials = Credentials.from_authorized_user_info(info)
            if credentials.expired and credentials.refresh_token:
                credentials.refresh(Request())
                return credentials, credentials.to_json()
            if not credentials.valid:
                raise ConnectionServiceError("Google connection expired. Reconnect in Tools.")
            return credentials, None
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            raise ConnectionServiceError(
                "Stored Google connection is invalid. Reconnect in Tools."
            ) from exc

    def revoke(self, token_json: str) -> None:
        from google.auth.transport.requests import Request

        try:
            info = json.loads(token_json)
            if not isinstance(info, dict):
                raise ValueError("Invalid token JSON")
            token = info.get("refresh_token") or info.get("token")
            if not isinstance(token, str) or not token:
                raise ConnectionServiceError(
                    "Stored Google connection is invalid. Reconnect in Tools."
                )
            response = Request()(
                "https://oauth2.googleapis.com/revoke",
                method="POST",
                body=urlencode({"token": token}).encode("utf-8"),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=10,
            )
            if response.status == 200:
                return
            if response.status == 400:
                try:
                    payload = json.loads(response.data.decode("utf-8"))
                except ValueError, UnicodeDecodeError:
                    payload = {}
                if isinstance(payload, dict) and payload.get("error") == "invalid_token":
                    return
            logging.getLogger(__name__).warning(
                "Google OAuth revoke returned HTTP %s", response.status
            )
            raise ConnectionServiceError(
                "Google did not confirm disconnect. Keep the connection and try again."
            )
        except ConnectionServiceError:
            raise
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "Google OAuth revoke failed error=%s", type(exc).__name__
            )
            raise ConnectionServiceError(
                "Google did not confirm disconnect. Keep the connection and try again."
            ) from exc


def build_google_connection_service(
    engine: Engine,
) -> OAuthConnectionService | None:
    """Build the hosted integration only when Google OAuth and encryption are configured."""
    relevant_values = (
        os.environ.get("GOOGLE_OAUTH_CLIENT_ID", ""),
        os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", ""),
        os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", ""),
        os.environ.get("AGENT_PLATFORM_CONNECTION_KEYS_JSON", ""),
        os.environ.get("AGENT_PLATFORM_CONNECTION_ACTIVE_KEY_ID", ""),
    )
    if not any(relevant_values):
        return None
    if not all(relevant_values):
        raise ConnectionServiceError("Google Calendar connection configuration is incomplete.")
    try:
        keys = StaticEncryptionKeyRing.from_environment()
        provider = GoogleWebOAuthProvider.from_environment()
        return OAuthConnectionService(
            provider_id=GOOGLE_PROVIDER,
            engine=engine,
            provider=provider,
            cipher=AesGcmSecretCipher(keys),
        )
    except (ValueError, CredentialEncryptionError) as exc:
        raise ConnectionServiceError(
            "Google Calendar connection configuration is invalid."
        ) from exc
