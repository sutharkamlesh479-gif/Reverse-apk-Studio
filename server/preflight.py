"""Startup system check: OS, disks everywhere, tools, network, AI config."""
import os
import platform
import shutil
import sys
import threading

import requests

from . import activity, settings_store, util


def _disk_checks():
    disks = []
    roots = []
    if util.is_windows():
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            p = letter + ":\\"
            if os.path.exists(p):
                roots.append(p)
    else:
        seen = set()
        try:
            with open("/proc/mounts", "r", encoding="utf-8", errors="replace") as f:
                for line in f.parts() if False else f:
                    parts = line.split()
                    if len(parts) < 3:
                        continue
                    mp, fstype = parts[1], parts[2]
                    if not fstype.startswith(("ext", "xfs", "btrfs", "zfs", "fuse.", "apfs", "hfs", "ntfs", "vfat", "exfat", "juicefs", "overlay")):
                        continue
                    if mp.startswith(("/proc", "/sys", "/dev", "/run")):
                        continue
                    if mp in seen:
                        continue
                    seen.add(mp)
                    roots.append(mp)
        except OSError:
            pass
        for p in ("/", os.path.expanduser("~"), util.DATA_DIR):
            if p not in seen and os.path.exists(p):
                roots.append(p)
    # Only the workspace disk and the OS disk may FAIL. A full removable /
    # data drive the studio never writes to (K:\ etc.) is just a warning.
    critical = set()

    def _add_critical(p):
        try:
            p = os.path.abspath(p)
            if util.is_windows():
                d = os.path.splitdrive(p)[0]
                if d:
                    critical.add(d.lower() + "\\")
            else:
                mp = os.path.realpath(p)
                while mp != "/" and not os.path.ismount(mp):
                    parent = os.path.dirname(mp)
                    if parent == mp:
                        break
                    mp = parent
                critical.add(mp)
        except Exception:
            pass

    _add_critical(util.DATA_DIR)
    if util.is_windows():
        _add_critical(os.environ.get("SystemDrive", "C:") + "\\")
    else:
        critical.add("/")

    for r in roots:
        try:
            u = shutil.disk_usage(r)
            pct = (u.used / u.total * 100) if u.total else 0
            rkey = r.lower()
            is_critical = any(rkey == c or rkey.startswith(c) for c in critical)
            status = "pass"
            if u.free < 200 * 1024 * 1024:
                status = "fail" if is_critical else "warn"
            elif pct > 92 or u.free < 1 * 1024 * 1024 * 1024:
                status = "warn"
            disks.append({
                "name": r, "status": status,
                "total": util.human_size(u.total),
                "free": util.human_size(u.free),
                "detail": f"{util.human_size(u.free)} free of {util.human_size(u.total)} ({pct:.0f}% used)",
            })
        except OSError:
            continue
    return disks[:26]


def _tool_checks():
    tools = []

    def add(name, ok_, detail, level=None, fix=None):
        tools.append({"name": name, "status": ("pass" if ok_ else (level or "fail")),
                      "detail": detail, "fix": fix})

    # Java
    rc, out = (127, "")
    try:
        rc, out = util.run_cmd(["java", "-version"], timeout=15)
    except Exception as e:
        out = str(e)
    java_ok = rc == 0
    jver = ""
    if java_ok:
        m = out.splitlines()[0] if out else ""
        jver = m.strip()
    add("Java runtime", java_ok, jver or "java not found on PATH",
        fix=None if java_ok else "Install Java 8+ (JRE/JDK) and restart this app")

    # apktool
    has_jar = os.path.isfile(util.APKTOOL_JAR) and os.path.getsize(util.APKTOOL_JAR) > 1024 * 1024
    sys_apktool = shutil.which("apktool")
    if has_jar:
        rc, out = util.run_cmd(["java", "-jar", util.APKTOOL_JAR, "--version"], timeout=60)
        ver = out.strip().splitlines()[-1] if out.strip() else "?"
        add("apktool", rc == 0, f"bundled jar — v{ver}" if rc == 0 else "jar present but not runnable",
            fix=None if rc == 0 else "Re-run Auto-fix to re-download apktool.jar")
    elif sys_apktool:
        add("apktool", True, f"system binary: {sys_apktool}")
    else:
        add("apktool", False, "not installed — needed to decompile/rebuild",
            fix="Press Auto-fix to download it automatically")

    # signer
    if os.path.isfile(util.SIGNER_JAR) and os.path.getsize(util.SIGNER_JAR) > 100000:
        add("APK signer", True, "uber-apk-signer bundled")
    else:
        rc, _ = 1, ""
        try:
            rc, _ = util.run_cmd(["jarsigner", "-help"], timeout=10)
        except Exception:
            pass
        if shutil.which("apksigner") or rc == 0:
            add("APK signer", True, "apksigner/jarsigner found")
        else:
            add("APK signer", False, "no signer available — builds will be unsigned",
                level="warn", fix="Press Auto-fix to download uber-apk-signer")

    add("jadx (optional Java view)", bool(shutil.which("jadx")),
        shutil.which("jadx") or "not installed (optional)", level="warn" if not shutil.which("jadx") else "pass")
    add("keytool", bool(shutil.which("keytool")),
        shutil.which("keytool") or "not found (used for debug keystores)",
        level="warn")
    add("zip / unzip", bool(shutil.which("zip") and shutil.which("unzip")),
        "found" if (shutil.which("zip") and shutil.which("unzip")) else "missing (optional)",
        level="warn")
    return tools


def _network_checks():
    hosts = [
        ("NVIDIA API", "https://integrate.api.nvidia.com"),
        ("OpenAI API", "https://api.openai.com"),
        ("Google Gemini API", "https://generativelanguage.googleapis.com"),
        ("GitHub (tool downloads)", "https://github.com"),
    ]
    out = []
    for name, url in hosts:
        try:
            r = requests.get(url, timeout=6, stream=True)
            out.append({"name": name, "status": "pass",
                        "detail": f"reachable (HTTP {r.status_code})"})
            r.close()
        except Exception as e:
            out.append({"name": name, "status": "warn",
                        "detail": f"unreachable: {type(e).__name__}"})
    return out


def _ai_checks():
    s = settings_store.load()
    out = []
    enabled = [p for p in s.get("providers", []) if p.get("enabled")]
    if not enabled:
        out.append({"name": "AI providers", "status": "fail",
                    "detail": "none enabled — open Settings (gear, bottom-right)",
                    "fix": "Enable at least one provider and set its API key"})
        return out
    for p in enabled:
        key = p.get("api_key") or ""
        has_key = bool(key)
        prefix_ok = True
        if p.get("id") == "nvidia" and key and not key.startswith("nvapi-"):
            prefix_ok = False
        status = "pass" if has_key and prefix_ok else "fail"
        detail = ("key set" if has_key else "API key missing")
        if not prefix_ok:
            detail = "key does not look like an NVIDIA key (expected nvapi-...)"
        out.append({"name": f"Provider: {p.get('label', p.get('id'))}",
                    "status": status, "detail": detail})
    out.append({"name": "Fallback chain",
                "status": "pass" if s.get("fallback_enabled") else "warn",
                "detail": "enabled" if s.get("fallback_enabled") else "disabled — single provider only"})
    return out


def _workspace_checks():
    out = []
    util.ensure_dirs()
    try:
        probe = os.path.join(util.DATA_DIR, ".write_probe")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        out.append({"name": "Workspace writable", "status": "pass",
                    "detail": util.DATA_DIR})
    except Exception as e:
        out.append({"name": "Workspace writable", "status": "fail", "detail": str(e)})
    try:
        free = shutil.disk_usage(util.DATA_DIR).free
        out.append({"name": "Workspace disk space", "status": "pass" if free > 500 * 1024 * 1024 else "warn",
                    "detail": f"{util.human_size(free)} free"})
    except Exception:
        pass
    return out


def run_checks(fast=False):
    groups = [
        {"title": "System", "items": [{
            "name": "Operating system", "status": "pass",
            "detail": f"{platform.system()} {platform.release()} ({platform.machine()})"},
            {"name": "Python", "status": "pass" if sys.version_info >= (3, 9) else "fail",
             "detail": platform.python_version()},
            {"name": "CPU / memory", "status": "pass",
             "detail": f"{os.cpu_count() or '?'} threads"},
        ]},
        {"title": "Disks", "items": _disk_checks()},
        {"title": "Workspace", "items": _workspace_checks()},
        {"title": "Tools", "items": _tool_checks()},
        {"title": "AI Configuration", "items": _ai_checks()},
    ]
    if not fast:
        groups.append({"title": "Network", "items": _network_checks()})
    counts = {"pass": 0, "warn": 0, "fail": 0}
    for g in groups:
        for it in g["items"]:
            counts[it.get("status", "warn")] = counts.get(it.get("status", "warn"), 0) + 1
    overall = "fail" if counts.get("fail") else ("warn" if counts.get("warn") else "pass")
    return {"groups": groups, "counts": counts, "overall": overall}


_fix_lock = threading.Lock()


def auto_fix():
    """Download missing bundled tools. Safe to run repeatedly."""
    import urllib.request
    done = []
    if not _fix_lock.acquire(blocking=False):
        return {"done": done, "message": "Auto-fix already running"}
    try:
        targets = []
        if not (os.path.isfile(util.APKTOOL_JAR) and os.path.getsize(util.APKTOOL_JAR) > 1024 * 1024):
            targets.append((util.APKTOOL_JAR,
                            "https://github.com/iBotPeaches/Apktool/releases/download/v3.0.3/apktool_3.0.3.jar",
                            "apktool.jar"))
        if not (os.path.isfile(util.SIGNER_JAR) and os.path.getsize(util.SIGNER_JAR) > 100000):
            targets.append((util.SIGNER_JAR,
                            "https://github.com/patrickfav/uber-apk-signer/releases/download/v1.3.0/uber-apk-signer-1.3.0.jar",
                            "uber-apk-signer.jar"))
        for dest, url, label in targets:
            activity.activity(f"Downloading {label} ...", "info")
            tmp = dest + ".part"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "apk-agent-studio"})
                with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as f:
                    shutil.copyfileobj(resp, f)
                if os.path.getsize(tmp) < 10000:
                    raise IOError("download too small")
                os.replace(tmp, dest)
                done.append(label)
                activity.activity(f"Installed {label}", "ok")
            except Exception as e:
                activity.activity(f"Download failed for {label}: {e}", "err")
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
        util.ensure_dirs()
        return {"done": done, "message": "Auto-fix complete" if done else "Nothing needed fixing"}
    finally:
        _fix_lock.release()
