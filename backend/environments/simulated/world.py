"""Private in-memory application state and isolated file fixtures."""

import hashlib
import json
import os
import random
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile

from pydantic import JsonValue

from .catalog import AdapterSpec


class SimulatedRejection(ValueError):
    """An adapter rejection known to occur before an effect."""


def fingerprint(value: JsonValue) -> str:
    data = json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def provider_id(app: str, creation_key: str) -> str:
    return f"{app}-{fingerprint(creation_key)[:24]}"


def summarize_report(text: str) -> tuple[list[dict[str, str | int]], int]:
    lines = text.splitlines()
    if len(lines) < 2 or lines[0] != "category,revenue":
        raise SimulatedRejection("expected a nonempty category,revenue report")
    rows = []
    total = 0
    for line in lines[1:]:
        category, separator, amount = line.partition(",")
        if not separator or not category.strip() or not re.fullmatch(r"[0-9]{1,12}", amount):
            raise SimulatedRejection("invalid report row")
        revenue = int(amount)
        rows.append({"category": category, "revenue": revenue})
        total += revenue
    return rows, total


@dataclass(frozen=True, slots=True)
class _Object:
    id: str
    app: str
    kind: str
    version: int
    fields: dict[str, JsonValue]


@dataclass(frozen=True, slots=True)
class _Observation:
    object: _Object | None
    artifact_id: str
    committed: bool = False


_RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|$)", re.IGNORECASE)


class _World:
    def __init__(self, root: Path, seed: int) -> None:
        self.root = root.resolve(strict=True)
        self.seed = seed
        self.objects: dict[str, _Object] = {}
        self.file_versions: dict[str, int] = {}
        self.file_directories: set[Path] = set()
        self.reset()

    def reset(self) -> None:
        # Files created by this world are the only files it removes.
        for path in self.file_versions:
            file = self.path(path)
            if file.is_file():
                file.unlink()
        self.file_versions.clear()
        for directory in sorted(self.file_directories, key=lambda item: -len(item.parts)):
            if directory.is_dir():
                directory.rmdir()
        self.file_directories.clear()
        randomizer = random.Random(self.seed)
        lines = [f"{category},{randomizer.randrange(100, 999)}" for category in ("Hardware", "Software", "Services")]
        report = _Object("drive-report", "drive", "document", 1, {
            "title": "Quarterly sales", "text": "category,revenue\n" + "\n".join(lines), "source_ids": [],
        })
        self.objects = {report.id: report}
        self.used_ids = {report.id}
        self.write_file("welcome.txt", "Simulator fixture\n")

    def path(self, raw: str) -> Path:
        if raw == ".":
            return self.root
        parts = raw.split("/")
        if any(
            not re.fullmatch(r"[a-z0-9_-][a-z0-9_.-]{0,63}", part)
            or part.endswith(".") or _RESERVED.match(part)
            for part in parts
        ):
            raise SimulatedRejection("use a sandbox-relative file path")
        candidate = self.root
        for part in parts:
            candidate = candidate / part
            if candidate.is_symlink() or candidate.is_junction():
                raise SimulatedRejection("linked paths are outside the file capability")
        if not candidate.resolve().is_relative_to(self.root):
            raise SimulatedRejection("path escapes the file sandbox")
        if candidate.is_file() and candidate.stat().st_nlink != 1:
            raise SimulatedRejection("linked files are outside the file capability")
        return candidate

    def file_object(self, path: str, text: str) -> _Object:
        return _Object(provider_id("files", path), "files", "file", self.file_versions.get(path, 1), {
            "path": path, "text": text,
        })

    def write_file(self, path: str, text: str) -> _Object:
        destination = self.path(path)
        if destination == self.root or destination.is_dir():
            raise SimulatedRejection("expected a file path")
        if any(parent.is_file() for parent in destination.parents if parent.is_relative_to(self.root)):
            raise SimulatedRejection("a parent path is a file")
        self.file_directories.update(
            parent for parent in destination.parents
            if parent.is_relative_to(self.root) and not parent.exists()
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=destination.parent,
                                    delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(text)
            os.replace(temporary, destination)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
        self.file_versions[path] = self.file_versions.get(path, 0) + 1
        return self.file_object(path, text)

    def collection(self, app: str, key: str, fields: dict[str, JsonValue]) -> _Observation:
        object_id = provider_id(app, key)
        return _Observation(_Object(object_id, app, "collection", 1, fields), object_id)

    def apply(self, spec: AdapterSpec, args: dict[str, JsonValue]) -> _Observation:
        if spec.app == "files":
            return self._files(spec.action, args)
        if spec.app == "python" and spec.action == "summarize":
            return self._summarize(args["report_id"])
        if spec.action == "search":
            return self._search(spec.app, args["query"])
        if spec.action in {"create", "draft"}:
            return self._create(spec, args)

        object_id = args["object_id"]
        current = self.objects.get(object_id)
        if current is None or current.app != spec.app:
            if spec.action == "read":
                return _Observation(None, object_id)
            raise SimulatedRejection("object is missing from this application")
        if spec.action == "read":
            return _Observation(current, object_id)
        if args.get("expected_version", current.version) != current.version:
            raise SimulatedRejection("object revision does not match")
        if spec.action == "delete":
            del self.objects[object_id]
            return _Observation(None, object_id, committed=True)

        changes = {name: value for name, value in args.items()
                   if name not in {"object_id", "expected_version"} and value is not None}
        if spec.action == "cancel":
            if current.fields["status"] == "canceled":
                raise SimulatedRejection("event is already canceled")
            changes = {"status": "canceled"}
        elif spec.action == "send":
            if current.fields["status"] != "draft":
                raise SimulatedRejection("only a draft can be sent")
            changes = {"status": "sent"}
        elif spec.app == "calendar" and current.fields["status"] == "canceled":
            raise SimulatedRejection("canceled events cannot be updated")
        updated = _Object(object_id, current.app, current.kind, current.version + 1, current.fields | changes)
        self.objects[object_id] = updated
        return _Observation(updated, object_id, committed=True)

    def _create(self, spec: AdapterSpec, args: dict[str, JsonValue]) -> _Observation:
        object_id = provider_id(spec.app, args["creation_key"])
        if object_id in self.used_ids:
            raise SimulatedRejection("creation key already belongs to an object")
        if any(source not in self.objects for source in args["source_ids"]):
            raise SimulatedRejection("source reference is missing")
        fields = {name: value for name, value in args.items() if name != "creation_key"}
        if spec.app == "gmail":
            fields["status"] = "draft"
        elif spec.app == "calendar":
            fields["status"] = "scheduled"
        created = _Object(object_id, spec.app, spec.kind, 1, fields)
        self.objects[object_id] = created
        self.used_ids.add(object_id)
        return _Observation(created, object_id, committed=True)

    def _search(self, app: str, query: str) -> _Observation:
        matches = [
            {"id": item.id, "title": item.fields["title"]}
            for item in sorted(self.objects.values(), key=lambda obj: obj.id)
            if item.app == app and query.casefold() in " ".join(
                str(item.fields.get(field, "")) for field in ("title", "text", "body")
            ).casefold()
        ]
        return self.collection(app, f"search:{query}", {"matches": matches})

    def _files(self, action: str, args: dict[str, JsonValue]) -> _Observation:
        if action == "list":
            directory = args["directory"]
            if not self.path(directory).is_dir():
                raise SimulatedRejection("sandbox directory is missing")
            prefix = PurePosixPath(directory)
            entries = sorted(path for path in self.file_versions if PurePosixPath(path).is_relative_to(prefix))
            return self.collection("files", f"list:{directory}", {"paths": entries})
        path = args["path"]
        file = self.path(path)
        if action == "write":
            return _Observation(self.write_file(path, args["text"]), provider_id("files", path), committed=True)
        if path not in self.file_versions or not file.is_file():
            return _Observation(None, provider_id("files", path))
        return _Observation(self.file_object(path, file.read_bytes().decode("utf-8")), provider_id("files", path))

    def _summarize(self, report_id: str) -> _Observation:
        report = self.objects.get(report_id)
        if report is None or report.app != "drive":
            raise SimulatedRejection("report is missing from Drive")
        rows, total = summarize_report(report.fields["text"])
        object_id = provider_id("python", f"summary:{report_id}")
        summary = _Object(object_id, "python", "report_summary", report.version, {
            "title": f"Summary of {report.fields['title']}", "rows": rows, "total": total, "source_ids": [report_id],
        })
        # Summary is a deterministic projection. Keep it available as a cross-app reference.
        self.objects[object_id] = summary
        return _Observation(summary, object_id, committed=True)
