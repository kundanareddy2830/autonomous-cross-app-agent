"""Explicit, request-limited hosted planning for the local application."""

from backend.llm.hosted import HostedPlannerModel
from backend.llm.planning_model import ModelReply, PlannerModel, PlannerPrompt, ProviderError, ProviderErrorCode


class LimitedPlanner:
    def __init__(self, delegate: PlannerModel, request_limit: int) -> None:
        if not 1 <= request_limit <= 20:
            raise ValueError("Choose a hosted request limit between 1 and 20")
        self._delegate = delegate
        self._remaining = request_limit

    @property
    def name(self) -> str:
        return self._delegate.name

    def generate(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply:
        if not self._remaining:
            raise ProviderError(ProviderErrorCode.UNAVAILABLE)
        self._remaining -= 1
        return self._delegate.generate(prompt, timeout=timeout)


def hosted_planner(opt_in: bool, request_limit: int | None) -> PlannerModel | None:
    if not opt_in and request_limit is None:
        return None
    if not opt_in or request_limit is None or not 1 <= request_limit <= 20:
        raise ValueError("Hosted planning needs explicit opt-in and a request limit of 1 to 20")
    return LimitedPlanner(HostedPlannerModel.from_environment(), request_limit)
