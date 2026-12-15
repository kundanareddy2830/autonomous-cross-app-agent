"""Optional hosted adapter for JSON-mode Chat Completions endpoints."""

import json
import os
from collections.abc import Callable
from enum import StrEnum
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import ValidationError

from .planning_model import ModelReply, PlannerPrompt, ProviderError, ProviderErrorCode, TokenUsage

_MAX_RESPONSE_BYTES = 512 * 1024
Transport = Callable[[Request, float], bytes]


def _object_schema(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


_TEXT = {"type": "string"}
_OPTIONAL_TEXT = {"type": ["string", "null"]}
_WORKFLOW_SCHEMA = _object_schema({
    "tasks": {"type": "array", "items": _object_schema({
        "id": _TEXT, "tool": _TEXT, "title": _TEXT,
        "inputs": {"type": "array", "items": _TEXT},
        "arguments": _OPTIONAL_TEXT, "filename": _OPTIONAL_TEXT,
    })},
    "unsupported": {"type": "array", "items": _TEXT},
    "reply": {"anyOf": [_object_schema({"kind": {"type": "string", "enum": ["answer", "clarification"]},
                                        "text": _TEXT}), {"type": "null"}]},
})


class HostedErrorCode(StrEnum):
    AUTHENTICATION = "provider_authentication"
    ACCESS_DENIED = "provider_access_denied"
    MODEL_ACCESS = "provider_model_access"
    LIMIT = "provider_quota_or_rate_limit"
    BAD_REQUEST = "provider_invalid_request"
    CONNECTIVITY = "provider_connectivity"
    OUTPUT_LIMIT = "provider_output_limit"


class HostedError(ProviderError):
    def __init__(self, code: ProviderErrorCode | HostedErrorCode, *, upstream_status: int | None = None,
                 usage: TokenUsage | None = None):
        self.code = code
        self.usage = usage
        self.upstream_status = upstream_status
        RuntimeError.__init__(self, code.value)


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward authorization or the prompt to a redirected destination.
        return None


def _http_failure(error: HTTPError) -> ProviderError:
    # Only recognize explicit machine codes. Messages and headers can contain
    # submitted data and must never become part of an application response.
    status = error.code
    machine_code = None
    try:
        body = json.loads(error.read(8192))
        machine_code = body.get("error", {}).get("code")
    except (AttributeError, ValueError, OSError, HTTPException, RecursionError):
        pass
    finally:
        error.close()
    return _status_failure(status, machine_code)


def _status_failure(status: int, machine_code: object) -> ProviderError:
    if status == 401:
        category = HostedErrorCode.AUTHENTICATION
    elif status == 429 or machine_code in ("insufficient_quota", "rate_limit_exceeded"):
        category = HostedErrorCode.LIMIT
    elif machine_code in ("model_not_found", "model_decommissioned", "model_permission_blocked",
                          "model_permission_blocked_org", "model_permission_blocked_project"):
        category = HostedErrorCode.MODEL_ACCESS
    elif machine_code == "json_validate_failed":
        category = ProviderErrorCode.INVALID_RESPONSE
    else:
        category = {400: HostedErrorCode.BAD_REQUEST, 403: HostedErrorCode.ACCESS_DENIED,
                    408: ProviderErrorCode.TIMEOUT, 422: HostedErrorCode.BAD_REQUEST,
                    504: ProviderErrorCode.TIMEOUT}.get(status, ProviderErrorCode.UNAVAILABLE)
    return HostedError(category, upstream_status=status)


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
        self, *, endpoint: str, model: str, api_key: str, transport: Transport | None = None,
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
        if parsed.hostname == "api.groq.com" and transport is None:
            from .groq_transport import ENDPOINT, send
            if endpoint != ENDPOINT:
                raise ValueError("Use the full Groq chat completions endpoint")
            self._transport = send
        else:
            self._transport = transport or _send

    @property
    def name(self) -> str:
        return f"hosted:{self._model}"

    @property
    def disclosure_destination(self) -> str:
        return self._endpoint

    @classmethod
    def from_environment(cls) -> "HostedPlannerModel":
        endpoint, model, key = (
            os.getenv(name, "") for name in ("PPAE_LLM_ENDPOINT", "PPAE_LLM_MODEL", "PPAE_LLM_API_KEY")
        )
        return cls(endpoint=endpoint, model=model, api_key=key)

    def generate(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply:
        return self._generate(prompt, timeout=timeout, max_tokens=4096)

    def generate_workflow(self, prompt: PlannerPrompt, *, timeout: float) -> ModelReply:
        return self._generate(prompt, timeout=timeout, max_tokens=8192)

    def _generate(self, prompt: PlannerPrompt, *, timeout: float, max_tokens: int) -> ModelReply:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
            "response_format": {"type": "json_object"},
            "max_completion_tokens": max_tokens,
        }
        if max_tokens > 4096 and urlsplit(self._endpoint).hostname == "api.groq.com" and self._model in {
            "openai/gpt-oss-20b", "openai/gpt-oss-120b"
        }:
            payload["reasoning_effort"] = "low"
            payload["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "workspace_plan", "strict": True, "schema": _WORKFLOW_SCHEMA}}
            payload["messages"][0]["content"] += (
                ' Use the supplied JSON schema as the final wire format. In a workflow, reply is null. '
                'For a question or clarification, put kind and text in reply and return empty tasks and unsupported arrays. '
                'Encode any structured tool arguments as a JSON object serialized inside the arguments string. '
                'Use null for unused filename and arguments and an empty array for unused inputs.'
            )
        body = json.dumps(payload).encode("utf-8")
        request = Request(self._endpoint, data=body, headers={
            "Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json",
        }, method="POST")
        try:
            response = self._transport(request, timeout)
        except HTTPError as error:
            raise _http_failure(error) from None
        except TimeoutError:
            raise ProviderError(ProviderErrorCode.TIMEOUT) from None
        except URLError as error:
            code = ProviderErrorCode.TIMEOUT if isinstance(error.reason, TimeoutError) else HostedErrorCode.CONNECTIVITY
            raise HostedError(code) from None
        except OSError:
            raise HostedError(HostedErrorCode.CONNECTIVITY) from None
        except HTTPException:
            raise ProviderError(ProviderErrorCode.UNAVAILABLE) from None
        if len(response) > _MAX_RESPONSE_BYTES:
            raise ProviderError(ProviderErrorCode.INVALID_RESPONSE)

        usage = None
        try:
            decoded = json.loads(response)
            usage = _parse_usage(decoded.get("usage"))
            choice, = decoded["choices"]
            if choice.get("finish_reason") == "length":
                raise HostedError(HostedErrorCode.OUTPUT_LIMIT, usage=usage)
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
