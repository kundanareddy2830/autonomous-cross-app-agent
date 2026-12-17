"""Groq SDK transport for the product's existing JSON planner contract."""

import json
import os
from urllib.request import Request

from .hosted import HostedError, HostedErrorCode, _MAX_RESPONSE_BYTES, _status_failure
from .planning_model import ProviderError, ProviderErrorCode

BASE = "https://api.groq.com"
ENDPOINT = BASE + "/openai/v1/chat/completions"


def invalid_request_diagnostics(detail, body):
    detail = detail if isinstance(detail, dict) else {}
    code = detail.get("code")
    message = detail.get("message")
    message = message[:2048].casefold() if isinstance(message, str) else ""
    # Groq may echo input or generated text. Return fixed summaries only.
    summaries = (
        (("context length", "context window", "reduce the length"), "Groq reported a context length problem."),
        (("response_format", "json_schema", "json schema", "structured output"), "Groq reported a structured output configuration problem."),
        (("max_completion_tokens", "max_tokens"), "Groq reported an output token limit problem."),
        (("reasoning_effort",), "Groq reported a reasoning effort parameter problem."),
        (("failed to generate json", "failed_generation"), "Groq reported that JSON generation failed."),
        (("messages",), "Groq reported a message parameter problem."),
    )
    summary = next((summary for terms, summary in summaries if any(term in message for term in terms)),
                   "Groq rejected the request without a recognized diagnostic.")
    form = body["response_format"]
    return {
        "provider": "groq",
        "error_code": code if code in ("invalid_request_error", "invalid_request", "invalid_value",
                                       "json_validate_failed", "context_length_exceeded", "unsupported_value",
                                       "invalid_json_schema", "unsupported_parameter") else None,
        "message_summary": summary,
        "request": {"model": body["model"], "format": form["type"],
                    "strict": form.get("json_schema", {}).get("strict"),
                    "reply_schema_type": (form.get("json_schema", {}).get("schema", {})
                                          .get("properties", {}).get("reply", {}).get("type")),
                    "reasoning_effort": body.get("reasoning_effort"),
                    "max_completion_tokens": body["max_completion_tokens"],
                    "messages": [{"role": item["role"], "utf8_bytes": len(item["content"].encode("utf-8"))}
                                 for item in body["messages"]]},
    }


def send(request: Request, timeout: float) -> bytes:
    try:
        import groq
        import httpx
    except ImportError:
        raise ProviderError(ProviderErrorCode.UNAVAILABLE) from None
    if os.getenv("GROQ_CUSTOM_HEADERS") or os.getenv("GROQ_LOG"):
        raise HostedError(HostedErrorCode.BAD_REQUEST)

    def check_destination(outgoing: httpx.Request) -> None:
        if outgoing.method != "POST" or str(outgoing.url) != ENDPOINT:
            raise ValueError("Unexpected planner destination")

    key = request.get_header("Authorization").removeprefix("Bearer ")
    body = json.loads(request.data)
    try:
        with httpx.Client(follow_redirects=False, timeout=timeout,
                          event_hooks={"request": [check_destination]}) as http:
            with groq.Groq(base_url=BASE, api_key=key, http_client=http,
                           max_retries=0, timeout=timeout) as client:
                with client.chat.completions.with_streaming_response.create(**body) as response:
                    raw = bytearray()
                    for chunk in response.iter_bytes(chunk_size=16_384):
                        raw.extend(chunk)
                        if len(raw) > _MAX_RESPONSE_BYTES:
                            raise ProviderError(ProviderErrorCode.INVALID_RESPONSE)
                    return bytes(raw)
    except groq.APIStatusError as error:
        detail = error.body.get("error") if isinstance(error.body, dict) else None
        code = detail.get("code") if isinstance(detail, dict) else None
        failure = _status_failure(error.status_code, code)
        if error.status_code == 400:
            failure.upstream_diagnostics = invalid_request_diagnostics(detail, body)
        raise failure from None
    except (groq.APITimeoutError, httpx.TimeoutException):
        raise ProviderError(ProviderErrorCode.TIMEOUT) from None
    except (groq.APIConnectionError, httpx.TransportError):
        raise HostedError(HostedErrorCode.CONNECTIVITY) from None
    except (groq.APIError, httpx.HTTPError):
        raise ProviderError(ProviderErrorCode.INVALID_RESPONSE) from None
