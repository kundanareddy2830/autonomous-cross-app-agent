"""Opt-in per-account integrations provisioned by a trusted local operator."""
import json
from hashlib import sha256
from pathlib import Path
import re

from .google_live import GoogleProvider, GoogleTarget
from .local_artifacts import checked, read_bytes
from .operator_tools import BrowserTool


def account_integrations(manifest: Path):
    checkout = Path(__file__).resolve().parents[2]

    def private(path):
        path = Path(path)
        if not path.is_absolute() or path.resolve().is_relative_to(checkout):
            raise ValueError("Keep account integration configuration outside the checkout")
        checked(path, regular=True)
        return path

    entries = json.loads(read_bytes(private(manifest)))
    if not isinstance(entries, dict) or len(entries) > 20:
        raise ValueError("Invalid account integration manifest")
    configured, resources, browser_states = {}, set(), set()
    for identity, spec in entries.items():
        if not re.fullmatch(r"[a-f0-9]{32}", identity) or not isinstance(spec, dict) or not spec.keys() <= {
            "google_directory", "google_writes", "gmail", "gmail_send", "browser_origins", "browser_state"
        }:
            raise ValueError("Invalid account integration grant")
        google = browser = None
        for key in ("google_writes", "gmail", "gmail_send"):
            if key in spec and type(spec[key]) is not bool:
                raise ValueError("Provider flags must be boolean")
        if spec.get("gmail_send") and not spec.get("gmail"):
            raise ValueError("Gmail sending requires the account-specific Gmail grant")
        if spec.get("google_directory"):
            directory = Path(spec["google_directory"])
            profile = GoogleTarget(**json.loads(read_bytes(private(directory / "profile.json"))))
            if spec.get("google_writes") and not profile.exclusive_writer:
                raise ValueError("Google writes require an exclusive-writer profile")
            identifiers = {("google", profile.subject), ("sheet", profile.spreadsheet_id), ("calendar", profile.calendar_id)}
            if identifiers & resources:
                raise ValueError("A Google account, Sheet or Calendar cannot be shared across product users")
            resources.update(identifiers)
            key = bytes.fromhex(read_bytes(private(directory / "witness.key")).decode("utf-8-sig").strip())
            google = GoogleProvider(profile, key, private(directory / "client.json"),
                                    enable_gmail=spec.get("gmail", False), enable_gmail_send=spec.get("gmail_send", False))
        elif any(spec.get(key) for key in ("google_writes", "gmail", "gmail_send")):
            raise ValueError("Google capabilities require a per-user profile")
        origins = spec.get("browser_origins", [])
        if not isinstance(origins, list) or len(origins) > 6 or any(not isinstance(origin, str) for origin in origins):
            raise ValueError("Invalid browser origins")
        state = private(spec["browser_state"]) if spec.get("browser_state") else None
        if state:
            resolved = state.resolve()
            fingerprint = sha256(read_bytes(state)).hexdigest()
            if not origins or resolved in browser_states or fingerprint in browser_states:
                raise ValueError("Use independent browser session files for independent operators")
            browser_states.update((resolved, fingerprint))
        if origins:
            browser = BrowserTool(origins, storage_state=state)
        configured[identity] = (google, browser, spec.get("google_writes", False))
    return configured
