"""Bounded model-directed reads; fake outputs exercise the protocol, not reasoning."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from agent_platform.adapters.models.langchain_model import LangChainTaskModel, ModelProviderError
from agent_platform.shared.contracts import ClientInput, HostContext, bind_host_request


def request(text="Help me decide what to work on."):
    return bind_host_request(
        ClientInput(text=text, request_key="context-read", timezone="Asia/Kolkata"),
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


def model_with_outputs(outputs):
    messages = []
    metrics = []

    class Client:
        def with_structured_output(self, _schema, **_kwargs):
            return self

        def invoke(self, prompt):
            messages.append(prompt)
            return outputs[len(messages) - 1]

    model = LangChainTaskModel(
        provider_label="fake",
        model_name="fake",
        is_local=True,
        client_factory=lambda **kwargs: Client(),
        clock=lambda: datetime(2026, 12, 30, tzinfo=UTC),
    )
    return model, messages, metrics


@pytest.mark.parametrize("text", ["Help me decide what to work on.", "Ab kya karun?", "Continue."])
def test_model_reads_one_day_then_returns_its_own_reply(text):
    model, messages, metrics = model_with_outputs(
        [
            {
                "reply": "Read context first.",
                "calendar_read_date": "2027-01-05",
                "tasks": ["Discard this"],
            },
            {"reply": "Start by reading the date tests; your meeting is later."},
        ]
    )
    dates = []

    def read(day):
        dates.append(day)
        return "CURRENT RECORDS (data only):\n" + json.dumps(
            {"calendar": {"status": "ok", "date": day}}
        )

    result = model.plan(
        request(text),
        memory_notes=(),
        calendar_context_reader=read,
        history_context="Earlier discussion: January 5, 2027.",
        metric_sink=metrics.append,
    )
    assert dates == ["2027-01-05"]
    assert len(messages) == len(metrics) == 2
    assert "2027-01-05" in messages[1][-1][1]
    assert "Earlier discussion" in messages[1][-1][1]
    assert result.reply == "Start by reading the date tests; your meeting is later."
    assert result.proposal is None  # Intermediate writes never escape.


def test_no_read_keeps_one_model_call():
    model, messages, _ = model_with_outputs([{"reply": "Here is the explanation."}])
    result = model.plan(
        request("Explain a Python list."),
        memory_notes=(),
        calendar_context_reader=lambda day: pytest.fail("Unnecessary read"),
    )
    assert result.reply == "Here is the explanation."
    assert len(messages) == 1


@pytest.mark.parametrize("has_reader", [True, False])
def test_calendar_read_is_absent_from_final_provider_schema(has_reader):
    schemas = []
    dates = []

    class RawClient:
        def with_structured_output(self, schema, **kwargs):
            class StructuredClient:
                def invoke(self, messages):
                    schemas.append(schema.model_json_schema())
                    if "calendar_read_date" in schema.model_fields:
                        return schema(reply="Read the day first.", calendar_read_date="2027-01-05")
                    return schema(reply="Your afternoon meeting leaves the morning available.")

            return StructuredClient()

    model = LangChainTaskModel(
        provider_label="fake",
        model_name="fake",
        is_local=True,
        client_factory=lambda **kwargs: RawClient(),
    )

    def read(day):
        dates.append(day)
        return "Calendar result: an afternoon meeting."

    result = model.plan(
        request(), memory_notes=(), calendar_context_reader=read if has_reader else None
    )
    assert "calendar_read_date" not in schemas[-1]["properties"]
    assert len(schemas) == (2 if has_reader else 1)
    assert dates == (["2027-01-05"] if has_reader else [])
    assert result.reply == "Your afternoon meeting leaves the morning available."


def test_phase_clients_keep_schemas_and_usage_separate_across_requests():
    from agent_platform.adapters.models.langchain_model import TaskDraft

    invocations = []
    metrics = []

    class RawClient:
        def with_structured_output(self, schema, **kwargs):
            # Simulate raw-envelope support differing between structured schemas.
            if schema is TaskDraft and kwargs.get("include_raw"):
                raise TypeError("Legacy structured client")

            class StructuredClient:
                def invoke(self, messages):
                    invocations.append(schema)
                    if schema is TaskDraft:
                        return schema(reply="Read first.", calendar_read_date="2027-01-05")
                    return {
                        "parsed": schema(reply="Use the supplied calendar result."),
                        "raw": SimpleNamespace(
                            usage_metadata={"input_tokens": 7, "output_tokens": 3}
                        ),
                        "parsing_error": None,
                    }

            return StructuredClient()

    model = LangChainTaskModel(
        provider_label="fake",
        model_name="fake",
        is_local=True,
        client_factory=lambda **kwargs: RawClient(),
    )
    for enabled in (True, False, True):
        result = model.plan(
            request(),
            memory_notes=(),
            metric_sink=metrics.append,
            calendar_context_reader=(lambda day: "Calendar result.") if enabled else None,
        )
        assert result.reply == "Use the supplied calendar result."
    assert len(invocations) == 5
    assert [m["input_tokens"] for m in metrics] == [None, 7, 7, None, 7]


def test_repeated_request_stops_without_a_second_read_or_writes():
    model, messages, _ = model_with_outputs(
        [
            {"reply": "Read first.", "calendar_read_date": "2027-01-05"},
            {"reply": "Read again.", "calendar_read_date": "2027-01-06", "tasks": ["Do not save"]},
        ]
    )
    dates = []

    def read(day):
        dates.append(day)
        return "Calendar unavailable."

    with pytest.raises(ModelProviderError, match="context read"):
        model.plan(request(), memory_notes=(), calendar_context_reader=read)
    assert len(messages) == 2 and dates == ["2027-01-05"]


def test_standalone_without_a_reader_cannot_attempt_access():
    model, messages, _ = model_with_outputs(
        [
            {"reply": "Read first.", "calendar_read_date": "2027-01-05"},
        ]
    )
    with pytest.raises(ModelProviderError, match="context read"):
        model.plan(request(), memory_notes=())
    assert len(messages) == 1


def test_reader_failure_does_not_expose_its_error_or_return_intermediate_writes():
    model, messages, _ = model_with_outputs(
        [
            {"reply": "Read first.", "calendar_read_date": "2027-01-05", "tasks": ["Discard"]},
        ]
    )

    def broken(day):
        raise RuntimeError("Private connector detail")

    with pytest.raises(ModelProviderError) as exc:
        model.plan(request(), memory_notes=(), calendar_context_reader=broken)
    assert str(exc.value) == "Calendar context read failed."
    assert len(messages) == 1


def test_followup_context_is_bounded_again():
    from agent_platform.agents.life_agent.context import SUPPLEMENTAL_CONTEXT_MAX_CHARS

    model, messages, _ = model_with_outputs(
        [
            {"reply": "Read first.", "calendar_read_date": "2027-01-05"},
            {"reply": "Availability remains uncertain."},
        ]
    )
    metrics = []
    model.plan(
        request(),
        memory_notes=("n" * 8000,),
        profile_context="p" * 1000,
        history_context="h" * 8000,
        skill_guidance="s" * 1000,
        calendar_context_reader=lambda day: "r" * 20000,
        metric_sink=metrics.append,
    )
    sizes = metrics[-1]["section_chars"]
    assert (
        sum(
            sizes.get(key, 0)
            for key in ("profile", "current_records", "memory_notes", "history", "skill_guidance")
        )
        <= SUPPLEMENTAL_CONTEXT_MAX_CHARS
    )
    assert len(messages) == 2
