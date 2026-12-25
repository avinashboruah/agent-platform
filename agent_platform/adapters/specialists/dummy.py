"""Dummy specialist used to validate delegation, outages, late results, and isolation."""

from __future__ import annotations

from agent_platform.host.orchestration.assignments import SpecialistResult


class DummySpecialist:
    """Configurable test specialist returning synthetic results without network access."""

    def __init__(
        self,
        *,
        agent_id: str = "dummy-specialist",
        capabilities: frozenset[str] = frozenset({"research.compare"}),
        cost_units: int = 5,
        outward_action_done: bool = False,
        should_fail: bool = False,
    ) -> None:
        self.agent_id = agent_id
        self.capabilities = capabilities
        self.cost_units = cost_units
        self.outward_action_done = outward_action_done
        self.should_fail = should_fail
        self.received_payloads: list[dict[str, object]] = []

    def run(self, payload: dict[str, object], *, deadline_epoch: float) -> SpecialistResult:
        del deadline_epoch
        self.received_payloads.append(dict(payload))
        if self.should_fail:
            raise RuntimeError("Synthetic specialist crash.")
        return SpecialistResult(
            status="completed",
            output=f"Checked {payload.get('topic', 'item')}.",
            cost_units=self.cost_units,
            outward_action_done=self.outward_action_done,
        )
