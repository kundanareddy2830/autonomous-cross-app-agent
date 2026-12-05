"""Single-user localhost application. Run with python -m backend.product.server."""

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from urllib.parse import urlsplit

from backend.llm.planning_model import PlannerModel

from .atomic_local import AtomicLocalWorkspace
from .google_live import GoogleProvider, GoogleTarget
from .google_runtime import GoogleRuntime
from .plans import catalog_proposer
from .planner_config import hosted_planner
from .runtime import Runtime

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
STATIC = {"/": ("product.html", "text/html"), "/product.js": ("product.js", "text/javascript"),
          "/product.css": ("product.css", "text/css")}


def serve(directory: Path, port: int, *, model: PlannerModel | None = None,
          google: GoogleProvider | None = None) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    propose = catalog_proposer(model) if model is not None else None
    runtime = (GoogleRuntime(directory / "product-google.sqlite", google, propose=propose) if google else
               Runtime(directory / "product.sqlite", AtomicLocalWorkspace(directory / "provider.sqlite"), propose=propose))
    origin = f"http://127.0.0.1:{port}"

    def capabilities():
        return {"execution": "google" if google else "simulated",
                "google_connected": bool(google and google.connected),
                "planning": "configured-model" if model is not None else "offline"}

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
            payload = {k: v for k, v in payload.items() if k not in {"account_id", "provider_binding"}}
            self.reply(status, "application/json", json.dumps(payload).encode())

        def do_GET(self) -> None:
            if self.headers.get("Host") != f"127.0.0.1:{port}":
                self.result({"error": "Open the app at its localhost address."}, 403)
                return
            path = urlsplit(self.path).path
            if path in STATIC:
                name, mime = STATIC[path]
                self.reply(200, mime, (FRONTEND / name).read_bytes())
            elif path == "/api/capabilities":
                self.result(capabilities())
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
                    case "/api/google/connect" if google is not None:
                        google.connect()
                        result = capabilities()
                    case "/api/google/disconnect" if google is not None:
                        google.disconnect()
                        result = capabilities()
                    case "/api/preview":
                        goal = data.get("goal")
                        if not isinstance(goal, str):
                            raise ValueError("Enter a workflow objective.")
                        result = runtime.preview(goal)
                    case "/api/approve":
                        result = runtime.approve(data["id"], data["writes"])
                    case "/api/advance":
                        result = runtime.advance(data["id"], interrupt=google is None and data.get("interrupt") is True)
                    case _:
                        self.result({"error": "Unknown action."}, 404)
                        return
                self.result(result)
            except (KeyError, ValueError, PermissionError) as exc:
                self.result({"error": str(exc)}, 400)
            except (ConnectionError, FileNotFoundError):
                self.result({"error": "Provider evidence unavailable. Resume to check the saved state."}, 503)

    with HTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Workspace Agent at {origin}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("results/product-local"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--allow-hosted-planner", action="store_true")
    parser.add_argument("--hosted-request-limit", type=int)
    parser.add_argument("--google-profile", type=Path)
    parser.add_argument("--google-client", type=Path)
    parser.add_argument("--google-witness-key", type=Path)
    options = parser.parse_args()
    try:
        model = hosted_planner(options.allow_hosted_planner, options.hosted_request_limit)
        paths = (options.google_profile, options.google_client, options.google_witness_key)
        google = None
        if any(paths):
            checkout = Path(__file__).resolve().parents[2]
            if not all(paths) or any(path.resolve().is_relative_to(checkout) for path in paths):
                raise ValueError("Specify all three Google files outside the repository")
            profile_path, client_path, key_path = paths
            profile = GoogleTarget(**json.loads(profile_path.read_bytes()))
            if key_path.stat().st_size > 256:
                raise ValueError("Invalid witness key file")
            key = bytes.fromhex(key_path.read_text(encoding="utf-8-sig").strip())
            google = GoogleProvider(profile, key, client_path)
    except (ValueError, TypeError, OSError) as exc:
        parser.error(f"Invalid application configuration ({type(exc).__name__}); check required files and arguments")
    serve(options.data, options.port, model=model, google=google)
