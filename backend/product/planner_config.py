"""Explicit, request-limited hosted planning for the local application."""

import json
from pathlib import Path

from backend.llm.hosted import HostedPlannerModel
from backend.llm.planning_model import ModelReply, PlannerModel, PlannerPrompt, ProviderError, ProviderErrorCode


class RecordedPlanner:
    """Replay operator-supplied model plans for reproducibility without network access."""

    name = "recorded-model-reply"

    def __init__(self, path: Path) -> None:
        with path.open("rb") as stream:
            raw = stream.read(64_001)
        if len(raw) > 64_000:
            raise ValueError("Recorded planner input exceeds its size limit")
        records = json.loads(raw)
        if not isinstance(records, dict) or not 1 <= len(records) <= 8:
            raise ValueError("Expected recorded plans keyed by their exact objectives")
        self._records = records

    def generate(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply:
        objective = json.loads(prompt.user)["objective"]
        if objective not in self._records:
            raise ProviderError(ProviderErrorCode.UNAVAILABLE)
        return ModelReply(json.dumps(self._records[objective]))


class LimitedPlanner:
    def __init__(self, delegate: PlannerModel, request_limit: int) -> None:
        if not 1 <= request_limit <= 20:
            raise ValueError("Choose a hosted request limit between 1 and 20")
        self._delegate = delegate
        self._remaining = request_limit

    @property
    def name(self) -> str:
        return self._delegate.name

    @property
    def disclosure_destination(self) -> str:
        return self._delegate.disclosure_destination

    def generate(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply:
        return self._request(self._delegate.generate, prompt, timeout)

    def generate_workflow(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply:
        generate = getattr(self._delegate, "generate_workflow", self._delegate.generate)
        return self._request(generate, prompt, timeout)

    def _request(self, generate, prompt: PlannerPrompt, timeout: float) -> ModelReply:
        if not self._remaining:
            raise ProviderError(ProviderErrorCode.UNAVAILABLE)
        self._remaining -= 1
        return generate(prompt, timeout=timeout)


def hosted_planner(opt_in: bool, request_limit: int | None) -> PlannerModel | None:
    if not opt_in and request_limit is None:
        return None
    if not opt_in or request_limit is None or not 1 <= request_limit <= 20:
        raise ValueError("Hosted planning needs explicit opt-in and a request limit of 1 to 20")
    return LimitedPlanner(HostedPlannerModel.from_environment(), request_limit)
