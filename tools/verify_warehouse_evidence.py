"""Read-only audit of the two archived Groq previews and completed warehouse run."""

from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from contextlib import closing


def verify(directory: Path) -> dict:
    previews = json.loads((directory / "live-audit.json").read_bytes())["results"]
    completed = json.loads((directory / "warehouse-final.json").read_bytes())
    record = completed["final"]
    if previews[0]["http_status"] != 400 or previews[1]["preview"]["id"] != record["id"]:
        raise ValueError("Archived preview identity or outcome mismatch")
    for write in previews[1]["preview"]["writes"]:
        for source, _ in write["input_references"].values():
            if source.startswith("drive:") and source.removeprefix("drive:") not in {"handoff.md", "warehouse.csv"}:
                raise ValueError("Unapproved warehouse input")
    expected_root = (directory / "outputs" / record["id"]).resolve()
    if expected_root.parent != (directory / "outputs").resolve():
        raise ValueError("Invalid run directory")
    verified = {}
    uri = (directory / "dynamic-artifacts.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for artifact in record["artifacts"]:
            path = (directory / artifact["path"]).resolve()
            if path.parent != expected_root:
                raise ValueError("Invalid artifact directory")
            digest = sha256(path.read_bytes()).hexdigest()
            receipt = db.execute("SELECT digest FROM receipts WHERE operation=?",
                                 (record["id"] + "/" + artifact["task"],)).fetchone()
            if receipt != (digest,) or completed["outputs"][artifact["path"]] != digest:
                raise ValueError("Warehouse artifact evidence mismatch")
            verified[artifact["task"]] = digest
    return verified


if __name__ == "__main__":
    print(json.dumps(verify(Path("results/live-planning-sdk-01")), indent=2))
