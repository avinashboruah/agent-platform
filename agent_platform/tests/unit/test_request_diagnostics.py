"""Private-safe stage evidence for successful calls and upstream timeouts."""

import json

import pytest

from agent_platform.adapters.models.langchain_model import LangChainTaskModel, ModelProviderError
from agent_platform.host.context.assembler import CalendarReadResult, HostContextAssembler
from agent_platform.host.metrics import RequestMetricsStore
from agent_platform.host.storage.db import create_host_engine, upgrade_schema
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request


def request():
    return bind_host_request(
        ClientInput(text="PRIVATE QUESTION", request_key="diagnostic", timezone="UTC"),
        HostContext(
            tenant_id="test",
            user_id="alice",
            actor_id="alice",
            account_id="personal",
            agent_id="life-agent",
            session_id="test",
            source="web",
            privacy_policy="cloud_allowed",
        ),
    )


class DeadlineError(Exception):
    code = 504


@pytest.mark.parametrize("fail_on", [0, 1])
def test_timeout_identifies_initial_or_final_call_without_private_error_text(fail_on):
    calls = []
    metrics = []

    class Client:
        def with_structured_output(self, schema, **kwargs):
            self.schema = schema
            return self

        def invoke(self, messages):
            calls.append(messages)
            if len(calls) - 1 == fail_on:
                raise DeadlineError("PRIVATE ERROR BODY")
            return self.schema(reply="Read first.", calendar_read_date="2027-01-05")

    model = LangChainTaskModel(
        provider_label="Google Gemini",
        model_name="fake",
        api_key="PRIVATE KEY",
        client_factory=lambda **kwargs: Client(),
    )
    with pytest.raises(ModelProviderError) as error:
        model.plan(
            request(),
            memory_notes=(),
            calendar_context_reader=lambda day: "CALENDAR DATA",
            metric_sink=metrics.append,
        )
    last = metrics[-1]
    assert last["phase"] == ("initial_planning" if fail_on == 0 else "final_planning")
    assert last["status_code"] == 504
    assert last["timeout_seconds"] == 20
    assert last["retry_count"] is None
    assert last["section_chars"]["system_instructions"] > 0
    assert last["section_chars"]["output_schema"] > 0
    assert "PRIVATE" not in json.dumps(metrics)
    assert "PRIVATE" not in str(error.value)
    assert "timed out" in str(error.value)
    assert len(calls) == fail_on + 1


def test_calendar_timing_is_separate_and_does_not_inflate_model_counts(tmp_path):
    path = tmp_path / "host.db"
    upgrade_schema(path)
    engine = create_host_engine(path)
    captured = []
    assembler = HostContextAssembler(
        engine=engine,
        calendar_fetcher=lambda req, day, tz: CalendarReadResult(
            status="ok",
            date=day,
            timezone=tz,
        ),
    )
    try:
        assembler.build_records_context(
            request(), calendar_date="2027-01-05", metric_sink=captured.append
        )
    finally:
        engine.dispose()
    assert captured[0]["phase"] == "calendar_read"
    assert captured[0]["elapsed_ms"] >= 0
    assert "2027-01-05" not in json.dumps(captured)
    store = RequestMetricsStore()
    for purpose in ("planning", "calendar"):
        store.record(
            request_id="req",
            tenant_id="test",
            user_id="alice",
            purpose=purpose,
            provider="fake",
            model="fake",
            status="ok",
        )
    summary = store.summary_for_owner(tenant_id="test", user_id="alice")
    assert summary["total_calls"] == 1
    assert summary["calendar_reads"] == 1


def test_offline_comparison_reports_all_stages_and_stays_within_budget():
    from agent_platform.evaluation.latency import run_comparison

    report = run_comparison(model_name="unused-offline")
    assert report["cases_completed"] == report["cases_expected"] == 3
    assert report["provider_invocations"] == 8 <= report["max_provider_invocations"]
    assert all(case["status"] == "completed" for case in report["cases"])
    assert all(case["verified_writes"] == case["proposals"] == 0 for case in report["cases"])
    stages = [stage for case in report["cases"] for stage in case["stages"]]
    assert {stage["phase"] for stage in stages} == {
        "intent_routing",
        "initial_planning",
        "calendar_read",
        "final_planning",
        "memory_recall",
    }
    assert all(
        stage["timeout_seconds"] in {6, 8, 20} for stage in stages if stage["purpose"] != "memory"
    )
    # Reports contain counts/configuration, not even the synthetic question or calendar title.
    serialized = json.dumps(report)
    assert "Explain what a Python list" not in serialized
    assert "Synthetic meeting" not in serialized


def test_routing_http_status_survives_as_numeric_diagnostics():
    from agent_platform.adapters.models.gemini_decision import (
        DecisionRequestError,
        GeminiDecisionRouter,
    )

    def post(*args):
        raise DecisionRequestError("http_error", status_code=504)

    router = GeminiDecisionRouter(api_key="fake", post_json=post)
    result = router.decide(text="Synthetic", enabled_skills=[], privacy_policy="cloud_allowed")
    assert result.status_code == 504
    assert result.error_category == "http_error"


def test_client_setup_failure_is_visible_without_exposing_its_message():
    metrics = []

    def factory(**kwargs):
        raise ModelProviderError("Synthetic client setup failure")

    model = LangChainTaskModel(provider_label="fake", model_name="fake", client_factory=factory)
    with pytest.raises(ModelProviderError):
        model.plan(request(), memory_notes=(), metric_sink=metrics.append)
    assert metrics[0]["phase"] == "initial_planning"
    assert metrics[0]["error_category"] == "ModelProviderError"
    assert "Synthetic client setup failure" not in json.dumps(metrics)
