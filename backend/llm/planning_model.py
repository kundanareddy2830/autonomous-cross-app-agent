"""Provider-independent plan generation and a scripted offline model."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from backend.state.schemas import NonnegativeCount, Schema


@dataclass(frozen=True, slots=True)
class PlannerPrompt:
    system: str
    user: str
    attempt: int
    require_plan: bool = False


class TokenUsage(Schema):
    prompt_tokens: NonnegativeCount | None = None
    completion_tokens: NonnegativeCount | None = None
    total_tokens: NonnegativeCount | None = None


@dataclass(frozen=True, slots=True)
class ModelReply:
    content: str
    usage: TokenUsage | None = None


class ProviderErrorCode(StrEnum):
    TIMEOUT = "provider_timeout"
    UNAVAILABLE = "provider_unavailable"
    INVALID_RESPONSE = "invalid_provider_response"


class ProviderError(RuntimeError):
    def __init__(self, code: ProviderErrorCode, usage: TokenUsage | None = None) -> None:
        self.code = code
        self.usage = usage
        super().__init__(code.value)


class PlannerModel(Protocol):
    @property
    def name(self) -> str: ...

    def generate(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply: ...


class MockPlannerModel:
    """Replay fixed replies by attempt number. It does not infer a plan."""

    name = "scripted-mock"

    def __init__(self, replies: tuple[str | ModelReply, ...]) -> None:
        if not replies:
            raise ValueError("the mock requires at least one reply")
        self._replies = replies

    def generate(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply:
        reply = self._replies[min(prompt.attempt - 1, len(self._replies) - 1)]
        return ModelReply(reply) if isinstance(reply, str) else reply
