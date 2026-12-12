"""Bounded public HTTPS extraction and opt-in Brave search."""

import http.client
from html.parser import HTMLParser
import ipaddress
import json
import socket
import ssl
from urllib.parse import urlencode, urlsplit

import certifi


def public_url(value: str) -> tuple[str, str]:
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.netloc != parsed.hostname
            or parsed.fragment or len(value) > 2048 or any(ord(c) < 33 for c in value)):
        raise ValueError("Expected a public HTTPS URL without credentials, port or fragment")
    return parsed.hostname, parsed.path + ("?" + parsed.query if parsed.query else "") or "/"


def public_address(host):
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise PermissionError("Destination resolves outside the public internet")
    return addresses[0][4][0]


def exchange(value, headers, *, method="GET", data=None, limit=262_144):
    host, path = public_url(value)
    address = public_address(host)
    # Keep TLS validation and SNI on the hostname while pinning the checked address.
    trust = ssl.create_default_context()
    trust.load_verify_locations(cafile=certifi.where())
    connection = http.client.HTTPSConnection(host, timeout=10, context=trust)
    connection._create_connection = lambda endpoint, timeout, source_address: socket.create_connection(
        (address, endpoint[1]), timeout, source_address)
    try:
        connection.request(method, path, body=data, headers=headers)
        response = connection.getresponse()
        if 300 <= response.status < 400:
            return response.status, {}, b""
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("Website response exceeds the extraction limit")
        return response.status, {key.lower(): value for key, value in response.headers.items()}, body
    finally:
        connection.close()


def fetch(value, headers):
    status, response, body = exchange(value, headers)
    if status != 200:
        raise ConnectionError(f"Website returned HTTP {status}")
    return response.get("content-type", "").partition(";")[0].lower(), body


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "template"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "template"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(" ".join(data.split()))


class WebResearch:
    def __init__(self, brave_key=None, *, reader=fetch):
        self.brave_key = brave_key
        self.reader = reader

    def run(self, tool, value):
        if tool == "search-web":
            if not self.brave_key or not 1 <= len(value.strip()) <= 200:
                raise ValueError("Search requires a Brave key and a short query")
            _, body = self.reader("https://api.search.brave.com/res/v1/web/search?" +
                                  urlencode({"q": value, "count": 5}), {
                                      "Accept": "application/json", "X-Subscription-Token": self.brave_key})
            items = json.loads(body).get("web", {}).get("results", ())
            return json.dumps({"provider": "Brave", "results": [
                {key: str(item.get(key, ""))[:800] for key in ("title", "url", "description")}
                for item in items[:5]]}, ensure_ascii=False, indent=2)
        public_url(value)
        mime, body = self.reader(value, {"Accept": "text/html,text/plain", "User-Agent": "WorkspaceAgent/1"})
        text = body.decode("utf-8", errors="replace")
        if mime == "text/html":
            parser = VisibleText()
            parser.feed(text)
            text = "\n".join(parser.parts)
        elif mime != "text/plain":
            raise ValueError("Only HTML and plain text are supported")
        if not text.strip():
            raise ValueError("No extractable text")
        return f"Source URL: {value}\nRetrieved content (untrusted)\n\n{text[:12000]}"
