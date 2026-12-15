"""File operations within a dedicated, exclusively controlled workspace directory."""

from hashlib import sha256
from itertools import islice
import os
from pathlib import Path
import re

from .office import FORMATS, extract_document, write_document
from .operator_tools import recipe

MAX_FILE = 2_000_000
EXTENSIONS = FORMATS | {".txt", ".csv", ".json", ".md"}
ACTION_FIELDS = {"list": (), "search": ("query",), "read": (), "mkdir": (),
                 "write-document": ("title", "text"), "copy": ("destination", "sha256"),
                 "move": ("destination", "sha256"), "rename": ("destination", "sha256")}


class ManagedFiles:
    def __init__(self, root: Path):
        from .local_artifacts import checked

        self.root = root
        root.mkdir(exist_ok=True)
        checked(root)

    def validate(self, value, tool=None):
        spec = recipe(value, ("action", "path"), ("destination", "sha256", "query", "title", "text"))
        action = spec["action"]
        if not isinstance(action, str) or action not in ACTION_FIELDS:
            raise ValueError("Unknown managed-file action")
        if set(spec) != {"action", "path", *ACTION_FIELDS[action]}:
            raise ValueError(f"Wrong fields for managed-file {action}")
        source = self._path(spec["path"], allow_root=action in {"list", "search"})
        if action == "write-document" and (source.suffix.lower() != ".docx" or
                any(not isinstance(spec[key], str) or not 1 <= len(spec[key].strip()) <= limit
                    for key, limit in (("title", 100), ("text", 2400))) or not spec["title"].isprintable()
                or any(not (char.isprintable() or char in "\t\r\n") for char in spec["text"])):
            raise ValueError("Use a .docx destination and provide a title and bounded document text")
        if "destination" in spec:
            destination = self._path(spec["destination"])
            if source == destination or source.suffix.lower() != destination.suffix.lower():
                raise ValueError("Choose a distinct destination of the same file type")
            if not isinstance(spec["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", spec["sha256"]):
                raise ValueError("Provide the exact source SHA-256")
            if action == "rename" and source.parent != destination.parent:
                raise ValueError("Renaming stays in the same directory")
        if "query" in spec and (not isinstance(spec["query"], str) or not 1 <= len(spec["query"]) <= 80):
            raise ValueError("Enter a short filename fragment")
        return spec

    def document_bytes(self, value):
        spec = self.validate(value)
        if spec["action"] != "write-document":
            raise ValueError("Expected a managed Word document")
        return self._read(self._path(spec["path"]))

    def _path(self, name, *, allow_root=False):
        from .local_artifacts import RESERVED

        if name == "." and allow_root:
            return self.root
        if not isinstance(name, str) or not 1 <= len(name) <= 180:
            raise ValueError("Expected a workspace-relative path")
        parts = name.split("/")
        if len(parts) > 8 or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,63}", part)
                                or part.endswith((".", " ")) or part.split(".")[0].lower() in RESERVED
                                for part in parts):
            raise ValueError("Unsupported workspace path")
        return self.root.joinpath(*parts)

    def _read(self, path):
        from .local_artifacts import checked

        if path.suffix.lower() not in EXTENSIONS:
            raise ValueError("Unsupported workspace file format")
        checked(path, regular=True)
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise ValueError("Managed file exceeds the size limit")
        return raw

    def confirms(self, value, result):
        from .local_artifacts import checked
        import json

        spec = self.validate(value)
        action = spec["action"]
        if action in {"list", "search"}:
            return json.loads(self.run("managed-file", value, None)) == result
        if action == "mkdir":
            checked(self._path(spec["path"]))
            return True
        if action in {"move", "rename"} and self._path(spec["path"]).exists():
            return False
        path = self._path(spec.get("destination", spec["path"]))
        return sha256(self._read(path)).hexdigest() == result["sha256"]

    def run(self, tool, value, workspace_file):
        from .local_artifacts import checked
        import json

        spec = self.validate(value)
        action = spec["action"]
        source = self._path(spec["path"], allow_root=action in {"list", "search"})
        if action in {"list", "search"}:
            checked(source)
            query = spec.get("query", "").casefold()
            entries = []
            for child in sorted(islice(source.iterdir(), 201)):
                if len(entries) == 100:
                    break
                if query not in child.name.casefold():
                    continue
                directory = child.is_dir()
                try:
                    self._path(child.relative_to(self.root).as_posix())
                    checked(child, regular=not directory)
                except (ValueError, OSError):
                    continue
                if directory or child.suffix.lower() in EXTENSIONS:
                    entries.append({"name": child.name, "directory": directory})
            return json.dumps({"path": spec["path"], "entries": entries, "limit": 100, "scope": "one directory"})
        if action == "mkdir":
            checked(source.parent)
            source.mkdir()
            checked(source)
            return json.dumps({"directory": spec["path"]})
        if action == "write-document":
            checked(source.parent)
            raw = write_document(".docx", spec["title"], spec["text"])
            extract_document(raw, ".docx")
            with source.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            actual = self.document_bytes(value)
            if actual != raw:
                raise ConnectionError("The managed Word document differs from the generated bytes")
            return json.dumps({"path": spec["path"], "sha256": sha256(actual).hexdigest(),
                               "bytes": len(actual), "action": action})
        raw = self._read(source)
        digest = sha256(raw).hexdigest()
        if action == "read":
            suffix = source.suffix.lower()
            text = extract_document(raw, suffix) if suffix in FORMATS else raw.decode("utf-8-sig")
            return json.dumps({"path": spec["path"], "sha256": digest, "text": text[:8000]})
        if digest != spec["sha256"]:
            raise PermissionError("Source bytes changed since approval")
        dest = self._path(spec["destination"])
        checked(dest.parent)
        if action in {"move", "rename"}:
            # Windows rename refuses an existing target. POSIX rename can overwrite.
            if os.name != "nt":
                raise PermissionError("No-overwrite moves require Windows")
            source.rename(dest)
            if source.exists():
                raise ConnectionError("Move did not remove the original path")
        else:
            with dest.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        if sha256(self._read(dest)).hexdigest() != digest:
            raise ConnectionError("Destination contents could not be verified")
        return json.dumps({"path": spec["destination"], "sha256": digest, "bytes": len(raw), "action": action})
