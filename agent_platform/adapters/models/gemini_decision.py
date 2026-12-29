"""Gemini Decision 2 adapter for combined skill routing and explicit action-intent gating.

Uses the `v1beta/decisions` REST endpoint with zero extra dependencies and zero output tokens.
Supplies clear allowed outcomes (`save_task`, `create_reminder`, `both`, `none`) rather than
rigid keyword matching. Strictly blocked when `privacy_policy != "cloud_allowed"`.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

from agent_platform.host.security.masking import StreamingSecretMasker
from agent_platform.host.skills.router import SkillSummary

DECISIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/decisions"
DECISION_MODEL = "gemini-decision-2"
ACTION_AUTO_THRESHOLD = 0.70

ActionIntent = Literal["save_task", "create_reminder", "both", "none"]
_ALLOWED_INTENTS = frozenset({"save_task", "create_reminder", "both", "none"})

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DecisionOutcome:
    """Result of one fast decision pass (skill choice + explicit action intent)."""

    skill_id: str | None = None
    skill_confidence: float = 0.0
    action_intent: ActionIntent | None = None
    action_confidence: float = 0.0

    @property
    def allow_auto_tasks(self) -> bool | None:
        """Return True/False when evaluated, or None when decision gate did not run."""
        if self.action_intent is None:
            return None
        return (
            self.action_intent in {"save_task", "both"}
            and self.action_confidence >= ACTION_AUTO_THRESHOLD
        )

    @property
    def allow_auto_reminders(self) -> bool | None:
        """Return True/False when evaluated, or None when decision gate did not run."""
        if self.action_intent is None:
            return None
        return (
            self.action_intent in {"create_reminder", "both"}
            and self.action_confidence >= ACTION_AUTO_THRESHOLD
        )


def _sanitize(text: str, secret: str) -> str:
    masker = StreamingSecretMasker(secrets=(secret,) if secret else ())
    return (masker.push(text) + masker.flush())[:200]


def _default_post_json(
    url: str, payload: dict[str, Any], headers: dict[str, str]
) -> dict[str, Any]:
    req = UrlRequest(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urlopen(req, timeout=6.0) as resp:  # noqa: S310 — fixed HTTPS Google endpoint
        return json.loads(resp.read().decode("utf-8"))


def _choice_confidence(answer: dict[str, Any], choice: str) -> float:
    probs = answer.get("probabilities")
    if isinstance(probs, dict) and isinstance(probs.get(choice), int | float):
        return float(probs[choice])
    if isinstance(answer.get("confidence"), int | float):
        return float(answer["confidence"])
    return 0.0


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
        self._endpoint = endpoint
        self._save_threshold = save_threshold
        self._post_json = post_json or _default_post_json

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def decide(
        self,
        *,
        text: str,
        enabled_skills: Sequence[SkillSummary],
        privacy_policy: str,
    ) -> DecisionOutcome:
        """Run skill routing + explicit action-intent classification in one call."""
        if privacy_policy != "cloud_allowed" or not self._api_key:
            return DecisionOutcome()

        questions: dict[str, Any] = {
            "action_intent": {
                "type": "choice",
                "instructions": (
                    "What write action, if any, did the user explicitly ask the app to perform?"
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

        payload = {"model": self._model, "input": text, "questions": questions}
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        try:
            data = self._post_json(self._endpoint, payload, headers)
        except (HTTPError, URLError, OSError, ValueError, TimeoutError) as exc:
            logger.warning(
                "Gemini Decision 2 request failed (%s): %s",
                type(exc).__name__,
                _sanitize(str(exc), self._api_key),
            )
            return DecisionOutcome()

        answers = data.get("answers") if isinstance(data, dict) else None
        if not isinstance(answers, dict):
            return DecisionOutcome()

        picked_skill: str | None = None
        skill_conf = 0.0
        skill_ans = answers.get("skill")
        if isinstance(skill_ans, dict):
            raw_choice = skill_ans.get("choice")
            if isinstance(raw_choice, str) and raw_choice in allowed_skill_ids:
                picked_skill = raw_choice
                skill_conf = _choice_confidence(skill_ans, raw_choice)

        intent: ActionIntent | None = None
        action_conf = 0.0
        action_ans = answers.get("action_intent")
        if isinstance(action_ans, dict):
            raw_intent = action_ans.get("choice")
            if isinstance(raw_intent, str) and raw_intent in _ALLOWED_INTENTS:
                intent = raw_intent  # type: ignore[assignment]
                action_conf = _choice_confidence(action_ans, raw_intent)

        return DecisionOutcome(
            skill_id=picked_skill,
            skill_confidence=skill_conf,
            action_intent=intent,
            action_confidence=action_conf,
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
