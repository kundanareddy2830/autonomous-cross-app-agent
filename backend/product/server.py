"""Single-user localhost application. Run with python -m backend.product.server."""

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from urllib.parse import urlsplit

from backend.llm.planning_model import PlannerModel

from .atomic_local import AtomicLocalWorkspace
from .plans import catalog_proposer
from .planner_config import hosted_planner
from .runtime import Runtime

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
STATIC = {"/": ("product.html", "text/html"), "/product.js": ("product.js", "text/javascript"),
          "/product.css": ("product.css", "text/css")}


def serve(directory: Path, port: int, *, model: PlannerModel | None = None) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    runtime = Runtime(directory / "product.sqlite", AtomicLocalWorkspace(directory / "provider.sqlite"),
                      propose=catalog_proposer(model) if model is not None else None)
    origin = f"http://127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, mime: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{mime}; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def result(self, payload: dict, status: int = 200) -> None:
            self.reply(status, "application/json", json.dumps(payload).encode())

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path in STATIC:
                name, mime = STATIC[path]
                self.reply(200, mime, (FRONTEND / name).read_bytes())
            elif path == "/api/capabilities":
                self.result({"execution": "simulated", "google_connected": False,
                             "planning": "configured-model" if model is not None else "offline"})
            elif path.startswith("/api/run/"):
                try:
                    self.result(runtime.get(path.removeprefix("/api/run/")))
                except ValueError as exc:
                    self.result({"error": str(exc)}, 404)
            else:
                self.result({"error": "Page not found."}, 404)

        def do_POST(self) -> None:
            if self.headers.get("Origin") != origin or self.headers.get("Host") != f"127.0.0.1:{port}":
                self.result({"error": "Open the app at its localhost address."}, 403)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16384 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Expected a bounded JSON request.")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object.")
                match self.path:
                    case "/api/preview":
                        goal = data.get("goal")
                        if not isinstance(goal, str):
                            raise ValueError("Enter a workflow objective.")
                        result = runtime.preview(goal)
                    case "/api/approve":
                        result = runtime.approve(data["id"], data["writes"])
                    case "/api/advance":
                        result = runtime.advance(data["id"], interrupt=data.get("interrupt") is True)
                    case _:
                        self.result({"error": "Unknown action."}, 404)
                        return
                self.result(result)
            except (KeyError, ValueError, PermissionError) as exc:
                self.result({"error": str(exc)}, 400)

    with HTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Workspace Agent at {origin}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("results/product-local"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--allow-hosted-planner", action="store_true")
    parser.add_argument("--hosted-request-limit", type=int)
    options = parser.parse_args()
    try:
        model = hosted_planner(options.allow_hosted_planner, options.hosted_request_limit)
    except ValueError as exc:
        parser.error(str(exc))
    serve(options.data, options.port, model=model)
