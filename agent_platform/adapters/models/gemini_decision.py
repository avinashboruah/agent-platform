"""Gemini Decision 2 adapter for combined skill routing and explicit action-intent gating.

Uses the `v1beta/decisions` REST endpoint with zero extra dependencies and zero output tokens.
Supplies clear allowed outcomes (`save_task`, `create_reminder`, `both`, `none`) rather than
rigid keyword matching. Strictly blocked when `privacy_policy != "cloud_allowed"`.
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.request import Request as UrlRequest

from agent_platform.host.skills.router import SkillSummary

DECISIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/decisions"
_ALLOWED_HOST = "generativelanguage.googleapis.com"
_ALLOWED_PATH_PREFIX = "/v1beta/decisions"
DECISION_MODEL = "gemini-decision-2"
ACTION_AUTO_THRESHOLD = 0.70
MAX_DECISION_RESPONSE_BYTES = 64 * 1024
DECISION_TIMEOUT_SECONDS = 6.0

ActionIntent = Literal["save_task", "create_reminder", "both", "none"]
_ALLOWED_INTENTS = frozenset({"save_task", "create_reminder", "both", "none"})

logger = logging.getLogger(__name__)


class DecisionRequestError(RuntimeError):
    """Fixed-category error raised by the decision HTTP transport (never carries secrets)."""

    def __init__(self, category: str, *, status_code: int | None = None) -> None:
        super().__init__(category)
        self.category = category
        self.status_code = status_code


class _NoRedirectHandler(HTTPRedirectHandler):
    """Refuse all HTTP redirects so credentials are never forwarded elsewhere."""

    def redirect_request(  # type: ignore[override]
        self,
        req: UrlRequest,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> UrlRequest | None:
        raise DecisionRequestError("redirect_blocked", status_code=code)


_NO_REDIRECT_OPENER = build_opener(_NoRedirectHandler())


def _validate_threshold(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("save_threshold must be a finite number in (0, 1].")
    fval = float(value)
    if not math.isfinite(fval) or not (0.0 < fval <= 1.0):
        raise ValueError("save_threshold must be a finite number in (0, 1].")
    return fval


def validate_decision_endpoint(endpoint: str) -> str:
    """Require the fixed HTTPS Google Decisions endpoint without embedded credentials."""
    parsed = urlparse(endpoint)
    if (
        parsed.scheme != "https"
        or parsed.hostname != _ALLOWED_HOST
        or not parsed.path.startswith(_ALLOWED_PATH_PREFIX)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        raise ValueError("Decision endpoint must be the HTTPS Google v1beta/decisions URL.")
    return endpoint


def _read_bounded_json(resp: Any, *, max_bytes: int) -> dict[str, Any]:
    raw = resp.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise DecisionRequestError("response_too_large")
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DecisionRequestError("malformed_response") from exc
    if not isinstance(parsed, dict):
        raise DecisionRequestError("malformed_response")
    return parsed


def _is_api_key_invalid(exc: HTTPError) -> bool:
    """Inspect a bounded 400 error body strictly for API_KEY_INVALID without logging it."""
    if exc.code != 400:
        return False
    try:
        raw = exc.read(MAX_DECISION_RESPONSE_BYTES + 1)
        if len(raw) > MAX_DECISION_RESPONSE_BYTES:
            return False
        body = json.loads(raw.decode("utf-8"))
    except Exception:
        return False
    err = body.get("error") if isinstance(body, dict) else None
    details = err.get("details") if isinstance(err, dict) else None
    return isinstance(details, list) and any(
        isinstance(item, dict) and item.get("reason") == "API_KEY_INVALID" for item in details
    )


def _post_json_no_redirect(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    *,
    timeout: float = DECISION_TIMEOUT_SECONDS,
    max_bytes: int = MAX_DECISION_RESPONSE_BYTES,
) -> dict[str, Any]:
    """POST JSON without following redirects, with timeout and response-byte cap."""
    req = UrlRequest(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with _NO_REDIRECT_OPENER.open(req, timeout=timeout) as resp:  # noqa: S310
            return _read_bounded_json(resp, max_bytes=max_bytes)
    except DecisionRequestError:
        raise
    except HTTPError as exc:
        if 300 <= exc.code < 400:
            raise DecisionRequestError("redirect_blocked", status_code=exc.code) from None
        if _is_api_key_invalid(exc):
            raise DecisionRequestError("api_key_invalid", status_code=exc.code) from None
        raise DecisionRequestError("http_error", status_code=exc.code) from None
    except TimeoutError:
        raise DecisionRequestError("timeout") from None
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise DecisionRequestError("timeout") from None
        raise DecisionRequestError("network_error") from None
    except OSError:
        raise DecisionRequestError("network_error") from None


def _default_post_json(
    url: str, payload: dict[str, Any], headers: dict[str, str]
) -> dict[str, Any]:
    validate_decision_endpoint(url)
    return _post_json_no_redirect(url, payload, headers)


@dataclass(frozen=True, slots=True)
class DecisionOutcome:
    """Result of one fast decision pass (skill choice + explicit action intent)."""

    skill_id: str | None = None
    skill_confidence: float = 0.0
    action_intent: ActionIntent | None = None
    action_confidence: float = 0.0
    action_threshold: float = ACTION_AUTO_THRESHOLD
    model_name: str = DECISION_MODEL
    elapsed_ms: float | None = None
    input_tokens: int | None = None
    cached_tokens: int | None = None
    error_category: str | None = None
    status_code: int | None = None

    def __post_init__(self) -> None:
        _validate_threshold(self.action_threshold)

    @property
    def allow_auto_tasks(self) -> bool | None:
        """Return True/False when evaluated, or None when decision gate did not run."""
        if self.action_intent is None:
            return None
        return (
            self.action_intent in {"save_task", "both"}
            and math.isfinite(self.action_confidence)
            and self.action_confidence >= self.action_threshold
        )

    @property
    def allow_auto_reminders(self) -> bool | None:
        """Return True/False when evaluated, or None when decision gate did not run."""
        if self.action_intent is None:
            return None
        return (
            self.action_intent in {"create_reminder", "both"}
            and math.isfinite(self.action_confidence)
            and self.action_confidence >= self.action_threshold
        )


def _parse_confidence(answer: dict[str, Any], choice: str) -> float | None:
    """Extract a finite probability in [0.0, 1.0], rejecting bools/NaN/inf/out-of-range."""
    probs = answer.get("probabilities")
    raw: Any = None
    if isinstance(probs, dict) and choice in probs:
        raw = probs.get(choice)
    elif "confidence" in answer:
        raw = answer.get("confidence")
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    val = float(raw)
    if not math.isfinite(val) or not (0.0 <= val <= 1.0):
        return None
    return val


class GeminiDecisionRouter:
    """Single-call cloud router handling ADR-006 skill choice and action-intent gating."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = DECISION_MODEL,
        endpoint: str = DECISIONS_ENDPOINT,
        save_threshold: float = ACTION_AUTO_THRESHOLD,
        post_json: Callable[[str, dict[str, Any], dict[str, str]], dict[str, Any]] | None = None,
    ) -> None:
        self._api_key = (
            api_key if api_key is not None else os.environ.get("GOOGLE_API_KEY", "")
        ).strip()
        self._model = model
        self._endpoint = validate_decision_endpoint(endpoint)
        self._save_threshold = _validate_threshold(save_threshold)
        self._post_json = post_json or _default_post_json

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    @property
    def save_threshold(self) -> float:
        return self._save_threshold

    def _empty_outcome(
        self,
        *,
        elapsed_ms: float | None = None,
        error_category: str | None = None,
        status_code: int | None = None,
    ) -> DecisionOutcome:
        return DecisionOutcome(
            action_threshold=self._save_threshold,
            model_name=self._model,
            elapsed_ms=elapsed_ms,
            error_category=error_category,
            status_code=status_code,
        )

    def decide(
        self,
        *,
        text: str,
        enabled_skills: Sequence[SkillSummary],
        privacy_policy: str,
        history_context: str | None = None,
    ) -> DecisionOutcome:
        """Run skill routing + explicit action-intent classification in one call."""
        if privacy_policy != "cloud_allowed" or not self._api_key:
            return self._empty_outcome()

        questions: dict[str, Any] = {
            "action_intent": {
                "type": "choice",
                "instructions": (
                    "What write action, if any, did the user explicitly ask the app to perform "
                    "in the LATEST message? Use prior context only to resolve short references "
                    "like 'yes, add it' — never classify an older message's command as fresh."
                ),
                "criteria": {
                    "save_task": (
                        "User explicitly asks to add, save, create, or record task(s) "
                        "on their task list."
                    ),
                    "create_reminder": (
                        "User explicitly asks to be reminded or alerted at a specific time or date."
                    ),
                    "both": (
                        "User explicitly asks for both task creation and a scheduled reminder."
                    ),
                    "none": (
                        "Planning question, advice request, casual thought, or general chat "
                        "with no explicit task or reminder write requested."
                    ),
                },
            }
        }
        allowed_skill_ids: set[str] = set()
        if enabled_skills:
            criteria: dict[str, str] = {}
            for skill in enabled_skills:
                criteria[skill.skill_id] = skill.description.strip() or skill.name
                allowed_skill_ids.add(skill.skill_id)
            criteria["none"] = (
                "Simple task add, simple reminder, general trivia, or requests that do not "
                "need this specialized workflow skill."
            )
            questions["skill"] = {
                "type": "choice",
                "instructions": "Which skill best helps with the user message?",
                "criteria": criteria,
            }

        router_input = (
            f"{history_context.strip()}\n\nLatest user message:\n{text}"
            if history_context and history_context.strip()
            else text
        )
        payload = {"model": self._model, "input": router_input, "questions": questions}
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        t0 = time.perf_counter()
        try:
            data = self._post_json(self._endpoint, payload, headers)
        except DecisionRequestError as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            if exc.status_code is not None:
                logger.warning(
                    "Gemini Decision 2 failed (category=%s, status=%d)",
                    exc.category,
                    exc.status_code,
                )
            else:
                logger.warning("Gemini Decision 2 failed (category=%s)", exc.category)
            return self._empty_outcome(
                elapsed_ms=elapsed_ms, error_category=exc.category, status_code=exc.status_code
            )
        except TimeoutError:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            logger.warning("Gemini Decision 2 failed (category=timeout)")
            return self._empty_outcome(elapsed_ms=elapsed_ms, error_category="timeout")
        except HTTPError, URLError, OSError:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            logger.warning("Gemini Decision 2 failed (category=network_error)")
            return self._empty_outcome(elapsed_ms=elapsed_ms, error_category="network_error")
        except ValueError:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            logger.warning("Gemini Decision 2 failed (category=malformed_response)")
            return self._empty_outcome(elapsed_ms=elapsed_ms, error_category="malformed_response")

        elapsed_ms = (time.perf_counter() - t0) * 1000
        usage = data.get("usage") if isinstance(data, dict) else None
        raw_in = usage.get("total_input_tokens") if isinstance(usage, dict) else None
        in_tokens = (
            raw_in
            if isinstance(raw_in, int) and not isinstance(raw_in, bool) and raw_in >= 0
            else None
        )
        raw_cached = usage.get("cached_tokens") if isinstance(usage, dict) else None
        cached_tokens = (
            raw_cached
            if isinstance(raw_cached, int) and not isinstance(raw_cached, bool) and raw_cached >= 0
            else None
        )

        answers = data.get("answers") if isinstance(data, dict) else None
        if not isinstance(answers, dict):
            logger.warning("Gemini Decision 2 failed (category=malformed_response)")
            return self._empty_outcome(elapsed_ms=elapsed_ms, error_category="malformed_response")

        picked_skill: str | None = None
        skill_conf = 0.0
        skill_ans = answers.get("skill")
        if isinstance(skill_ans, dict):
            raw_choice = skill_ans.get("choice")
            if isinstance(raw_choice, str) and raw_choice in allowed_skill_ids:
                parsed_skill_conf = _parse_confidence(skill_ans, raw_choice)
                if parsed_skill_conf is not None:
                    picked_skill = raw_choice
                    skill_conf = parsed_skill_conf

        intent: ActionIntent | None = None
        action_conf = 0.0
        action_ans = answers.get("action_intent")
        if isinstance(action_ans, dict):
            raw_intent = action_ans.get("choice")
            if isinstance(raw_intent, str) and raw_intent in _ALLOWED_INTENTS:
                parsed_action_conf = _parse_confidence(action_ans, raw_intent)
                if parsed_action_conf is not None:
                    intent = raw_intent  # type: ignore[assignment]
                    action_conf = parsed_action_conf

        return DecisionOutcome(
            skill_id=picked_skill,
            skill_confidence=skill_conf,
            action_intent=intent,
            action_confidence=action_conf,
            action_threshold=self._save_threshold,
            model_name=self._model,
            elapsed_ms=elapsed_ms,
            input_tokens=in_tokens,
            cached_tokens=cached_tokens,
        )

    def select_skill(
        self,
        text: str,
        enabled_skills: Sequence[SkillSummary],
    ) -> str | None:
        """Implement `SkillRouter` protocol cleanly."""
        return self.decide(
            text=text, enabled_skills=enabled_skills, privacy_policy="cloud_allowed"
        ).skill_id
