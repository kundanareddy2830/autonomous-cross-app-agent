"""Optional hosted adapter for JSON-mode Chat Completions endpoints."""

import json
import os
from collections.abc import Callable
from http.client import HTTPException
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import ValidationError

from .planning_model import ModelReply, PlannerPrompt, ProviderError, ProviderErrorCode, TokenUsage

_MAX_RESPONSE_BYTES = 512 * 1024
Transport = Callable[[Request, float], bytes]


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward authorization or the prompt to a redirected destination.
        return None


def _send(request: Request, timeout: float) -> bytes:
    with build_opener(_RejectRedirects()).open(request, timeout=timeout) as response:
        return response.read(_MAX_RESPONSE_BYTES + 1)


def _parse_usage(value: object) -> TokenUsage | None:
    if not isinstance(value, dict):
        return None
    try:
        usage = TokenUsage.model_validate({
            name: value[name] for name in TokenUsage.model_fields if name in value
        })
    except ValidationError:
        return None
    return usage if usage.model_fields_set else None


class HostedPlannerModel:
    """The application must explicitly choose this adapter and trust its endpoint."""

    def __init__(
        self, *, endpoint: str, model: str, api_key: str, transport: Transport = _send,
    ) -> None:
        parsed = urlsplit(endpoint)
        if (
            parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment
        ):
            raise ValueError("hosted planner endpoint must be an HTTPS URL without credentials, query or fragment")
        if not model.strip() or not api_key.strip() or "\r" in api_key or "\n" in api_key:
            raise ValueError("hosted planner requires a model and an API key")
        self._endpoint = endpoint
        self._model = model
        self._api_key = api_key
        self._transport = transport

    @property
    def name(self) -> str:
        return f"hosted:{self._model}"

    @classmethod
    def from_environment(cls) -> "HostedPlannerModel":
        endpoint, model, key = (
            os.getenv(name, "") for name in ("PPAE_LLM_ENDPOINT", "PPAE_LLM_MODEL", "PPAE_LLM_API_KEY")
        )
        return cls(endpoint=endpoint, model=model, api_key=key)

    def generate(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply:
        body = json.dumps({
            "model": self._model,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
            "response_format": {"type": "json_object"},
            "max_completion_tokens": 4096,
        }).encode("utf-8")
        request = Request(self._endpoint, data=body, headers={
            "Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json",
        }, method="POST")
        try:
            response = self._transport(request, timeout)
        except TimeoutError:
            raise ProviderError(ProviderErrorCode.TIMEOUT) from None
        except URLError as error:
            code = ProviderErrorCode.TIMEOUT if isinstance(error.reason, TimeoutError) else ProviderErrorCode.UNAVAILABLE
            raise ProviderError(code) from None
        except (HTTPException, OSError):
            raise ProviderError(ProviderErrorCode.UNAVAILABLE) from None
        if len(response) > _MAX_RESPONSE_BYTES:
            raise ProviderError(ProviderErrorCode.INVALID_RESPONSE)

        usage = None
        try:
            decoded = json.loads(response)
            usage = _parse_usage(decoded.get("usage"))
            choice, = decoded["choices"]
            message = choice["message"]
            content = message["content"]
            if (
                choice["finish_reason"] != "stop" or message.get("refusal") or message.get("tool_calls")
                or not isinstance(content, str) or not content.strip()
            ):
                raise ValueError("invalid completion")
        except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
            raise ProviderError(ProviderErrorCode.INVALID_RESPONSE, usage) from None
        return ModelReply(content=content, usage=usage)
