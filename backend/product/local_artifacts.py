"""Create-once filesystem deliverables with independent byte read-back."""

from contextlib import closing
import csv
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from .local_tools import FIELDS_LIMIT, TOOLS
from .provider import Fields, LOCAL_ACCOUNT, Observation

INPUT_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}\.(?:txt|md|csv|json)")
FIELD_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")
TARGET = re.compile(r"([a-z-]+):([a-f0-9]{32})/([a-z][a-z0-9-]{0,31})")
MAX_BYTES = FIELDS_LIMIT * 4
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
            *(f"lpt{i}" for i in range(1, 10))}


def checked(path: Path, *, regular: bool = False) -> None:
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Links and junctions are outside the workspace contract")
        if part == path and regular:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Expected a private regular workspace file")
        elif not stat.S_ISDIR(info.st_mode):
            raise ValueError("Expected a workspace directory")


def read_bytes(path: Path) -> bytes:
    checked(path, regular=True)
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Workspace file is too large")
    return data


@dataclass(frozen=True)
class ArtifactObservation(Observation):
    result: str = ""


class LocalArtifacts:
    # Horizon's safety gate accepts the local execution profile only. This provider
    # creates real local files and has no network or Google capability.
    mode = "simulated"
    account_id = LOCAL_ACCOUNT

    def __init__(self, directory: Path, allowed: tuple[str, ...]) -> None:
        if not 1 <= len(allowed) <= 12 or len(set(allowed)) != len(allowed):
            raise ValueError("Allowlist between one and twelve distinct input files")
        if any(not INPUT_NAME.fullmatch(name) or name.split(".", 1)[0] in RESERVED for name in allowed):
            raise ValueError("Use lower-case flat .txt, .md, .csv or .json input filenames")
        self.root = directory.absolute()
        self.inputs = self.root / "inputs"
        self.outputs = self.root / "outputs"
        checked(self.root)
        checked(self.inputs)
        self.outputs.mkdir(exist_ok=True)
        checked(self.outputs)
        self.allowed = frozenset(allowed)
        self.database = self.root / "dynamic-artifacts.sqlite"
        if self.database.exists() or self.database.is_symlink():
            checked(self.database, regular=True)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS receipts "
                       "(target TEXT PRIMARY KEY, operation TEXT UNIQUE, payload TEXT, digest TEXT)")

    def source(self, name: str) -> Observation | None:
        if name not in self.allowed:
            return None
        try:
            raw = read_bytes(self.inputs / name)
            content = raw.decode("utf-8-sig")
            if len(content) > FIELDS_LIMIT:
                return None
            fields: Fields = {"text": content}
            if name.endswith(".json"):
                document = json.loads(content)
                if isinstance(document, dict):
                    fields.update({key: value for key, value in document.items() if key != "text"
                                   and FIELD_NAME.fullmatch(key) and type(value) in (int, str)
                                   and len(str(value)) <= FIELDS_LIMIT})
            return Observation("drive:" + name, int.from_bytes(sha256(raw).digest()[:8], "big"), fields)
        except (OSError, ValueError, RecursionError):
            return None

    def artifact_path(self, target: str) -> Path:
        match = TARGET.fullmatch(target)
        if match is None or match[1] not in TOOLS:
            raise ValueError("Unsupported local destination")
        tool, run, task = match.groups()
        if task in RESERVED:
            raise ValueError("Reserved artifact name")
        return self.outputs / run / (task + TOOLS[tool].suffix)

    def read(self, target: str) -> Observation | None:
        if target.startswith("drive:"):
            return self.source(target.removeprefix("drive:"))
        path = self.artifact_path(target)
        with closing(sqlite3.connect(self.database)) as db:
            receipt = db.execute("SELECT operation, payload, digest FROM receipts WHERE target=?", (target,)).fetchone()
        if receipt is None:
            return None
        operation, payload, digest = receipt
        try:
            raw = read_bytes(path)
            if sha256(raw).hexdigest() != digest:
                return None
            return ArtifactObservation(target, 1, json.loads(payload), operation, result=raw.decode("utf-8"))
        except (OSError, ValueError):
            return None

    def create(self, target: str, operation: str, fields: Fields) -> None:
        path = self.artifact_path(target)
        tool = TOOLS[target.split(":", 1)[0]]
        try:
            values = [str(fields[key]) for key in sorted(fields) if key != "label"]
            result = tool.render(str(fields["label"]), values).encode("utf-8")
            checked(self.outputs)
            path.parent.mkdir(exist_ok=True)
            checked(path.parent)
            with path.open("xb") as stream:
                stream.write(result)
                stream.flush()
                os.fsync(stream.fileno())
            with closing(sqlite3.connect(self.database)) as db, db:
                db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)",
                           (target, operation, json.dumps(fields, sort_keys=True), sha256(result).hexdigest()))
        except (ValueError, csv.Error, OSError, sqlite3.Error) as error:
            # The durable executor already claimed this operation. Even a failed
            # local write cannot be automatically replayed after an ambiguous result.
            raise ConnectionError("Local deliverable could not be certified") from error
