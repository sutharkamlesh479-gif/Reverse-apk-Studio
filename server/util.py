"""Shared helpers: paths, responses, subprocess safety."""
import json
import os
import re
import shutil
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
UPLOADS_DIR = os.path.join(DATA_DIR, "uploads")
PROJECTS_DIR = os.path.join(DATA_DIR, "projects")
LOGS_DIR = os.path.join(DATA_DIR, "logs")
TOOLS_DIR = os.path.join(BASE_DIR, "tools")
WEB_DIR = os.path.join(BASE_DIR, "web")
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
DEFAULT_SETTINGS_PATH = os.path.join(BASE_DIR, "default_settings.json")
APKTOOL_JAR = os.path.join(TOOLS_DIR, "apktool.jar")
SIGNER_JAR = os.path.join(TOOLS_DIR, "uber-apk-signer.jar")


def ensure_dirs():
    for d in (DATA_DIR, UPLOADS_DIR, PROJECTS_DIR, LOGS_DIR, TOOLS_DIR):
        os.makedirs(d, exist_ok=True)


class ApiError(Exception):
    def __init__(self, message, status=400, extra=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra or {}


def ok(**kwargs):
    payload = {"ok": True}
    payload.update(kwargs)
    return payload


def err(message, status=400, **kwargs):
    payload = {"ok": False, "error": message}
    payload.update(kwargs)
    return payload, status


_NOISE_RES = [
    # Kali login banner block (┏━ … hushlogin)
    re.compile(r"┏━.*?hushlogin[^\n]*\n?", re.S),
    # MOTD / shell-rc one-liners that pollute subprocess output
    re.compile(r"^Welcome to (GNU )?Debian.*\n?", re.M),
    re.compile(r"^The programs included with the Debian.*\n?", re.M | re.S),
    re.compile(r"^Last login:.*\n", re.M),
]


def strip_noise(text):
    """Remove shell-banner noise (Kali/Debian motd) from command output."""
    if not text:
        return text
    for rx in _NOISE_RES:
        text = rx.sub("", text)
    return text.strip()


def safe_join(root, user_path):
    """Join user-supplied relative path under root, rejecting traversal."""
    if user_path is None:
        user_path = ""
    user_path = str(user_path).replace("\\", "/").strip()
    if os.path.isabs(user_path) or re.match(r"^[A-Za-z]:", user_path):
        raise ApiError("Absolute paths are not allowed here")
    norm = os.path.normpath(user_path.replace("/", os.sep))
    if norm in (".", ""):
        norm = ""
    full = os.path.normpath(os.path.join(root, norm)) if norm else os.path.normpath(root)
    root_abs = os.path.normpath(root)
    if full != root_abs and not full.startswith(root_abs + os.sep):
        raise ApiError("Path escapes the project directory")
    return full


def looks_binary(path, max_probe=8192):
    try:
        with open(path, "rb") as f:
            chunk = f.read(max_probe)
        if b"\x00" in chunk:
            return True
        chunk.decode("utf-8")
        return False
    except (OSError, UnicodeDecodeError):
        return True


def read_text_file(path, offset=1, limit=100000):
    """Read a text file returning (content, total_lines, truncated)."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    total = len(lines)
    offset = max(1, int(offset or 1))
    limit = max(1, min(int(limit or 100000), 100000))
    seg = lines[offset - 1: offset - 1 + limit]
    return "".join(seg), total, (offset > 1 or offset - 1 + limit < total)


def run_cmd(args, cwd=None, timeout=300, env=None, on_line=None, shell=False):
    """Run a command, streaming lines to on_line. Returns (rc, output)."""
    output_lines = []
    try:
        proc = subprocess.Popen(
            args, cwd=cwd, shell=shell, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
    except FileNotFoundError as e:
        return 127, f"Command not found: {e}"
    try:
        for line in proc.stdout:
            line = line.rstrip("\n")
            output_lines.append(line)
            if on_line:
                try:
                    on_line(line)
                except Exception:
                    pass
            if len(output_lines) > 20000:
                break
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:
            pass
        output_lines.append("[timeout] command killed")
        return 124, "\n".join(output_lines)
    return proc.returncode, "\n".join(output_lines)


def which(name):
    return shutil.which(name)


def human_size(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "?"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} PB"


def dump_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


def is_windows():
    return sys.platform.startswith("win")
