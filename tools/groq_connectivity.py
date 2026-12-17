"""Standalone Groq SDK probe. Default invocation is local inspection only."""

import argparse
import getpass
import importlib.metadata
import json
import os
import sys
import urllib.request
import warnings
from time import perf_counter


BASE = "https://api.groq.com"
ENDPOINT = BASE + "/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-20b"


def check_request(request):
    if request.method != "POST" or str(request.url) != ENDPOINT:
        raise ValueError("SDK request destination mismatch")


def safe_error_fields(response):
    known = {"unknown_url", "model_not_found", "model_decommissioned", "invalid_api_key",
             "invalid_request_error", "authentication_error", "permission_error",
             "access_denied", "rate_limit_exceeded", "insufficient_quota", "not_found_error",
             "invalid_request", "model_permission_blocked_org", "model_permission_blocked_project"}
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError, RecursionError):
        error = {}
    fields = {}
    for field in ("code", "type"):
        value = error.get(field) if isinstance(error, dict) else None
        fields["provider_" + field] = (value if isinstance(value, str) and value in known
                                      else None if value is None else "unrecognized")
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send-one", action="store_true", help="Send one billable API request")
    args = parser.parse_args()
    try:
        version = importlib.metadata.version("groq")
    except importlib.metadata.PackageNotFoundError:
        version = None
    proxy = urllib.request.getproxies()
    print(json.dumps({
        "endpoint": ENDPOINT, "model": MODEL, "groq_sdk": version,
        "urllib_user_agent": urllib.request.URLopener.version,
        "https_proxy_configured": bool(proxy.get("https") or proxy.get("all")),
        "urllib_proxy_bypass_for_groq": urllib.request.proxy_bypass("api.groq.com"),
        "proxy_env_names": sorted(k for k in os.environ if k.lower() in
                                  {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}),
    }))
    if not args.send_one:
        return 0
    if version is None:
        sys.exit("Install the Groq SDK in a separate diagnostic environment first.")
    # Avoid opt-in SDK/debug logs. Never print exception text or provider content.
    import logging
    logging.disable(logging.CRITICAL)
    import groq
    import httpx

    key = os.getenv("PPAE_LLM_API_KEY")
    if not key:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass("Enter the same Groq API key (hidden): ")
    if not key or key != key.strip() or not key.isascii() or any(ord(c) < 33 or ord(c) == 127 for c in key):
        sys.exit("Key is empty or contains whitespace or nonprintable characters.")
    start = perf_counter()
    try:
        with groq.Groq(api_key=key, base_url=BASE, max_retries=0, timeout=30,
                       http_client=httpx.Client(follow_redirects=False, timeout=30,
                                                event_hooks={"request": [check_request]})) as client:
            reply = client.chat.completions.create(
                model=MODEL, response_format={"type": "json_object"}, max_completion_tokens=4096,
                messages=[{"role": "system", "content": "Respond only with JSON."},
                          {"role": "user", "content": "Return a JSON object with greeting set to Hello."}])
        valid = json.loads(reply.choices[0].message.content) == {"greeting": "Hello"}
        result = {"sdk_success": True, "expected_json": valid,
                  "total_tokens": reply.usage.total_tokens if reply.usage else None}
    except groq.APIStatusError as exc:
        response = exc.response
        result = {"sdk_success": False, "upstream_status": exc.status_code,
                  "html_error": "text/html" in response.headers.get("content-type", "").lower(),
                  "cloudflare_ray_header_present": "cf-ray" in response.headers,
                  **safe_error_fields(response)}
    except Exception as exc:
        result = {"sdk_success": False, "error_type": type(exc).__name__}
    result["elapsed_seconds"] = round(perf_counter() - start, 3)
    print(json.dumps(result))
    return 0 if result.get("expected_json") else 1


if __name__ == "__main__":
    sys.exit(main())
