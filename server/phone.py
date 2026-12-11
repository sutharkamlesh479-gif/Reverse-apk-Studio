"""Pull APKs from a phone connected over USB via adb (USB debugging).

Bundled Windows adb lives in tools/adb/ (adb.exe + AdbWin*.dll) so the
studio works out of the box on the user's PC; system adb is the fallback.
"""
import os
import re
import shutil
import subprocess

from . import util

_BUNDLED_WIN = os.path.join(util.BASE_DIR, "tools", "adb", "adb.exe")
_BUNDLED_LINUX = os.path.join(util.BASE_DIR, "tools", "adb", "adb")


def find_adb():
    """Path of a usable adb binary, or None."""
    if os.name == "nt" and os.path.isfile(_BUNDLED_WIN):
        return _BUNDLED_WIN
    if os.path.isfile(_BUNDLED_LINUX) and os.access(_BUNDLED_LINUX, os.X_OK):
        return _BUNDLED_LINUX
    sys_adb = shutil.which("adb")
    if sys_adb:
        return sys_adb
    if os.name == "nt" and os.path.isfile(_BUNDLED_WIN):
        return _BUNDLED_WIN
    return None


def _run(args, timeout=30):
    try:
        p = subprocess.run(args, capture_output=True, text=True,
                           errors="replace", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, "timeout"
    except OSError as e:
        return -1, str(e)


def status():
    adb = find_adb()
    out = {"adb": bool(adb), "devices": [], "error": None}
    if not adb:
        out["error"] = ("adb not found — plug tools/adb next to the app "
                        "or install platform-tools")
        return out
    rc, text = _run([adb, "devices"], timeout=20)
    if rc != 0:
        out["error"] = "adb failed to start: " + text[:200]
        return out
    devices = []
    for line in text.splitlines()[1:]:
        m = re.match(r"(\S+)\s+(\S+)", line.strip())
        if m and m.group(1) != "List":
            devices.append({"serial": m.group(1), "state": m.group(2)})
    out["devices"] = devices
    if not devices:
        out["error"] = ("No phone detected — connect USB cable, keep USB "
                        "debugging ON, and tap 'Allow' on the phone")
    elif not any(d["state"] == "device" for d in devices):
        out["error"] = ("Phone found but " + devices[0]["state"] +
                        " — unlock the phone and allow USB debugging")
    return out


def _device_serial():
    st = status()
    for d in st.get("devices", []):
        if d["state"] == "device":
            return d["serial"], None
    return None, st.get("error") or "No authorized phone connected"


def packages(query=""):
    """Third-party installed packages (optionally filtered)."""
    adb = find_adb()
    if not adb:
        return {"error": "adb not found"}
    serial, err = _device_serial()
    if err:
        return {"error": err}
    for cmd in (["shell", "cmd", "package", "list", "packages", "-3"],
                ["shell", "pm", "list", "packages", "-3"]):
        rc, text = _run([adb, "-s", serial] + cmd, timeout=40)
        if rc == 0 and "package:" in text:
            pkgs = sorted(re.findall(r"package:(\S+)", text))
            if query:
                q = query.lower()
                pkgs = [p for p in pkgs if q in p.lower()]
            return {"device": serial, "packages": pkgs}
    return {"error": "could not list packages: " + text[:200]}


def pull(package):
    """Pull the APK of `package` from the phone into data/uploads/."""
    if not re.match(r"^[A-Za-z0-9_.]+$", package or ""):
        return {"error": "invalid package name"}
    adb = find_adb()
    if not adb:
        return {"error": "adb not found"}
    serial, err = _device_serial()
    if err:
        return {"error": err}

    rc, text = _run([adb, "-s", serial, "shell", "pm", "path", package],
                    timeout=40)
    paths = re.findall(r"package:(\S+)", text)
    if rc != 0 or not paths:
        return {"error": "package not found on phone: " + package}
    remote = None
    for p in paths:
        if p.endswith("base.apk"):
            remote = p
            break
    remote = remote or paths[0]

    os.makedirs(util.UPLOADS_DIR, exist_ok=True)
    local = os.path.join(util.UPLOADS_DIR, package + ".apk")
    if os.path.exists(local):
        os.remove(local)
    rc, text = _run([adb, "-s", serial, "pull", remote, local], timeout=600)
    if rc != 0 or not os.path.isfile(local) or os.path.getsize(local) == 0:
        if os.path.exists(local):
            os.remove(local)
        return {"error": "adb pull failed: " + text[:200]}
    return {"apk": local, "bytes": os.path.getsize(local),
            "device": serial, "remote": remote}
