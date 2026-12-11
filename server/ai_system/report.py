"""ChangeReport: exactly what changed and where the output was saved —
the "kaha save hua + kya kya changes hue" delivery report."""
import datetime
import os

from .. import util


class ChangeReport:
    def __init__(self, project):
        self.project = project
        self.changes = []      # {"file", "action", "detail"}
        self.apk = None
        self.signed = None
        self._seen = set()

    def note_tool(self, name, args, result, ok=True):
        if not ok:
            return
        try:
            if name == "write_file":
                path = (args or {}).get("path") or (
                    result or {}).get("saved") or ""
                self._add(path, "modified", "")
            elif name == "edit_app_info":
                field = (args or {}).get("field", "")
                value = (args or {}).get("value", "")
                old = ""
                if isinstance(result, dict):
                    old = result.get("old") or (
                        (result.get("now") or {}) and "") or ""
                detail = f"{old} → {value}" if old else f"= {value}"
                self._add(f"manifest + all locales ({field})", "edited",
                          detail)
            elif name == "build_apk" and isinstance(result, dict):
                if result.get("apk"):
                    self.apk = result["apk"]
                    self.signed = bool(result.get("signed"))
                for rf in (result.get("repaired") or []):
                    self._add(rf, "auto-repaired",
                              "resource errors fixed during build")
        except Exception:
            pass

    def _add(self, file, action, detail):
        key = (file, action, detail)
        if key in self._seen or not file:
            return
        self._seen.add(key)
        self.changes.append({"file": file, "action": action, "detail": detail})

    def summary(self):
        apk_short = ""
        if self.apk:
            apk_short = self.apk.replace("\\", "/").split("/")[-1]
        return {
            "project": self.project,
            "changes": self.changes[:60],
            "change_count": len(self.changes),
            "apk": apk_short,
            "apk_dir": "data/logs/build/" if self.apk else "",
            "signed": bool(self.signed),
            "at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
