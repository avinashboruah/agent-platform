"""Optional host tool interface usable by independent agents and model adapters."""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from agent_platform.shared.contracts import HostRequest


class AgentToolRead(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    connector_id: str = Field(min_length=1, max_length=128)
    tool_name: str = Field(min_length=1, max_length=128)
    mode: Literal["describe", "read"] = "read"
    arguments: dict[str, Any] = Field(default_factory=dict)


class AgentToolProvider(Protocol):
    def catalog(self, request: HostRequest) -> str:
        """Return a bounded menu of currently authorized tools, or an empty string."""
        ...

    def read(self, request: HostRequest, tool: AgentToolRead) -> str:
        """Recheck host authorization and return bounded untrusted data/status."""
        ...
