"""Three bounded synthetic comparisons. Offline by default; --live calls Google."""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from agent_platform.adapters.models.gemini_decision import GeminiDecisionRouter
from agent_platform.adapters.models.google_genai import GoogleGenAIModel
from agent_platform.adapters.models.langchain_model import LangChainTaskModel, TaskDraft
from agent_platform.adapters.models.registry import PROVIDER_SPECS, build_chat_client
from agent_platform.evaluation.reply_quality import DATASET, SCOPE, Case, _request, _seed
from agent_platform.host.config import load_dotenv_file
from agent_platform.host.context.assembler import CalendarReadResult, HostContextAssembler
from agent_platform.host.metrics import RequestMetricsStore
from agent_platform.host.profile.models import ProfileAnswers, ProfileWrite
from agent_platform.host.profile.store import ProfileStore
from agent_platform.host.runtime import run_life_agent_request
from agent_platform.host.storage.db import create_host_engine, upgrade_schema

CASES = (
    ("small", "Explain what a Python list is in one sentence."),
    ("task_planning", "Help me decide what to work on."),
    ("calendar_planning", "Help me plan January 5, 2027 around my calendar."),
)
MAX_PROVIDER_CALLS = 9  # Three routing calls plus at most six main-model invocations.


def run_comparison(
    *, live: bool = False, model_name: str, timeout_seconds: float = 20
) -> dict[str, Any]:
    if not 1 <= timeout_seconds <= 60:
        raise ValueError("Choose a timeout between 1 and 60 seconds.")
    data = json.loads(DATASET.read_text())
    now = datetime.fromisoformat(data["now"])
    calls = 0
    results = []

    def take() -> None:
        nonlocal calls
        if calls >= MAX_PROVIDER_CALLS:
            raise RuntimeError("Synthetic comparison call budget exhausted")
        calls += 1

    def live_factory(**kwargs: Any) -> Any:
        raw = build_chat_client(PROVIDER_SPECS["google"], **kwargs)

        class Raw:
            def with_structured_output(self, schema: Any, **options: Any) -> Any:
                structured = raw.with_structured_output(schema, **options)

                class Bound:
                    def invoke(self, messages: Any) -> Any:
                        take()
                        return structured.invoke(messages)

                return Bound()

        return Raw()

    for name, text in CASES:
        with TemporaryDirectory(prefix="agent-latency-") as directory:
            path = Path(directory)
            upgrade_schema(path / "host.db")
            engine = create_host_engine(path / "host.db")
            store = RequestMetricsStore()
            try:
                _seed(
                    engine,
                    data,
                    Case(case_id=name, request=text, history=[], quality_criteria=["Probe"]),
                    now,
                )
                ProfileStore(engine).write(
                    **SCOPE,
                    change=ProfileWrite(
                        expected_revision=0,
                        action="confirm",
                        answers=ProfileAnswers(
                            preferred_name="Riley",
                            timezone=data["timezone"],
                            situations=["job_search"],
                            situation_details="Building Atlas Assistant; wants help choosing work.",
                        ),
                    ),
                    now=now,
                )

                class OfflineClient:
                    def with_structured_output(
                        self, schema: Any, *, case_name: str = name, **kwargs: Any
                    ) -> Any:
                        class Bound:
                            def invoke(self, messages: Any) -> Any:
                                take()
                                if case_name != "small" and schema is TaskDraft:
                                    return schema(
                                        reply="Read context.",
                                        calendar_read_date="2027-01-05"
                                        if case_name == "calendar_planning"
                                        else data["now"][:10],
                                    )
                                return schema(
                                    reply="Synthetic probe; not evidence of answer quality."
                                )

                        return Bound()

                model = (
                    GoogleGenAIModel(
                        api_key=os.environ["GOOGLE_API_KEY"],
                        model_name=model_name,
                        timeout_seconds=timeout_seconds,
                        client_factory=live_factory,
                    )
                    if live
                    else LangChainTaskModel(
                        provider_label="offline",
                        model_name="fake",
                        is_local=True,
                        timeout_seconds=timeout_seconds,
                        client_factory=lambda **kwargs: OfflineClient(),
                    )
                )

                def post(url: str, payload: dict, headers: dict) -> dict:
                    take()
                    if live:
                        from agent_platform.adapters.models.gemini_decision import (
                            _default_post_json,
                        )

                        return _default_post_json(url, payload, headers)
                    return {"answers": {"action_intent": {"choice": "none", "confidence": 1.0}}}

                router = GeminiDecisionRouter(
                    api_key=os.environ.get("GOOGLE_API_KEY") if live else "fake", post_json=post
                )
                assembler = HostContextAssembler(
                    engine=engine,
                    clock=lambda: now,
                    calendar_fetcher=lambda req, day, tz: CalendarReadResult(
                        status="ok",
                        date=day,
                        timezone=tz,
                        events=(
                            {
                                "summary": "Synthetic meeting",
                                "start": day + "T14:00:00+05:30",
                                "end": day + "T14:30:00+05:30",
                            },
                        ),
                    ),
                )
                started = time.perf_counter()
                status = "completed"
                failure_category = None
                proposals = 0
                verified_writes = 0
                try:
                    outcome = run_life_agent_request(
                        engine=engine,
                        checkpoints_path=path / "checkpoints.db",
                        request=_request(text, name, data["timezone"], "cloud_allowed").model_copy(
                            update={"mode": "execute"}
                        ),
                        model=model,
                        decision_router=router,
                        context_assembler=assembler,
                        metrics_store=store,
                        clock=lambda: now,
                    )
                    status = outcome.result.status
                    proposals = len(outcome.result.proposals)
                    verified_writes = sum(r.state == "verified" for r in outcome.result.receipts)
                except Exception as exc:
                    # Evidence is in numeric/status metrics; never save provider messages.
                    status = "failed"
                    failure_category = type(exc).__name__
                metrics = list(
                    reversed(store.list_for_owner(tenant_id="eval", user_id="synthetic-user"))
                )
                results.append(
                    {
                        "case": name,
                        "status": status,
                        "failure_category": failure_category,
                        "proposals": proposals,
                        "verified_writes": verified_writes,
                        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                        "stages": metrics,
                    }
                )
                if live and any(
                    m["error_category"] == "network_error"
                    or m["error_category"]
                    in {"ConnectError", "ConnectionError", "GoogleNetworkError", "ProxyError"}
                    for m in metrics
                ):
                    break
            finally:
                engine.dispose()
    return {
        "mode": "live-synthetic" if live else "offline-synthetic",
        "model": model_name if live else "fake",
        "timeout_seconds": timeout_seconds,
        "provider_invocations": calls,
        "max_provider_invocations": MAX_PROVIDER_CALLS,
        "cases_completed": len(results),
        "cases_expected": len(CASES),
        "scope": (
            "Temporary host DB/profile/tasks and synthetic calendar. No personal records, "
            "real Calendar reads or reply-quality grading. SDK attempts are not measured."
        ),
        "cases": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--model", default="gemini-3.1-flash-lite")
    parser.add_argument("--timeout-seconds", type=float, default=20)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.live:
        load_dotenv_file(Path(".env"))
        if not os.environ.get("GOOGLE_API_KEY"):
            parser.error("GOOGLE_API_KEY is required; do not paste it into chat.")
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        report = run_comparison(
            live=args.live, model_name=args.model, timeout_seconds=args.timeout_seconds
        )
    finally:
        logging.disable(previous)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "mode": report["mode"],
                "provider_invocations": report["provider_invocations"],
                "results": [
                    {"case": c["case"], "status": c["status"], "elapsed_ms": c["elapsed_ms"]}
                    for c in report["cases"]
                ],
            }
        )
    )
    return 0 if all(c["status"] == "completed" for c in report["cases"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
