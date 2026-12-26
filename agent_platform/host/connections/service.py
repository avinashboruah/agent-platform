"""Shared owner-scoped OAuth lifecycle and encrypted credential persistence."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import Engine, delete, false, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agent_platform.host.connections.contracts import (
    ConnectionServiceError,
    OAuthProvider,
    PendingOAuth,
)
from agent_platform.host.connections.credentials import (
    AesGcmSecretCipher,
    CredentialEncryptionError,
    EncryptedSecret,
)
from agent_platform.host.storage.schema import oauth_pending_states, provider_connections

_STATE_TTL = timedelta(minutes=10)


class OAuthConnectionService:
    """Owns per-user OAuth state and encrypted provider credentials."""

    def __init__(
        self,
        *,
        provider_id: str,
        engine: Engine,
        provider: OAuthProvider,
        cipher: AesGcmSecretCipher,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not provider_id or len(provider_id) > 64:
            raise ValueError("Provider ID must contain 1 to 64 characters.")
        self.provider_id = provider_id
        self._engine = engine
        self._provider = provider
        self._cipher = cipher
        self._clock = clock

    def start(
        self,
        *,
        tenant_id: str,
        user_id: str,
        session_token: str,
        return_origin: str,
        scopes: tuple[str, ...] = (),
        connector_id: str | None = None,
    ) -> str:
        if not session_token:
            raise ConnectionServiceError(
                "A signed-in browser session is required to connect Provider."
            )
        account = self._connection_row(tenant_id=tenant_id, user_id=user_id)
        state = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(64)
        protected_verifier = self._cipher.encrypt(
            json.dumps(
                {
                    "verifier": code_verifier,
                    "scopes": scopes,
                    "connector_id": connector_id,
                    "account_version": account["connection_id"] if account else None,
                }
            ),
            tenant_id=tenant_id,
            user_id=user_id,
            provider=self.provider_id,
            connection_id=_sha256(state),
        )
        verifier_json = json.dumps(
            {
                "key_id": protected_verifier.key_id,
                "nonce": base64.b64encode(protected_verifier.nonce).decode("ascii"),
                "ciphertext": base64.b64encode(protected_verifier.ciphertext).decode("ascii"),
            }
        )
        now = self._clock().astimezone(UTC)
        expires_at = now + _STATE_TTL
        session_hash = _sha256(session_token)
        with self._engine.begin() as conn:
            conn.execute(
                delete(oauth_pending_states).where(
                    oauth_pending_states.c.expires_at < _time_string(now)
                )
            )
            conn.execute(
                oauth_pending_states.insert().values(
                    state_hash=_sha256(state),
                    verifier_json=verifier_json,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    session_hash=session_hash,
                    provider=self.provider_id,
                    return_origin=return_origin,
                    created_at=_time_string(now),
                    expires_at=_time_string(expires_at),
                )
            )
        try:
            return self._provider.authorization_url(
                state=state, code_verifier=code_verifier, scopes=scopes
            )
        except Exception as exc:
            with self._engine.begin() as conn:
                conn.execute(
                    delete(oauth_pending_states).where(
                        oauth_pending_states.c.state_hash == _sha256(state)
                    )
                )
            raise ConnectionServiceError(
                "Provider sign-in could not start. Try again later."
            ) from exc

    def consume_state(
        self,
        *,
        state: str,
        tenant_id: str,
        user_id: str,
        session_token: str,
    ) -> PendingOAuth:
        now = self._clock().astimezone(UTC)
        statement = (
            update(oauth_pending_states)
            .where(
                oauth_pending_states.c.state_hash == _sha256(state),
                oauth_pending_states.c.tenant_id == tenant_id,
                oauth_pending_states.c.user_id == user_id,
                oauth_pending_states.c.session_hash == _sha256(session_token),
                oauth_pending_states.c.provider == self.provider_id,
                oauth_pending_states.c.expires_at > _time_string(now),
                oauth_pending_states.c.consumed_at.is_(None),
            )
            .values(consumed_at=_time_string(now))
            .returning(
                oauth_pending_states.c.verifier_json,
                oauth_pending_states.c.tenant_id,
                oauth_pending_states.c.user_id,
                oauth_pending_states.c.session_hash,
                oauth_pending_states.c.return_origin,
                oauth_pending_states.c.expires_at,
            )
        )
        with self._engine.begin() as conn:
            row = conn.execute(statement).mappings().first()
        if row is None:
            raise ConnectionServiceError("Provider sign-in expired or belongs to another session.")
        if not row["verifier_json"]:
            raise ConnectionServiceError("Sign-in started before an upgrade. Start again in Tools.")
        try:
            data = json.loads(row["verifier_json"])
            code_verifier = self._cipher.decrypt(
                EncryptedSecret(
                    key_id=data["key_id"],
                    nonce=base64.b64decode(data["nonce"], validate=True),
                    ciphertext=base64.b64decode(data["ciphertext"], validate=True),
                ),
                tenant_id=tenant_id,
                user_id=user_id,
                provider=self.provider_id,
                connection_id=_sha256(state),
            )
        except (ValueError, KeyError, TypeError, CredentialEncryptionError) as exc:
            raise ConnectionServiceError(
                "Sign-in could not be verified. Start again in Tools."
            ) from exc
        # Older sign-ins stored just the verifier; new requests include consent metadata.
        context = (
            json.loads(code_verifier)
            if code_verifier.startswith("{")
            else {"verifier": code_verifier}
        )
        return PendingOAuth(
            account_version=context.get("account_version"),
            scopes=tuple(context.get("scopes", ())),
            connector_id=context.get("connector_id"),
            code_verifier=context["verifier"],
            provider_id=self.provider_id,
            tenant_id=row["tenant_id"],
            user_id=row["user_id"],
            session_hash=row["session_hash"],
            return_origin=row["return_origin"],
            expires_at=datetime.fromisoformat(row["expires_at"]),
        )

    def finish(self, *, pending: PendingOAuth, state: str, code: str) -> str:
        if pending.provider_id != self.provider_id:
            raise ConnectionServiceError("Sign-in belongs to another provider.")
        existing = self._connection_row(tenant_id=pending.tenant_id, user_id=pending.user_id)
        if pending.account_version != (existing["connection_id"] if existing else None):
            raise ConnectionServiceError(
                "Google connection changed during sign-in. Start again in Tools."
            )
        grant = self._provider.exchange_code(
            state=state, code=code, code_verifier=pending.code_verifier, scopes=pending.scopes
        )
        if existing is not None and existing["provider_subject"] != grant.provider_subject:
            raise ConnectionServiceError(
                "Choose the same Google account as your existing connection."
            )
        if not set(pending.scopes).issubset(grant.granted_scopes):
            raise ConnectionServiceError(
                "Required permissions were not granted. Try again in Tools."
            )
        connection_id = f"con_{uuid4().hex}"
        try:
            encrypted = self._cipher.encrypt(
                grant.token_json,
                tenant_id=pending.tenant_id,
                user_id=pending.user_id,
                provider=self.provider_id,
                connection_id=connection_id,
            )
        except CredentialEncryptionError as exc:
            raise ConnectionServiceError(
                "Provider connection could not be stored securely. Try again later."
            ) from exc
        now = _time_string(self._clock().astimezone(UTC))
        values = {
            "connection_id": connection_id,
            "tenant_id": pending.tenant_id,
            "user_id": pending.user_id,
            "provider": self.provider_id,
            "provider_subject": grant.provider_subject,
            "display_account": grant.display_account,
            "scopes_json": json.dumps(sorted(grant.granted_scopes), separators=(",", ":")),
            "encryption_key_id": encrypted.key_id,
            "nonce": encrypted.nonce,
            "token_ciphertext": encrypted.ciphertext,
            "created_at": now,
            "updated_at": now,
        }
        statement = sqlite_insert(provider_connections).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[
                provider_connections.c.tenant_id,
                provider_connections.c.user_id,
                provider_connections.c.provider,
            ],
            set_={
                "connection_id": connection_id,
                "provider_subject": grant.provider_subject,
                "display_account": grant.display_account,
                "scopes_json": values["scopes_json"],
                "encryption_key_id": encrypted.key_id,
                "nonce": encrypted.nonce,
                "token_ciphertext": encrypted.ciphertext,
                "updated_at": now,
            },
            where=(provider_connections.c.connection_id == existing["connection_id"])
            if existing
            else false(),
        )
        try:
            with self._engine.begin() as conn:
                # Serialize only the short commit, never the provider exchange.
                conn.exec_driver_sql("BEGIN IMMEDIATE")
                current_id = conn.execute(
                    select(provider_connections.c.connection_id).where(
                        provider_connections.c.tenant_id == pending.tenant_id,
                        provider_connections.c.user_id == pending.user_id,
                        provider_connections.c.provider == self.provider_id,
                    )
                ).scalar_one_or_none()
                if current_id != pending.account_version:
                    raise ConnectionServiceError(
                        "Connection changed during sign-in. Start again in Tools."
                    )
                saved = conn.execute(statement)
                if saved.rowcount != 1:
                    raise ConnectionServiceError(
                        "Google connection changed during sign-in. Start again in Tools."
                    )
        except Exception as exc:
            raise ConnectionServiceError(
                "Provider connection could not be saved. Try connecting again."
            ) from exc
        return grant.display_account

    def status(self, *, tenant_id: str, user_id: str) -> dict[str, Any]:
        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    select(
                        provider_connections.c.display_account,
                        provider_connections.c.scopes_json,
                        provider_connections.c.updated_at,
                    ).where(
                        provider_connections.c.tenant_id == tenant_id,
                        provider_connections.c.user_id == user_id,
                        provider_connections.c.provider == self.provider_id,
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return {"connected": False, "connected_account": None, "granted_scopes": []}
        return {
            "connected": True,
            "connected_account": row["display_account"],
            "granted_scopes": json.loads(row["scopes_json"]),
            "connected_at": row["updated_at"],
        }

    def credentials(self, *, tenant_id: str, user_id: str) -> Any | None:
        row = self._connection_row(tenant_id=tenant_id, user_id=user_id)
        if row is None:
            return None
        encrypted = EncryptedSecret(
            key_id=row["encryption_key_id"],
            nonce=row["nonce"],
            ciphertext=row["token_ciphertext"],
        )
        token_json = self._cipher.decrypt(
            encrypted,
            tenant_id=tenant_id,
            user_id=user_id,
            provider=self.provider_id,
            connection_id=row["connection_id"],
        )
        credentials, refreshed_json = self._provider.credentials_from_json(token_json)
        if refreshed_json:
            refreshed = self._cipher.encrypt(
                refreshed_json,
                tenant_id=tenant_id,
                user_id=user_id,
                provider=self.provider_id,
                connection_id=row["connection_id"],
            )
            with self._engine.begin() as conn:
                conn.execute(
                    update(provider_connections)
                    .where(
                        provider_connections.c.connection_id == row["connection_id"],
                        provider_connections.c.updated_at == row["updated_at"],
                        provider_connections.c.tenant_id == tenant_id,
                        provider_connections.c.user_id == user_id,
                    )
                    .values(
                        encryption_key_id=refreshed.key_id,
                        nonce=refreshed.nonce,
                        token_ciphertext=refreshed.ciphertext,
                        updated_at=_time_string(self._clock().astimezone(UTC)),
                    )
                )
        return credentials

    def disconnect(self, *, tenant_id: str, user_id: str) -> bool:
        row = self._connection_row(tenant_id=tenant_id, user_id=user_id)
        if row is None:
            return False
        encrypted = EncryptedSecret(
            key_id=row["encryption_key_id"],
            nonce=row["nonce"],
            ciphertext=row["token_ciphertext"],
        )
        try:
            token_json = self._cipher.decrypt(
                encrypted,
                tenant_id=tenant_id,
                user_id=user_id,
                provider=self.provider_id,
                connection_id=row["connection_id"],
            )
            self._provider.revoke(token_json)
        except CredentialEncryptionError as exc:
            raise ConnectionServiceError(
                "Stored Provider connection could not be verified. Keep it and contact support."
            ) from exc
        except ConnectionServiceError:
            raise
        except Exception as exc:
            raise ConnectionServiceError(
                "Provider did not confirm disconnect. Keep the connection and try again."
            ) from exc
        with self._engine.begin() as conn:
            conn.execute(
                delete(provider_connections).where(
                    provider_connections.c.tenant_id == tenant_id,
                    provider_connections.c.user_id == user_id,
                    provider_connections.c.provider == self.provider_id,
                    provider_connections.c.connection_id == row["connection_id"],
                )
            )
        return True

    def _connection_row(self, *, tenant_id: str, user_id: str) -> dict[str, Any] | None:
        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    select(provider_connections).where(
                        provider_connections.c.tenant_id == tenant_id,
                        provider_connections.c.user_id == user_id,
                        provider_connections.c.provider == self.provider_id,
                    )
                )
                .mappings()
                .first()
            )
        return dict(row) if row is not None else None


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _time_string(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()
