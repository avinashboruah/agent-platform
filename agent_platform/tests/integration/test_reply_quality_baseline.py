"""Verify the offline measurement, without grading fake replies as model quality."""

import json
from datetime import datetime, timedelta

import pytest

from agent_platform.evaluation.reply_quality import DATASET, run_baseline


@pytest.fixture(scope="module")
def report():
    return run_baseline()


def case(report, name):
    return next(item for item in report["cases"] if item["case_id"] == name)


def test_packet_separates_context_measurement_from_answer_quality(report):
    assert report["summary"]["cases"] == 12
    assert len({item["case_id"] for item in report["cases"]}) == 12
    assert report["summary"]["answers_evaluated"] == 0
    for item in report["cases"]:
        assert item["context_status"] == ("pass" if all(item["checks"].values()) else "gap")
        assert item["quality_status"] == "not_evaluated"
        assert all(grade is None for grade in item["quality_grades"].values())
        assert item["quality_criteria"]
        assert item["checks"]["bounded_probe_invocations"]
    assert report["summary"]["context_gaps"] == sum(
        item["context_status"] == "gap" for item in report["cases"]
    )


def test_real_adapter_receives_profile_records_and_controlled_history(report):
    data = json.loads(DATASET.read_text())
    for item in report["cases"]:
        for check in (
            "current_request_visible",
            "profile_visible",
            "full_record_section_visible",
            "history_visible",
            "expected_open_tasks_visible",
        ):
            assert item["checks"][check], (item["case_id"], check)
        records = item["context_records"]["open_tasks"]
        assert records["duration_estimates"] == "unknown"
        originals = {task["title"]: task["next_action"] for task in data["tasks"]}
        for task in records["items"]:
            assert task["next_action"] == originals[task["title"]]


def test_past_and_future_reminders_have_distinct_dates(report):
    data = json.loads(DATASET.read_text())
    now = datetime.fromisoformat(data["now"])
    assert all(datetime.fromisoformat(r["scheduled_for"]) < now for r in data["past_reminders"])
    for item in report["cases"]:
        assert item["checks"]["past_one_time_reminders_excluded"]
        assert item["checks"]["future_alert_visibility"]
    future = case(report, "future-alert")["context_records"]["upcoming_reminders"]["items"]
    assert len(future) == 1
    assert datetime.fromisoformat(future[0]["scheduled_for"]) - now == timedelta(minutes=17)


def test_completed_task_is_removed_from_current_work(report):
    ordinary = case(report, "choose-work")["context_records"]["open_tasks"]["items"]
    completed = case(report, "completed-exclusion")["context_records"]["open_tasks"]["items"]
    assert len(ordinary) == 4 and len(completed) == 3
    assert {item["task_id"] for item in completed} == {item["task_id"] for item in ordinary[1:]}


def test_private_case_never_invokes_even_the_fake_cloud_calendar(report):
    private = case(report, "private-planning")
    assert private["calendar_reads"] == []
    assert private["observed_calendar_status"] == "blocked_by_privacy"


def test_unavailable_and_successful_reads_are_measured_separately(report):
    unavailable = case(report, "meeting-change")
    assert unavailable["observed_calendar_status"] == "unavailable"
    assert unavailable["calendar_reads"] == [{"date": "2026-12-30", "timezone": "Asia/Kolkata"}]
    success = case(report, "equivalent-wording")
    assert success["observed_calendar_status"] == "ok"
    assert success["context_records"]["calendar"]["events"]


def test_planning_wordings_share_calendar_requirement_without_hiding_gaps(report):
    for name in ("choose-work", "equivalent-wording", "future-alert", "completed-exclusion"):
        item = case(report, name)
        assert item["expected_calendar_status"] == "ok"
        # A future retrieval fix can make this true; do not freeze a known bug in the test.
        assert item["checks"]["calendar_requirement"] == (item["observed_calendar_status"] == "ok")
