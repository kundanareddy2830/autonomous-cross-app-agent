"""Groq SDK transport for the product's existing JSON planner contract."""

import json
import os
from urllib.request import Request

from .hosted import HostedError, HostedErrorCode, _MAX_RESPONSE_BYTES, _status_failure
from .planning_model import ProviderError, ProviderErrorCode

BASE = "https://api.groq.com"
ENDPOINT = BASE + "/openai/v1/chat/completions"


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
        raise _status_failure(error.status_code, code) from None
    except (groq.APITimeoutError, httpx.TimeoutException):
        raise ProviderError(ProviderErrorCode.TIMEOUT) from None
    except (groq.APIConnectionError, httpx.TransportError):
        raise HostedError(HostedErrorCode.CONNECTIVITY) from None
    except (groq.APIError, httpx.HTTPError):
        raise ProviderError(ProviderErrorCode.INVALID_RESPONSE) from None
