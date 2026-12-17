"""Windows UI Automation for operator-configured executable and control scopes."""

import json
import os
from pathlib import Path
import re
import stat
import subprocess

from .operator_tools import recipe


def field_value(control):
    value = control.iface_value.CurrentValue
    # The observed Win32 RichEdit provider appends a structural paragraph mark.
    return value.removesuffix("\r") if control.class_name().upper() == "RICHEDIT50W" else value


class DesktopApps:
    def __init__(self, apps):
        if not isinstance(apps, dict) or not 1 <= len(apps) <= 6:
            raise ValueError("Configure one to six authorized applications")
        self.apps = {}
        self.sessions = {}
        for alias, item in apps.items():
            if not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", alias) or set(item) != {"exe", "class", "editable"}:
                raise ValueError("Invalid application grant")
            path = Path(item["exe"])
            editable = item["editable"]
            if (not path.is_absolute() or path.suffix.lower() != ".exe" or
                    path.name.lower() in {"cmd.exe", "powershell.exe", "pwsh.exe", "wscript.exe", "cscript.exe", "wt.exe"}
                    or not isinstance(item["class"], str) or not 1 <= len(item["class"]) <= 120
                    or not isinstance(editable, list) or len(editable) > 12
                    or any(not isinstance(key, str) or not 1 <= len(key) <= 100 for key in editable)):
                raise ValueError("Invalid application boundaries")
            self._check_executable(path)
            self.apps[alias] = (path, item["class"], frozenset(editable))

    @staticmethod
    def _check_executable(path):
        from .local_artifacts import checked

        checked(path.parent)
        info = path.lstat()
        # Windows servicing can hard-link trusted system binaries into System32.
        if (not stat.S_ISREG(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not 0 < info.st_size <= 200_000_000):
            raise ValueError("Expected a bounded executable without reparse points")
        return info

    def validate(self, value, tool=None):
        spec = recipe(value, ("app", "action"), ("control", "before", "value"))
        app, action = spec["app"], spec["action"]
        if app not in self.apps or action not in {"launch", "inspect", "set-value", "close"}:
            raise PermissionError("Application action is outside the configured scope")
        if action == "set-value":
            if (set(spec) != {"app", "action", "control", "before", "value"} or spec["control"] not in self.apps[app][2]
                    or any(not isinstance(spec[key], str) or len(spec[key]) > 500
                           or any(char in spec[key] for char in "\r\n") for key in ("before", "value"))):
                raise PermissionError("This field is not authorized for bounded editing")
        elif set(spec) != {"app", "action"}:
            raise ValueError("Unexpected arguments for application action")
        return spec

    def binding(self, app):
        from hashlib import file_digest, sha256

        path, window_class, editable = self.apps[app]
        self._check_executable(path)
        with path.open("rb") as stream:
            image = file_digest(stream, "sha256").hexdigest()
        return sha256(json.dumps([str(path), window_class, sorted(editable), image]).encode()).hexdigest()

    def run(self, tool, value, workspace_file):
        from pywinauto import Desktop
        from pywinauto.application import process_module
        from pywinauto.timings import wait_until, wait_until_passes
        from win32gui import IsWindow

        spec = self.validate(value)
        alias, action = spec["app"], spec["action"]
        path, window_class, editable = self.apps[alias]
        desktop = Desktop(backend="uia")
        if action == "launch":
            if alias in self.sessions:
                raise PermissionError("Application already has a workspace window")
            self._check_executable(path)
            child = subprocess.Popen([str(path)], cwd=str(path.parent), shell=False)
            self.sessions[alias] = (child.pid, None, False)
        if alias not in self.sessions:
            raise PermissionError("Launch the selected application first")
        pid, handle, edited = self.sessions[alias]

        def locate():
            matches = [win for win in desktop.windows(process=pid, class_name=window_class)
                       if win.is_visible() and (handle is None or win.handle == handle)]
            if len(matches) != 1 or os.path.normcase(process_module(pid)) != os.path.normcase(str(path)):
                raise ConnectionError("An isolated, trusted application window is unavailable")
            return matches[0]

        window = wait_until_passes(5, 0.2, locate, (ConnectionError,))
        self.sessions[alias] = (pid, window.handle, edited)
        if action == "close":
            if edited:
                raise PermissionError("Close an edited general application manually")
            window.close()
            wait_until(5, 0.2, lambda: not IsWindow(window.handle))
            del self.sessions[alias]
            return json.dumps({"app": alias, "closed": True})
        controls = window.descendants(depth=5)[:80]
        if action == "set-value":
            matches = [control for control in controls if control.element_info.automation_id == spec["control"]
                       and control.element_info.control_type == "Edit" and control.is_enabled() and control.is_visible()]
            if len(matches) != 1:
                raise ConnectionError("Expected one authorized field")
            control = matches[0]
            if control.element_info.element.CurrentIsPassword:
                raise PermissionError("Credential fields require manual operator input")
            editor = control.iface_value
            if editor.CurrentIsReadOnly or field_value(control) != spec["before"]:
                raise PermissionError("The authorized field changed after approval")
            self.sessions[alias] = (pid, window.handle, True)
            editor.SetValue(spec["value"])
            if field_value(control) != spec["value"]:
                raise ConnectionError("Field read-back did not match")
        observed = []
        for control in controls:
            if not control.is_visible():
                continue
            info = control.element_info
            key, role = info.automation_id[:100], info.control_type
            approved_field = (key in editable and role == "Edit" and control.is_enabled()
                              and not info.element.CurrentIsPassword and not control.iface_value.CurrentIsReadOnly)
            item = {"id": key, "role": role, "editable": bool(approved_field)}
            if role in {"Button", "MenuItem", "TabItem"}:
                item["label"] = control.window_text()[:120]
            if approved_field:
                current = field_value(control)
                if len(current) <= 500 and not any(char in current for char in "\r\n"):
                    item["value"] = current
            observed.append(item)
        return json.dumps({"app": alias, "title": window.window_text()[:200],
                           "value": spec.get("value") if action == "set-value" else None, "controls": observed})
