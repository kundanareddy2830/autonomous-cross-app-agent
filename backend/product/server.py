"""Single-user localhost application. Run with python -m backend.product.server."""

import argparse
import base64
from contextlib import closing, nullcontext
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.util import find_spec
import json
import os
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

from backend.llm.planning_model import PlannerModel, ProviderError

from .atomic_local import AtomicLocalWorkspace
from .assistant import Assistant
from .desktop_apps import DesktopApps
from .dynamic import DynamicRuntime, PlanValidationError
from .google_live import GoogleAccessDenied, GoogleProvider, GoogleTarget
from .google_runtime import GoogleRuntime
from .horizon_catalog import seed
from .horizon_runtime import HorizonRuntime
from .local_artifacts import LocalArtifacts, checked
from .plans import catalog_proposer
from .planner_config import RecordedPlanner, hosted_planner
from .runtime import Runtime
from .workspace_reads import attachments, discover, google_file, search_mail
from .operator_tools import BrowserTool, NotepadTool
from .research_web import WebResearch

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
STATIC = {"/": ("product.html", "text/html"), "/product.js": ("product.js", "text/javascript"),
          "/product.css": ("product.css", "text/css")}

TIMELINE = {
    "charged", "provider-acknowledgment", "verified", "needs-intervention", "simulated-interruption",
    "paused-after-dispatch", "provider-outcome-unknown", "advance-finished", "plan-preview", "write-preview",
    "exact-simulated-write-grant", "exact-google-write-grant",
    "connected-dependency-repaired",
    "hosted-content-consent", "workflow-paused", "workflow-resumed",
    "operator-action-consent", "workflow-replanned", "operator-followup-preview",
    "revalidation-started", "scope-revalidated", "stage-approval-invalidated", "model-plan-validated",
}
INTERVENTION = {
    "Target already has a durable intent", "Reserved target is occupied", "Independent evidence is insufficient",
}


def public_run(record: dict, dynamic: DynamicRuntime | None = None) -> dict:
    """Keep exact proposals for consent, and expose only task aliases in the timeline."""
    horizon = record["planner"] in {"horizon-catalog", "dynamic-local"}
    aliases = {step["target"]: step["id"] if horizon else step["app"] for step in record["steps"]}
    allowed_fields = {"period", "revenue", "summary", "start", "end", "source_outputs"}
    proposed = {} if dynamic else {key: value for key, value in record.get("proposed", {}).items() if key in aliases}
    horizon_fields = {s["target"]: {*s["fields"], "label"} for s in record["steps"]}
    if any(not isinstance(values, dict) or not values.keys() <= (horizon_fields[key] if horizon else allowed_fields)
           or any(type(value) not in (str, int) for value in values.values()) for key, values in proposed.items()):
        raise ValueError("Unexpected public approval payload")
    events = []
    for item in record["events"]:
        if item["event"] not in TIMELINE:
            continue
        entry = {"event": item["event"]}
        if item.get("role") in {"verification", "mutation"}:
            entry["role"] = item["role"]
        if item.get("target") in aliases:
            entry["task"] = aliases[item["target"]]
        elif str(item.get("target", "")).startswith("drive:"):
            entry["task"] = "Drive source"
        if item.get("reason") in INTERVENTION:
            entry["reason"] = item["reason"]
        events.append(entry)
    return {
        "id": record["id"], "mode": record["mode"], "remaining": record["remaining"],
        "planner": record["planner"], "approved": record["approved"] is not None,
        "paused": bool(record.get("paused")),
        "proposed": proposed,
        **(dynamic.public_details(record) if dynamic else {}),
        **({"family": record["family"], "graph": record["graph"]} if horizon else {}),
        "steps": [{"app": s["app"], "needs": s["needs"], "fields": s["fields"], "status": s["status"],
                   "dispatched": bool(s.get("dispatched")), "recovered": bool(s.get("recovered")),
                   **({"id": s["id"], "label": s["label"], "preserved": s.get("preserved", False)} if horizon else {})}
                  for s in record["steps"]],
        "events": events,
    }


def serve(directory: Path, port: int, *, model: PlannerModel | None = None,
          google: GoogleProvider | None = None, mock_demo: bool = False, long_horizon: bool = False,
          local_inputs: tuple[str, ...] = (), google_writes: bool = False,
          dynamic_workspace: bool = False, synthesis: PlannerModel | None = None,
          web=None, browser=None, desktop=None, managed=False, apps=None) -> None:
    dynamic_workspace = dynamic_workspace or bool(local_inputs)
    if google_writes and (not dynamic_workspace or google is None):
        raise ValueError("Connected writes require a dynamic workspace and Google profile")
    if long_horizon and (google is not None or model is not None or mock_demo):
        raise ValueError("Long-horizon mode uses the deterministic offline provider")
    if dynamic_workspace and (model is None or mock_demo or long_horizon):
        raise ValueError("Dynamic local mode requires a planning model and a separate workspace")
    if not dynamic_workspace:
        directory.mkdir(parents=True, exist_ok=True)
    propose = catalog_proposer(model) if model is not None else None
    ledger = "product-google-mock.sqlite" if mock_demo else "product-google.sqlite"
    dynamic = None
    if dynamic_workspace:
        assert model is not None
        if not local_inputs:
            directory.mkdir(parents=True, exist_ok=True)
            checked(directory.absolute())
            (directory / "inputs").mkdir(exist_ok=True)
        dynamic = DynamicRuntime(directory, LocalArtifacts(directory, local_inputs, google=google,
                                                          google_writes=google_writes, synthesis=synthesis,
                                                          web=web, browser=browser, desktop=desktop,
                                                          managed=managed, apps=apps), model)
        runtime = dynamic
    elif long_horizon:
        world = AtomicLocalWorkspace(directory / "horizon-provider.sqlite")
        seed(world.path)
        runtime = HorizonRuntime(directory / "horizon.sqlite", world)
    else:
        runtime = (GoogleRuntime(directory / ledger, google, propose=propose) if google else
                   Runtime(directory / "product.sqlite", AtomicLocalWorkspace(directory / "provider.sqlite"), propose=propose))
    origin = f"http://127.0.0.1:{port}"
    if mock_demo and (google is None or google.client_path is not None):
        raise ValueError("Mock demo requires an injected provider with no OAuth client")
    assistant = Assistant(dynamic) if dynamic else None

    def capabilities():
        return {"connected_sources": bool(dynamic and google), "execution": "dynamic-local" if dynamic else "horizon" if long_horizon else "google" if google else "simulated",
                "google_connected": bool(google and google.connected),
                "gmail_enabled": bool(dynamic and google and getattr(google, "enable_gmail", False)),
                "hosted_synthesis": bool(dynamic and synthesis),
                "operator_tools": sorted(dynamic.artifacts.operator_catalog()) if dynamic else [],
                "conversation": bool(assistant and not isinstance(model, RecordedPlanner)),
                "adaptive_planning": bool(assistant and not isinstance(model, RecordedPlanner)),
                "desktop_applications": sorted(apps.apps) if apps else [],
                "mock_demo": mock_demo,
                "planning": ("recorded-model" if isinstance(model, RecordedPlanner) else
                             "configured-model" if model is not None else "offline")}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args) -> None:
            # Request paths, OAuth material and provider exceptions are never console diagnostics.
            pass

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
            if self.headers.get("Host") != f"127.0.0.1:{port}":
                self.result({"error": "Open the app at its localhost address."}, 403)
                return
            path = urlsplit(self.path).path
            if path in STATIC:
                name, mime = STATIC[path]
                self.reply(200, mime, (FRONTEND / name).read_bytes())
            elif path == "/api/capabilities":
                self.result(capabilities())
            elif path == "/api/files" and dynamic:
                self.result({"files": [{"name": name} for name in sorted(dynamic.artifacts.allowed)]})
            elif path == "/api/runs" and dynamic:
                self.result({"runs": dynamic.history()})
            elif path == "/api/tools" and assistant:
                self.result({"tools": assistant.tools()})
            elif path == "/api/conversations" and assistant:
                self.result({"conversations": assistant.history()})
            elif path.startswith("/api/conversation/") and assistant:
                try:
                    identity = path.removeprefix("/api/conversation/")
                    self.result({"id": identity, "messages": assistant.messages(identity)})
                except ValueError:
                    self.result({"error": "Unknown conversation."}, 404)
            elif path == "/api/google/sources" and dynamic:
                self.result({"sources": [{"alias": alias, "kind": recipe["kind"]}
                                         for alias, recipe in dynamic.artifacts.connected_selections.items()]})
            elif path.startswith("/api/artifact/") and dynamic:
                try:
                    _, _, _, run_id, task = path.split("/")
                    download, content = dynamic.download(run_id, task)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", f'attachment; filename="{download}"')
                    self.send_header("Content-Length", str(len(content)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(content)
                except (KeyError, ValueError, OSError):
                    self.result({"error": "Verified deliverable unavailable."}, 404)
            elif path.startswith("/api/run/"):
                try:
                    self.result(public_run(runtime.get(path.removeprefix("/api/run/")), dynamic))
                except ValueError:
                    self.result({"error": "Unknown run."}, 404)
                except Exception:
                    self.result({"error": "Saved state unavailable."}, 500)
            else:
                self.result({"error": "Page not found."}, 404)

        def do_POST(self) -> None:
            if self.headers.get("Origin") != origin or self.headers.get("Host") != f"127.0.0.1:{port}":
                self.result({"error": "Open the app at its localhost address."}, 403)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                limit = 2_700_000 if dynamic and self.path == "/api/files" else 16_384
                if not 0 < size <= limit or self.headers.get_content_type() != "application/json":
                    raise ValueError("Expected a bounded JSON request.")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object.")
                match self.path:
                    case "/api/google/connect" if google is not None and not mock_demo:
                        google.connect()
                        result = capabilities()
                    case "/api/google/disconnect" if google is not None and not mock_demo:
                        google.disconnect()
                        result = capabilities()
                    case "/api/files" if dynamic:
                        if not isinstance(data.get("name"), str) or not isinstance(data.get("content_base64"), str):
                            raise ValueError("Expected a file name and base64 data")
                        result = dynamic.artifacts.upload(data["name"], base64.b64decode(data["content_base64"], validate=True))
                    case "/api/google/search" if dynamic and google:
                        if not google.connected:
                            raise PermissionError("Connect Google first")
                        result = discover(google, data["query"])
                    case "/api/gmail/search" if dynamic and google:
                        if not google.connected:
                            raise PermissionError("Connect Google first")
                        result = search_mail(google, data["query"])
                    case "/api/gmail/attachments" if dynamic and google:
                        result = {"attachments": attachments(google, data["message"])}
                    case "/api/google/import" if dynamic and google:
                        name = data["name"]
                        result = dynamic.artifacts.upload(name, google_file(google, data["selection"], name))
                    case "/api/google/sources" if dynamic and google:
                        result = dynamic.artifacts.attach(data["alias"], data["selection"])
                    case "/api/conversation" if assistant:
                        result = assistant.message(data["message"], data.get("id"), data.get("authorize_content"))
                    case "/api/replan" if assistant:
                        result = public_run(assistant.replan(data["id"], data["goal"], data.get("authorize_content")), dynamic)
                    case "/api/operator/preview" if assistant:
                        result = public_run(assistant.operator_preview(data["tool"], data["recipe"], data.get("goal", "")), dynamic)
                    case "/api/operator/context" if assistant:
                        result = assistant.operator_context(data["id"], data["task"], data["goal"])
                    case "/api/operator/plan" if assistant:
                        record = assistant.operator_plan(data["id"], data["task"], data["goal"], data["digest"],
                                                         data.get("authorize_content"))
                        result = public_run(record, dynamic)
                    case "/api/preview":
                        goal = data.get("goal")
                        if not isinstance(goal, str):
                            raise ValueError("Enter a workflow objective.")
                        record = dynamic.preview(goal, selected=data.get("files")) if dynamic else runtime.preview(goal)
                        result = public_run(record, dynamic)
                    case "/api/approve":
                        record = (dynamic.approve_digest(data["id"], data["digest"],
                                                         authorize_google=data.get("authorize_google") is True,
                                                         authorize_content=data.get("authorize_content") is True,
                                                         authorize_send=data.get("authorize_send") is True,
                                                         authorize_operator=data.get("authorize_operator") is True,
                                                         authorize_submission=data.get("authorize_submission") is True) if dynamic
                                  else runtime.approve(data["id"], data["writes"]))
                        result = public_run(record, dynamic)
                    case "/api/advance":
                        if data.get("interrupt") is True and google is not None and not mock_demo:
                            self.result({"error": "Interruption controls are available only in offline demonstrations."}, 400)
                            return
                        result = public_run(runtime.advance(data["id"], interrupt=data.get("interrupt") is True), dynamic)
                    case "/api/pause" | "/api/resume" if dynamic:
                        result = public_run(dynamic.set_paused(data["id"], self.path == "/api/pause"), dynamic)
                    case _:
                        self.result({"error": "Unknown action."}, 404)
                        return
                self.result(result)
            except PlanValidationError as error:
                self.result({"error": str(error), "category": "invalid_plan"}, 400)
            except ProviderError as error:
                status = getattr(error, "upstream_status", None)
                detail = f" (upstream HTTP {status})" if status is not None else ""
                self.result({"error": f"Planning failed: {error.code.value}{detail}",
                             "category": error.code.value, "upstream_status": status}, 502)
            except GoogleAccessDenied as error:
                self.result({"error": str(error), "category": "google_access_denied",
                             "upstream_status": error.status, "reasons": error.reasons}, 403)
            except PermissionError:
                self.result({"error": "Action blocked. Check the connection, approved targets and original recovery profile."}, 403)
            except (KeyError, ValueError, TypeError):
                self.result({"error": "Action rejected. Check the goal, exact write preview and connection settings."}, 400)
            except (ConnectionError, FileNotFoundError):
                self.result({"error": "Provider evidence unavailable. Resume to check the saved state."}, 503)
            except Exception:
                self.result({"error": "Execution interrupted. Inspect the saved run before resuming."}, 500)

    lock = directory.absolute() / "dynamic-session.sqlite"
    if dynamic and (lock.exists() or lock.is_symlink()):
        checked(lock, regular=True)
    with (closing(sqlite3.connect(lock, timeout=0)) if dynamic else nullcontext()) as session, \
            HTTPServer(("127.0.0.1", port), Handler) as server:
        if session is not None:
            try:
                session.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise
                raise SystemExit("Workspace already in use. Stop its running server before restarting.") from None
        print(f"Workspace Agent at {origin}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("results/product-local"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--allow-hosted-planner", action="store_true")
    parser.add_argument("--hosted-request-limit", type=int)
    parser.add_argument("--long-horizon", action="store_true")
    parser.add_argument("--local-input", action="append", default=[], metavar="FILENAME",
                        help="Allow one named file under --data/inputs in dynamic planning mode")
    parser.add_argument("--recorded-model-plans", type=Path,
                        help="Replay externally generated plans in the dynamic local workspace")
    parser.add_argument("--google-profile", type=Path)
    parser.add_argument("--enable-gmail", action="store_true")
    parser.add_argument("--enable-gmail-send", action="store_true")
    parser.add_argument("--enable-web", action="store_true")
    parser.add_argument("--browser-origin", action="append", default=[])
    parser.add_argument("--browser-state", type=Path)
    parser.add_argument("--enable-notepad", action="store_true")
    parser.add_argument("--enable-managed-files", action="store_true")
    parser.add_argument("--desktop-apps", type=Path, help="Private JSON allowlist of executable and control identities")
    parser.add_argument("--dynamic", action="store_true", help="Enable uploads in an initially empty hosted workspace")
    parser.add_argument("--synthesis-limit", type=int, help="Enable separately approved document synthesis calls")
    parser.add_argument("--enable-dynamic-google-writes", action="store_true")
    parser.add_argument("--google-client", type=Path)
    parser.add_argument("--google-witness-key", type=Path)
    options = parser.parse_args()
    try:
        if options.enable_gmail_send and not options.enable_gmail:
            raise ValueError("Gmail sending needs explicit Gmail configuration")
        if options.browser_origin and find_spec("playwright") is None:
            raise ValueError("Browser automation requires the optional Playwright dependency")
        if (options.enable_notepad or options.desktop_apps) and (os.name != "nt" or find_spec("pywinauto") is None):
            raise ValueError("Desktop automation requires Windows and the optional pywinauto dependency")
        if options.browser_state:
            if not options.browser_origin or options.browser_state.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
                raise ValueError("Browser state must be private and paired with authorized origins")
            checked(options.browser_state.absolute(), regular=True)
        browser = BrowserTool(options.browser_origin, storage_state=options.browser_state) if options.browser_origin else None
        desktop = NotepadTool() if options.enable_notepad else None
        apps = None
        if options.desktop_apps:
            checked(options.desktop_apps.absolute(), regular=True)
            with options.desktop_apps.open("rb") as stream:
                raw = stream.read(12001)
            if len(raw) > 12000:
                raise ValueError("Desktop configuration too large")
            apps = DesktopApps(json.loads(raw))
        web = WebResearch(os.getenv("PPAE_BRAVE_API_KEY")) if options.enable_web else None
        if any((browser, desktop, web, apps, options.enable_managed_files)) and not (options.dynamic or options.local_input):
            raise ValueError("Operator tools require a dynamic workspace")
        model = hosted_planner(options.allow_hosted_planner, options.hosted_request_limit)
        synthesis = hosted_planner(True, options.synthesis_limit) if options.synthesis_limit is not None else None
        if options.recorded_model_plans:
            if model is not None or not options.local_input:
                raise ValueError("Recorded plans require a separate dynamic workspace without hosted planning")
            model = RecordedPlanner(options.recorded_model_plans)
        paths = (options.google_profile, options.google_client, options.google_witness_key)
        if options.local_input and (model is None or options.long_horizon):
            raise ValueError("Use explicit model configuration and a separate dynamic workspace")
        if options.long_horizon and (model is not None or any(paths)):
            raise ValueError("Long-horizon mode cannot use Google or hosted planning")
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
            google = GoogleProvider(profile, key, client_path, enable_gmail=options.enable_gmail,
                                    enable_gmail_send=options.enable_gmail_send)
    except (ValueError, TypeError, OSError) as exc:
        parser.error(f"Invalid application configuration ({type(exc).__name__}); check required files and arguments")
    serve(options.data, options.port, model=model, google=google, long_horizon=options.long_horizon,
          local_inputs=tuple(options.local_input), google_writes=options.enable_dynamic_google_writes,
          dynamic_workspace=options.dynamic, synthesis=synthesis, web=web, browser=browser, desktop=desktop,
          managed=options.enable_managed_files, apps=apps)
