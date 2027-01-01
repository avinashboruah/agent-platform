"""Typed host domain errors with safe public codes."""

from __future__ import annotations


class HostError(Exception):
    """Base error for host policy, storage, approval, and execution failures."""

    code: str = "host_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class PlanningBudgetError(HostError):
    code = "planning_budget_exceeded"


class InvalidActionError(HostError):
    code = "invalid_action"


class NotFoundError(HostError):
    code = "not_found"


class PermissionDeniedError(HostError):
    code = "permission_denied"


class RequestKeyConflictError(HostError):
    code = "request_key_conflict"


class ReminderConflictError(HostError):
    code = "reminder_conflict"


class RecordConflictError(HostError):
    code = "record_conflict"


class ApprovalConflictError(HostError):
    code = "approval_conflict"


class OperationCancelledError(HostError):
    code = "operation_cancelled"
