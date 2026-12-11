"""APK operations: decompile, browse, edit, inspect, check, rebuild+sign."""
import base64
import datetime
import mimetypes
import os
import re
import shutil
import threading
import xml.etree.ElementTree as ET

from . import activity, settings_store, util
from .util import ApiError, safe_join

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
_ops_lock = threading.RLock()
META_NAME = ".agent_meta.json"


def _meta_path(project):
    return os.path.join(project, META_NAME)


_STACK_LINE = re.compile(r"^\s*(at\s+\S|Caused by:|Exception in thread)")


def _quiet_line(s):
    """Drop java stack-trace noise from the live activity feed (the useful
    `error:` lines always remain). Returns None to skip the line."""
    if "SourceFile" in s or _STACK_LINE.search(s):
        return None
    return s


def _run_apktool(args, on_line, timeout=600):
    if not os.path.exists(util.APKTOOL_JAR):
        raise ApiError("apktool.jar is missing — run Auto-fix in the System Check panel", 500)
    cmd = ["java", "-Xmx1024m", "-jar", util.APKTOOL_JAR] + args

    def filtered(line):
        if _quiet_line(line) is None:
            return
        on_line(line)

    return util.run_cmd(cmd, timeout=timeout, on_line=filtered)


def decompile(apk_path, project_name=None, on_line=None):
    """Decode an APK into data/projects/<name>. Returns project dir name."""
    on_line = on_line or (lambda s: None)
    if not os.path.isfile(apk_path):
        raise ApiError(f"APK not found: {apk_path}", 404)
    if not apk_path.lower().endswith(".apk"):
        raise ApiError("File is not an .apk", 400)
    base = project_name or os.path.splitext(os.path.basename(apk_path))[0]
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._") or "app"
    project = os.path.join(util.PROJECTS_DIR, base)
    with _ops_lock:
        if os.path.isdir(project):
            shutil.rmtree(project, ignore_errors=True)
        os.makedirs(os.path.dirname(project), exist_ok=True)
        on_line(f"Decoding {os.path.basename(apk_path)} with apktool ...")
        activity.activity(f"Decompiling {os.path.basename(apk_path)} ...", "info")
        rc, out = _run_apktool(["d", "-f", "-o", project, apk_path], on_line)
        if rc != 0 or not os.path.isfile(os.path.join(project, "AndroidManifest.xml")):
            raise ApiError(f"apktool failed (rc={rc}):\n{out[-2000:]}", 500)
        meta = {
            "apk": os.path.abspath(apk_path),
            "apk_name": os.path.basename(apk_path),
            "apk_size": os.path.getsize(apk_path),
            "decompiled_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "project": base,
        }
        util.dump_json(_meta_path(project), meta)
        activity.activity(f"Decompile complete: projects/{base}", "ok")
        return base


def list_projects():
    out = []
    if not os.path.isdir(util.PROJECTS_DIR):
        return out
    for name in sorted(os.listdir(util.PROJECTS_DIR)):
        p = os.path.join(util.PROJECTS_DIR, name)
        if os.path.isdir(p) and os.path.isfile(os.path.join(p, "AndroidManifest.xml")):
            meta = util.load_json(_meta_path(p), {})
            out.append({
                "name": name,
                "apk_name": meta.get("apk_name"),
                "decompiled_at": meta.get("decompiled_at"),
                "size": util.human_size(_dir_size(p)),
            })
    return out


def _dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def project_root(name):
    if not name or not re.match(r"^[A-Za-z0-9._-]+$", str(name)):
        raise ApiError("Invalid project name", 400)
    root = os.path.join(util.PROJECTS_DIR, str(name))
    if not os.path.isdir(root):
        raise ApiError(f"Project not found: {name}", 404)
    return root


def tree(root, rel=""):
    """Lazy directory listing (one level)."""
    target = safe_join(root, rel)
    if not os.path.exists(target):
        raise ApiError(f"No such folder: {rel or '/'}", 404)
    if not os.path.isdir(target):
        raise ApiError("Not a directory", 400)
    items = []
    try:
        entries = os.listdir(target)
    except OSError as e:
        raise ApiError(str(e), 500)
    for e in entries:
        if e in (".git", META_NAME) or e.startswith(".agent_"):
            continue
        full = os.path.join(target, e)
        try:
            is_dir = os.path.isdir(full)
            size = None if is_dir else os.path.getsize(full)
        except OSError:
            continue
        items.append({
            "name": e,
            "path": (rel + "/" + e).lstrip("/") if rel else e,
            "type": "dir" if is_dir else "file",
            "size": size,
        })
    items.sort(key=lambda x: (0 if x["type"] == "dir" else 1, x["name"].lower()))
    return items


def read_file(root, rel, offset=1, limit=5000):
    path = safe_join(root, rel)
    if not os.path.isfile(path):
        raise ApiError("File not found", 404)
    size = os.path.getsize(path)
    if size > 8 * 1024 * 1024:
        raise ApiError("File too large to open (>8 MB)", 413)
    if util.looks_binary(path):
        with open(path, "rb") as f:
            data = f.read()
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        preview = data[:4096]
        return {
            "path": rel, "binary": True, "mime": mime, "size": size,
            "is_image": mime.startswith("image/"),
            "b64": base64.b64encode(preview).decode("ascii") if mime.startswith("image/") else None,
            "hex": _hexdump(preview) if not mime.startswith("image/") else None,
            "truncated": len(data) > len(preview),
        }
    content, total, truncated = util.read_text_file(path, offset, limit)
    return {"path": rel, "binary": False, "mime": "text/plain", "size": size,
            "content": content, "total_lines": total, "truncated": truncated}


def _hexdump(data, width=16):
    lines = []
    for i in range(0, len(data), width):
        chunk = data[i:i + width]
        hexpart = " ".join(f"{b:02x}" for b in chunk)
        asciipart = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{i:08x}  {hexpart:<{width * 3}}  {asciipart}")
    return "\n".join(lines)


def write_file(root, rel, content):
    if rel.endswith("/"):
        raise ApiError("Cannot write to a directory", 400)
    path = safe_join(root, rel)
    with _ops_lock:
        os.makedirs(os.path.dirname(path) or root, exist_ok=True)
        tmp = path + ".tmp_write"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        os.replace(tmp, path)
    activity.activity(f"Saved {rel}", "ok", file=rel)
    return {"path": rel, "size": os.path.getsize(path)}


# ---------------------------------------------------------------- app info

def _manifest_path(root):
    return os.path.join(root, "AndroidManifest.xml")


def _load_manifest(root):
    path = _manifest_path(root)
    if not os.path.isfile(path):
        raise ApiError("AndroidManifest.xml not found", 404)
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _resolve_string(root, ref):
    """Resolve @string/name (or @android:string) to its value."""
    if not ref or not ref.startswith("@"):
        return ref
    m = re.match(r"@(\+?)string/(\w+)", ref)
    if not m:
        return ref
    name = m.group(2)
    for vf in ("values/strings.xml", "values/values.xml"):
        p = os.path.join(root, "res", vf)
        if os.path.isfile(p):
            try:
                tree = ET.parse(p)
                for el in tree.getroot().iter("string"):
                    if el.get("name") == name:
                        return "".join(el.itertext())
            except Exception:
                pass
    return ref


def _find_icon(root, ref):
    """Resolve android:icon reference to a real image file path (relative)."""
    if not ref:
        return None
    m = re.match(r"@(\+?)(drawable|mipmap|android:drawable)/(\w+)", ref)
    if not m:
        # maybe a plain file name
        m2 = re.match(r"res/([\w-]+)/([\w.]+)", ref)
        if m2 and os.path.isfile(os.path.join(root, ref)):
            return ref
        return None
    kind, name = m.group(2).replace("android:", ""), m.group(3)
    res_dir = os.path.join(root, "res")
    candidates = []
    if not os.path.isdir(res_dir):
        return None
    for d in os.listdir(res_dir):
        if d.startswith(kind) or d.startswith("mipmap") and kind == "drawable":
            base = os.path.join(res_dir, d)
            if not os.path.isdir(base):
                continue
            for ext in (".png", ".webp", ".jpg", ".jpeg", ".xml"):
                p = os.path.join(base, name + ext)
                if os.path.isfile(p):
                    candidates.append(p)
    if not candidates:
        return None
    # prefer real raster images, largest
    rasters = [c for c in candidates if not c.endswith(".xml")]
    pool = rasters or candidates
    pool.sort(key=lambda p: os.path.getsize(p), reverse=True)
    return os.path.relpath(pool[0], root).replace(os.sep, "/")


def app_info(root):
    manifest = _load_manifest(root)
    try:
        root_el = ET.fromstring(manifest)
    except Exception as e:
        raise ApiError(f"AndroidManifest.xml is not valid XML: {e}", 500)

    pkg = root_el.get("package", "")
    version_name = root_el.get(ANDROID_NS + "versionName") or root_el.get("versionName") or ""
    version_code = root_el.get(ANDROID_NS + "versionCode") or root_el.get("versionCode") or ""

    app_el = root_el.find("application")
    label_ref = app_el.get(ANDROID_NS + "label") if app_el is not None else None
    icon_ref = app_el.get(ANDROID_NS + "icon") if app_el is not None else None
    app_name = _resolve_string(root, label_ref) if label_ref else pkg.rsplit(".", 1)[-1]

    min_sdk = target_sdk = ""
    uses_sdk = root_el.find("uses-sdk")
    if uses_sdk is not None:
        min_sdk = uses_sdk.get(ANDROID_NS + "minSdkVersion", "")
        target_sdk = uses_sdk.get(ANDROID_NS + "targetSdkVersion", "")

    perms = []
    for el in root_el.iter("uses-permission"):
        n = el.get(ANDROID_NS + "name") or el.get("name")
        if n:
            perms.append(n)

    activities = sum(1 for _ in root_el.iter("activity"))
    services = sum(1 for _ in root_el.iter("service"))
    receivers = sum(1 for _ in root_el.iter("receiver"))
    providers = sum(1 for _ in root_el.iter("provider"))

    icon_rel = _find_icon(root, icon_ref)
    meta = util.load_json(_meta_path(root), {})

    # apktool.yml version info as fallback
    yml = ""
    yml_path = os.path.join(root, "apktool.yml")
    if os.path.isfile(yml_path):
        with open(yml_path, "r", encoding="utf-8", errors="replace") as f:
            yml = f.read()
    yml_ver = re.search(r"versionName:\s*['\"]?([^\s'\"]+)", yml)
    yml_code = re.search(r"versionCode:\s*['\"]?([^\s'\"]+)", yml)
    if not version_name and yml_ver:
        version_name = yml_ver.group(1)
    if not version_code and yml_code:
        version_code = yml_code.group(1)
    if not min_sdk:
        m = re.search(r"minSdkVersion:\s*['\"]?(\d+)", yml)
        if m:
            min_sdk = m.group(1)
    if not target_sdk:
        m = re.search(r"targetSdkVersion:\s*['\"]?(\d+)", yml)
        if m:
            target_sdk = m.group(1)

    smali_count = 0
    for _r, _d, files in os.walk(root):
        smali_count += sum(1 for f in files if f.endswith(".smali"))

    return {
        "project": os.path.basename(root),
        "appName": app_name,
        "labelRef": label_ref or "",
        "package": pkg,
        "versionName": version_name or (yml_ver.group(1) if yml_ver else ""),
        "versionCode": version_code or (yml_code.group(1) if yml_code else ""),
        "minSdk": str(min_sdk),
        "targetSdk": str(target_sdk),
        "icon": icon_rel,
        "permissions": perms,
        "permissionCount": len(perms),
        "components": {"activities": activities, "services": services,
                       "receivers": receivers, "providers": providers},
        "smaliFiles": smali_count,
        "apkName": meta.get("apk_name"),
        "apkSize": meta.get("apk_size"),
        "apkSizeHuman": util.human_size(meta.get("apk_size", 0)) if meta.get("apk_size") else "",
        "decompiledAt": meta.get("decompiled_at"),
        "projectSizeHuman": util.human_size(_dir_size(root)),
        "valid": True,
    }


EDITABLE_FIELDS = ("appName", "versionName", "versionCode", "package")


def edit_app_info(root, field, value):
    """Double-click edits from the APP INFO panel. All changes verified."""
    if field not in EDITABLE_FIELDS:
        raise ApiError(f"Unknown field: {field}", 400)
    value = str(value).strip()
    if not value:
        raise ApiError("Value cannot be empty", 400)
    if field == "package" and not re.match(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$", value):
        raise ApiError("Invalid package name (e.g. com.example.app)", 400)
    if field == "versionCode" and not re.match(r"^\d+$", value):
        raise ApiError("versionCode must be a number", 400)

    manifest = _load_manifest(root)
    original = manifest

    if field in ("versionName", "versionCode"):
        attr = f"android:{field}"   # raw XML uses the android: prefix, not Clark notation
        if re.search(rf'{re.escape(attr)}="[^"]*"', manifest):
            manifest = re.sub(rf'{re.escape(attr)}="[^"]*"',
                              lambda m: f'{attr}="{value}"', manifest, count=1)
        elif re.search(rf'\s{field}="[^"]*"', manifest):
            manifest = re.sub(rf'(\s){field}="[^"]*"',
                              lambda m: f'{m.group(1)}{field}="{value}"', manifest, count=1)
        else:
            manifest = re.sub(r"(<manifest\b)",
                              rf'\1 {attr}="{value}"', manifest, count=1)
    elif field == "appName":
        app_m = re.search(r"<application\b[^>]*>", manifest, re.S)
        if not app_m:
            raise ApiError("No <application> tag in manifest", 500)
        tag = app_m.group(0)
        label_m = re.search(r'android:label="([^"]*)"', tag)
        if label_m and label_m.group(1).startswith("@string/"):
            sname = label_m.group(1).split("/", 1)[1]
            if not _update_string(root, sname, value):
                manifest = manifest.replace(label_m.group(0), f'android:label="{_esc(value)}"', 1)
        elif label_m:
            manifest = manifest.replace(label_m.group(0), f'android:label="{_esc(value)}"', 1)
        else:
            new_tag = tag[:-1] + f' android:label="{_esc(value)}">'
            manifest = manifest.replace(tag, new_tag, 1)
    elif field == "package":
        old = re.search(r'package="([^"]+)"', manifest)
        if not old:
            raise ApiError("Manifest has no package attribute", 500)
        old_pkg = old.group(1)
        if old_pkg != value:
            _rename_package(root, old_pkg, value)
            activity.activity(f"Package renamed: {old_pkg} -> {value}", "ok")
            _backup(root, "package", old_pkg)
            return {"field": field, "value": value, "old": old_pkg}

    if manifest != original:
        _backup(root, field, _current_field_value(original, field))
        with open(_manifest_path(root), "w", encoding="utf-8", newline="") as f:
            f.write(manifest)
        activity.activity(f"App info updated: {field} = {value}", "ok")
    return {"field": field, "value": value}


def _esc(s):
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def _current_field_value(manifest, field):
    if field in ("versionName", "versionCode"):
        m = re.search(rf'android:{field}="([^"]*)"', manifest)
        if not m:
            m = re.search(rf'\s{field}="([^"]*)"', manifest)
        return m.group(1) if m else ""
    if field == "package":
        m = re.search(r'package="([^"]+)"', manifest)
        return m.group(1) if m else ""
    if field == "appName":
        m = re.search(r'<application\b[^>]*android:label="([^"]*)"', manifest, re.S)
        return m.group(1) if m else ""
    return ""


def _update_string(root, name, value):
    """Update @string/<name> in the base values dir AND every locale variant."""
    res_dir = os.path.join(root, "res")
    if not os.path.isdir(res_dir):
        return 0
    changed = 0
    for d in sorted(os.listdir(res_dir)):
        if not (d == "values" or d.startswith("values-")):
            continue
        p = os.path.join(res_dir, d, "strings.xml")
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except OSError:
            continue
        pattern = rf'(<string name="{re.escape(name)}">)(.*?)(</string>)'
        if not re.search(pattern, content, re.S):
            continue
        content = re.sub(pattern, lambda m: m.group(1) + _esc(value) + m.group(3),
                         content, count=1, flags=re.S)
        try:
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(content)
            changed += 1
        except OSError:
            continue
    if changed:
        activity.activity(f"Updated @string/{name} in {changed} locale file(s)", "ok")
    return changed


def _backup(root, field, old_value):
    try:
        bp = os.path.join(root, ".agent_backup.json")
        data = util.load_json(bp, {})
        data.setdefault("original", {})[field] = old_value
        data["at"] = datetime.datetime.now().isoformat(timespec="seconds")
        util.dump_json(bp, data)
    except Exception:
        pass


def _rename_package(root, old_pkg, new_pkg):
    """Rename package: manifest + smali tree + descriptor/string references."""
    old_slash = old_pkg.replace(".", "/")
    new_slash = new_pkg.replace(".", "/")

    # 1) manifest
    manifest = _load_manifest(root)
    manifest = manifest.replace(f'package="{old_pkg}"', f'package="{new_pkg}"')
    manifest = manifest.replace(old_pkg, new_pkg)
    with open(_manifest_path(root), "w", encoding="utf-8", newline="") as f:
        f.write(manifest)

    # 2) smali directories
    for entry in os.listdir(root):
        if entry.startswith("smali"):
            base = os.path.join(root, entry)
            if not os.path.isdir(base):
                continue
            old_dir = os.path.join(base, *old_slash.split("/"))
            if os.path.isdir(old_dir):
                new_dir = os.path.join(base, *new_slash.split("/"))
                os.makedirs(os.path.dirname(new_dir), exist_ok=True)
                if os.path.exists(new_dir):
                    shutil.rmtree(new_dir, ignore_errors=True)
                shutil.move(old_dir, new_dir)
                # prune now-empty old package directories
                p = os.path.dirname(old_dir)
                while p.startswith(base + os.sep) and p != base:
                    try:
                        os.rmdir(p)
                    except OSError:
                        break
                    p = os.path.dirname(p)

    # 3) references inside smali + xml + yml
    repl = (
        (f"L{old_slash}/", f"L{new_slash}/"),
        (f"L{old_slash};", f"L{new_slash};"),
        (old_pkg, new_pkg),
    )
    changed = 0
    for r, _d, files in os.walk(root):
        if os.sep + "original" in r:
            continue
        for fn in files:
            if not fn.endswith((".smali", ".xml", ".yml", ".json", ".version")):
                continue
            p = os.path.join(r, fn)
            try:
                with open(p, "r", encoding="utf-8", errors="strict") as f:
                    c = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            orig = c
            for a, b in repl:
                c = c.replace(a, b)
            if c != orig:
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(c)
                changed += 1
    activity.activity(f"Package rename applied across {changed} files", "ok")


# ---------------------------------------------------------------- checks

def _crash_audits(root, mtext, add):
    """Static audits for the classic 'installs but crashes on open' causes.

    A) onCreate must call super.onCreate (and before setContentView)
    B) setContentView(int) ids must be registered layout ids in public.xml
    C) AppCompatActivity subclasses need an AppCompat/Material theme
    D) postDelayed(this) requires the class to implement Runnable
    """
    pkg_m = re.search(r'package="([^"]+)"', mtext)
    pkg = pkg_m.group(1) if pkg_m else ""
    try:
        sroots = [d for d in os.listdir(root)
                  if d == "smali" or re.match(r"smali_classes\d*$", d)]
    except OSError:
        sroots = []

    def _find_smali(fqcn):
        rel = fqcn.replace(".", "/") + ".smali"
        for sr in sroots:
            p = os.path.join(root, sr, rel)
            if os.path.isfile(p):
                return p
        return None

    # declared activities (activity-alias has NO class of its own)
    act_classes = []
    for m in re.finditer(
            r'<activity\b([^>]*?)(?:/>|>(.*?)</activity>)', mtext, re.S):
        attrs, body = m.group(1), m.group(2) or ""
        nm = re.search(r'android:name="([^"]+)"', attrs)
        if not nm:
            continue
        cls = nm.group(1)
        if cls.startswith("."):
            cls = pkg + cls
        act_classes.append((cls, attrs + body))

    app_theme_m = re.search(
        r'<application[^>]*android:theme="@style/([^"]+)"', mtext)
    app_theme = app_theme_m.group(1) if app_theme_m else None

    # ---- layout ids registered in public.xml
    layout_ids = set()
    layout_type = None
    pub = os.path.join(root, "res", "values", "public.xml")
    try:
        with open(pub, "r", encoding="utf-8", errors="replace") as f:
            for pm in re.finditer(
                    r'<public type="layout" name="[^"]+" id="(0x[0-9a-fA-F]+)"',
                    f.read()):
                v = int(pm.group(1), 16)
                layout_ids.add(v)
                layout_type = (v >> 16) & 0xFF
    except OSError:
        pass

    # ---- style parents (for theme chain resolution)
    style_parent = {}
    for sf in ("styles.xml", "themes.xml"):
        sp = os.path.join(root, "res", "values", sf)
        try:
            with open(sp, "r", encoding="utf-8", errors="replace") as f:
                sx = f.read()
            for sm in re.finditer(
                    r'<style name="([^"]+)"(?:\s+parent="([^"]+)")?', sx):
                if sm.group(1) not in style_parent or sm.group(2):
                    style_parent[sm.group(1)] = sm.group(2)
        except OSError:
            pass

    def _theme_is_compat(name):
        """True if the style chain reaches AppCompat/Material Components."""
        seen = set()
        cur = name
        while cur and cur not in seen:
            seen.add(cur)
            if "AppCompat" in cur or "Material3" in cur \
                    or "MaterialComponents" in cur:
                return True
            p = style_parent.get(cur)
            if p:
                if p.startswith("@android:style/"):
                    return False          # framework theme, no AppCompat
                cur = p.replace("@style/", "").replace("android:style/", "")
                continue
            # implicit parent from dotted name: Theme.Foo.Bar -> Theme.Foo
            if "." in cur:
                cur = cur.rsplit(".", 1)[0]
            else:
                return False
        return False

    def _super_chain_has_appcompat(fqcn):
        cur = fqcn
        seen = set()
        for _ in range(20):
            if not cur or not cur.startswith("L") or cur in seen:
                return False
            seen.add(cur)
            if "androidx/appcompat/app/AppCompatActivity" in cur:
                return True
            if cur in ("Landroid/app/Activity;", "Ljava/lang/Object;"):
                return False
            p = _find_smali(cur[1:-1])
            if not p:
                return False              # framework / not in project
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    head = f.read(600)
            except OSError:
                return False
            sm = re.search(r"^\.super (\S+)", head, re.M)
            if not sm:
                return False
            cur = sm.group(1)
        return False

    for cls, block in act_classes:
        path = _find_smali(cls)
        if not path:
            continue                     # missing class -> launch-safety
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                code = f.read()
        except OSError:
            continue

        # A) onCreate super-call + order
        for om in re.finditer(
                r"\.method[^\n]*onCreate\(Landroid/os/Bundle;\)V[\s\S]*?"
                r"\.end method", code):
            body = om.group(0)
            sm = re.search(
                r"invoke-super \{[^}]*\}, \S+->onCreate\(Landroid/os/Bundle;\)V",
                body)
            if not sm:
                add("error", rel,
                    f"{cls}: onCreate does not call super.onCreate() "
                    f"— instant crash on open")
            else:
                scv = body.find("setContentView")
                if scv != -1 and sm.start() > scv:
                    add("error", rel,
                        f"{cls}: setContentView() called BEFORE "
                        f"super.onCreate() — crash on open")

        # B) setContentView(int) ids must be real layout ids
        last_const = {}
        for line in code.splitlines():
            cm = re.match(r"\s*const(?:/high16)? (v\d+), (0x[0-9a-fA-F]+)",
                          line)
            if cm:
                last_const[cm.group(1)] = int(cm.group(2), 16)
                continue
            if "->setContentView(I)V" in line and layout_ids and \
                    layout_type is not None:
                regs = re.findall(r"v\d+", line.split("{", 1)[-1]
                                  .split("}", 1)[0])
                for r in regs[1:]:
                    cid = last_const.get(r)
                    if cid is None:
                        continue
                    if ((cid >> 16) & 0xFF) == layout_type and \
                            cid not in layout_ids:
                        add("error", rel,
                            f"{cls}: setContentView uses layout id "
                            f"0x{cid:08x} that is NOT in public.xml "
                            f"— Resources crash on open")

        # D) passing this (p0) to postDelayed requires Runnable
        if "postDelayed(Ljava/lang/Runnable;J)Z" in code and \
                ".implements Ljava/lang/Runnable;" not in code and \
                re.search(r"postDelayed \{[^}]*\bp0\b", code):
            add("error", rel,
                f"{cls}: passes itself to Handler.postDelayed but does not "
                f"implement Runnable — VerifyError crash")

        # C) AppCompat subclass needs an AppCompat/Material theme
        if _super_chain_has_appcompat(cls):
            tm = re.search(r'android:theme="@style/([^"]+)"', block)
            theme = tm.group(1) if tm else app_theme
            if theme and not _theme_is_compat(theme):
                add("error", rel,
                    f"{cls}: extends AppCompatActivity but theme "
                    f"'{theme}' is not AppCompat/Material — crash on open")


def check_app(root):
    """Static health check of the decoded project. Returns issues list."""
    issues = []

    def add(sev, file, msg, line=None):
        issues.append({"severity": sev, "file": file, "message": msg, "line": line})

    # manifest
    mpath = _manifest_path(root)
    if not os.path.isfile(mpath):
        add("error", "AndroidManifest.xml", "Manifest missing")
        return {"issues": issues, "passed": False}
    try:
        with open(mpath, "r", encoding="utf-8", errors="replace") as f:
            mtext = f.read()
        ET.fromstring(mtext)
    except Exception as e:
        add("error", "AndroidManifest.xml", f"XML parse error: {e}")
        return {"issues": issues, "passed": False}

    if 'package="' not in mtext:
        add("error", "AndroidManifest.xml", "Missing package attribute")
    if "versionName" not in mtext and not re.search(
            r"versionName:",
            open(os.path.join(root, "apktool.yml"), encoding="utf-8", errors="replace").read()
            if os.path.isfile(os.path.join(root, "apktool.yml")) else ""):
        add("warn", "AndroidManifest.xml", "No versionName declared")
    if "<application" not in mtext:
        add("error", "AndroidManifest.xml", "No <application> element")

    # duplicate component names
    names = re.findall(r'<(?:activity|service|receiver|provider)\b[^>]*android:name="([^"]+)"', mtext)
    seen = set()
    for n in names:
        if n in seen:
            add("warn", "AndroidManifest.xml", f"Duplicate component declaration: {n}")
        seen.add(n)

    # minSdk vs targetSdk
    mn = re.search(r'minSdkVersion="(\d+)"', mtext)
    tg = re.search(r'targetSdkVersion="(\d+)"', mtext)
    if mn and tg and int(mn.group(1)) > int(tg.group(1)):
        add("error", "AndroidManifest.xml",
            f"minSdk ({mn.group(1)}) > targetSdk ({tg.group(1)})")

    # ---- LAUNCH SAFETY: the #1 cause of install-then-crash ----
    pkg_m = re.search(r'package="([^"]+)"', mtext)
    pkg = pkg_m.group(1) if pkg_m else ""
    smali_roots = [d for d in (os.listdir(root) if os.path.isdir(root) else [])
                   if d == "smali" or re.match(r"smali_classes\d*$", d)]

    def _class_exists(fqcn):
        if not fqcn:
            return False
        rel = fqcn.lstrip(".")
        if fqcn.startswith("."):
            rel = pkg + fqcn
        rel_path = rel.replace(".", "/") + ".smali"
        for sr in smali_roots:
            if os.path.isfile(os.path.join(root, sr, rel_path)):
                return True
            # dex splits may nest under the same path
        return False

    # NOTE: activity-alias MUST come before activity — otherwise the
    # alternation matches "activity" inside "activity-alias" and alias
    # names (e.g. ...SplashActivity.Grey_black) get falsely reported as
    # missing classes (they are aliases, not classes).
    elem_re = re.compile(
        r'<(activity-alias|activity|service|receiver|provider)\b'
        r'([^>]*?)(?:/>|>(.*?)</\1>)', re.S)
    launcher_found = False
    for tag, attrs, body in elem_re.findall(mtext):
        block = (attrs or "") + (body or "")
        name_m = re.search(r'android:name="([^"]+)"', attrs or "")
        target_m = re.search(r'android:targetActivity="([^"]+)"', attrs or "")
        if tag == "activity-alias":
            cls = target_m.group(1) if target_m else None
            label = f"activity-alias target {cls}"
        else:
            cls = name_m.group(1) if name_m else None
            label = f"{tag} {cls}"
        if not cls or cls.startswith("android.") or "${" in cls:
            continue
        has_launcher = "android.intent.category.LAUNCHER" in block
        if has_launcher:
            launcher_found = True
        if not _class_exists(cls):
            sev = "error" if has_launcher or tag in ("activity", "service") \
                else "warn"
            add(sev, "AndroidManifest.xml",
                f"Declared {label} but its class is MISSING from smali "
                f"(app will crash on open)")
    if not launcher_found:
        add("error", "AndroidManifest.xml",
            "No LAUNCHER activity/alias found — app cannot be opened")

    # localeConfig file must exist when declared
    lc = re.search(r'android:localeConfig="@xml/([^"]+)"', mtext)
    if lc:
        lc_path = os.path.join(root, "res", "xml", lc.group(1) + ".xml")
        if not os.path.isfile(lc_path):
            add("error", "AndroidManifest.xml",
                f"localeConfig @xml/{lc.group(1)} declared but file missing")

    # ---------- CRASH AUDITS (why apps die on open) ----------
    _crash_audits(root, mtext, add)

    # apktool.yml
    if not os.path.isfile(os.path.join(root, "apktool.yml")):
        add("warn", "apktool.yml", "apktool.yml missing — rebuild may fail")

    # smali sanity: .method / .endmethod balance
    smali_checked = 0
    for r, _d, files in os.walk(root):
        if os.sep + "original" in r:
            continue
        for fn in files:
            if not fn.endswith(".smali"):
                continue
            p = os.path.join(r, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            smali_checked += 1
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    txt = f.read()
            except OSError:
                continue
            m_count = len(re.findall(r"^\s*\.method\b", txt, re.M))
            e_count = len(re.findall(r"^\s*\.end method\b", txt, re.M))
            if m_count != e_count:
                add("error", rel, f"Unbalanced .method/.end method ({m_count} vs {e_count})")
            if "\x00" in txt:
                add("error", rel, "Binary data inside smali file")
            if smali_checked > 4000:
                break
        if smali_checked > 4000:
            break

    # xml resources parse
    res_errors = 0
    for r, _d, files in os.walk(os.path.join(root, "res")):
        for fn in files:
            if not fn.endswith(".xml"):
                continue
            p = os.path.join(r, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    ET.fromstring(f.read())
            except Exception as e:
                res_errors += 1
                add("error", rel, f"XML parse error: {e}")
            if res_errors > 50:
                add("warn", "res/", "More than 50 broken XML files — stopped counting")
                break
        if res_errors > 50:
            break

    # icon present
    try:
        info = app_info(root)
        if info.get("icon") is None:
            add("warn", "res/", "Launcher icon could not be resolved")
        if not info.get("appName"):
            add("warn", "AndroidManifest.xml", "App name is empty")
    except ApiError as e:
        add("error", "AndroidManifest.xml", str(e))

    errors = sum(1 for i in issues if i["severity"] == "error")
    activity.activity(f"Check finished: {errors} error(s), {len(issues) - errors} warning(s)",
                      "ok" if errors == 0 else "err")
    return {"issues": issues, "passed": errors == 0}


# ---------------------------------------------------------------- build

_PRIVATE_RES_RE = re.compile(
    r"error:\s*resource\s+android:(color|drawable|dimen|string|bool|integer|style|attr)/(\w+)\s+"
    r"(?:is private|not found)")
# file:line: error: invalid color.   /   path.xml: error: file failed to compile
_INVALID_COLOR_RE = re.compile(
    r"([\w.\\/-]+\.xml):(?:\d+:\s*)?error:\s*invalid color", re.I)
_FAILED_LINK_RE = re.compile(
    r"([\w.\\/-]+\.xml):\s*error:\s*(?:file failed to compile|failed linking)", re.I)
# malformed hex with junk suffix: #FFFFFFFF_inverse, #FF6200EE_dark_60_percent_opacity
_BAD_HEX_RE = re.compile(r"#([0-9a-fA-F]{3,8})_[A-Za-z0-9_]+")
_VALID_COLOR_RE = re.compile(
    r"^(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{4}|#[0-9a-fA-F]{6}|#[0-9a-fA-F]{8}"
    r"|@\+?[\w./]+|\?[\w./:]+)$")
_COLOR_TAG_RE = re.compile(r"(<color\b[^>]*>)([^<]*)(</color>)", re.S)


def _fallback_hex(kind, name):
    """Safe stand-in value for a private/missing framework resource."""
    if kind != "color":
        return None
    n = (name or "").lower()
    if "foreground" in n:
        return "#FFFFFFFF"
    if "background" in n and "dark" in n:
        return "#FF000000"
    if "background" in n or "light" in n:
        return "#FFFFFFFF"
    if "error" in n:
        return "#FFB00020"
    if "primary" in n or "accent" in n:
        return "#FF6200EE"
    if "grey" in n or "gray" in n:
        return "#FF9E9E9E"
    return "#FF757575"


def _norm_hex(token):
    """Normalize '#FF6200EE_light' / '#FFF_' style junk to a valid #AARRGGBB."""
    m = _BAD_HEX_RE.match(token.strip())
    if m:
        h = m.group(1)
    else:
        h = token.strip().lstrip("#")
        h = "".join(ch for ch in h if ch in "0123456789abcdefABCDEF")
    if len(h) == 3:
        h = "FF" + "".join(ch * 2 for ch in h)
    elif len(h) == 4:
        h = "".join(ch * 2 for ch in h)
    elif len(h) == 6:
        h = "FF" + h
    elif len(h) != 8:
        return None
    return "#" + h.upper()


def _sanitize_color_text(text, color_name=""):
    """Fix every malformed color value inside one XML file:
    1) strip junk suffixes after hex (#FFFFFFFF_inverse -> #FFFFFFFF)
    2) validate each <color> value; invalid -> salvaged hex or fallback."""
    def _bad_hex_sub(m):
        ok = _norm_hex(m.group(0))
        return ok or "#FF757575"

    text = _BAD_HEX_RE.sub(_bad_hex_sub, text)

    def _fix_tag(m):
        open_tag, val, close_tag = m.group(1), m.group(2).strip(), m.group(3)
        if not val or _VALID_COLOR_RE.match(val):
            return m.group(0)
        salvaged = _norm_hex(val)
        if not salvaged:
            salvaged = _fallback_hex("color", color_name or "value") or "#FF757575"
        return f"{open_tag}{salvaged}{close_tag}"

    return _COLOR_TAG_RE.sub(_fix_tag, text)


def _rel_res_path(s):
    """Extract a project-relative path from an apktool error path."""
    s = (s or "").replace("\\", "/")
    for marker in ("/res/", "/smali/", "/assets/", "/lib/", "/original/"):
        i = s.find(marker)
        if i != -1:
            return s[i + 1:]
    if s.endswith("AndroidManifest.xml"):
        return "AndroidManifest.xml"
    if s.endswith("apktool.yml"):
        return "apktool.yml"
    return None


def _read_xml(p):
    try:
        with open(p, "r", encoding="utf-8", errors="strict") as f:
            return f.read()
    except (UnicodeDecodeError, OSError):
        return None


def _write_xml(p, c):
    try:
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(c)
        return True
    except OSError:
        return False


def repair_res_errors(root, log_text):
    """Auto-fix build errors in ONE comprehensive pass:
    - private/missing @android framework refs (boundary-safe: never leaves
      '_inverse' style residue behind like naive str.replace did)
    - malformed color values (#FFFFFFFF_inverse etc.) anywhere in touched files
    - whole-file sanitize for every file the log blames, so one round fixes
      ALL ~80 bad entries instead of only the first lines aapt reported.
    Returns list of changed project-relative paths."""
    log = log_text or ""
    res_dir = os.path.join(root, "res")
    if not os.path.isdir(res_dir):
        return []
    changed = set()

    # ---- pass 1: collect logged private/missing refs -> replace everywhere (boundary-safe)
    names = {}  # name -> kind
    for kind, name in _PRIVATE_RES_RE.findall(log):
        names.setdefault(name, kind)

    # ---- pass 2: files blamed by the log -> sanitize entirely
    blamed = set()
    for rx in (_INVALID_COLOR_RE, _FAILED_LINK_RE, _PRIVATE_RES_RE):
        for m in rx.finditer(log):
            rel = _rel_res_path(m.group(1) if m.lastindex and m.lastindex >= 1 else m.group(0))
            if rel:
                blamed.add(rel)
    # private errors often print path:line: before 'error:' — grab those too
    for m in re.finditer(r"([\w.\\/-]+\.xml):\d+:\s*error:", log):
        rel = _rel_res_path(m.group(1))
        if rel:
            blamed.add(rel)
    # android:defaultLocale not found (older framework) -> blame locale config
    if "defaultLocale" in log:
        for r, _d, files in os.walk(res_dir):
            for fn in files:
                if "locale_config" in fn or fn == "_generated_res_locale_config.xml":
                    rel = os.path.relpath(os.path.join(r, fn),
                                          root).replace(os.sep, "/")
                    blamed.add(rel)
        # also catch any file explicitly named next to defaultLocale errors
        for m in re.finditer(r"([\w.\\/-]+\.xml):\d+:\s*error:[^\n]*defaultLocale",
                             log):
            rel = _rel_res_path(m.group(1))
            if rel:
                blamed.add(rel)

    def _sanitize_file(p, rel, full):
        c = _read_xml(p)
        if c is None:
            return
        orig = c
        if full:
            # android:defaultLocale needs compileSdk 34+ — strip it so the
            # resource table links on older cached frameworks
            if "defaultLocale" in c:
                c = re.sub(r'\s+android:defaultLocale="[^"]*"', "", c)
            # full sanitize: every @android:<kind>/<name> -> fallback + colors
            def _ref_sub(m):
                kind, nm = m.group(1), m.group(2)
                return _fallback_hex(kind, nm) or m.group(0)
            c = re.sub(r"@android:(color|drawable|dimen|string|bool|integer|style|attr)/(\w+)",
                       _ref_sub, c)
            c = _sanitize_color_text(c)
        else:
            for nm, kind in names.items():
                hexv = _fallback_hex(kind, nm)
                if not hexv:
                    continue
                # boundary-safe: never match a LONGER name that starts with nm
                c = re.sub(rf"@android:{kind}/{re.escape(nm)}(?![A-Za-z0-9_])",
                           hexv, c)
            if "#_" in c or _BAD_HEX_RE.search(c):
                c = _sanitize_color_text(c)
        if c != orig and _write_xml(p, c):
            changed.add(rel)

    for r, _d, files in os.walk(res_dir):
        for fn in files:
            if not fn.endswith(".xml"):
                continue
            p = os.path.join(r, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            full = rel in blamed
            if not full and not names:
                continue
            _sanitize_file(p, rel, full)

    return sorted(changed)


# backward-compatible alias
repair_private_resources = repair_res_errors


def _trim_build_error(out, limit=2500):
    """Keep the useful error lines out of huge apktool stack traces."""
    lines = (out or "").splitlines()
    keep = [l for l in lines if re.search(r"error:|exception|failed|not found|private",
                                          l, re.I)]
    if len(keep) < 4:
        keep = lines[-15:]
    txt = "\n".join(keep[-15:])
    return txt[:limit]


STUDIO_KEYSTORE = os.path.join(util.TOOLS_DIR, "reverse-apk-studio.keystore")
STUDIO_ALIAS = "reverse-apk-studio"
STUDIO_STOREPASS = "reverseap-studio-2026"


def _studio_sign_args():
    """Args for uber-apk-signer using the STABLE studio certificate, so every
    rebuild is signed with the SAME identity (install-over works, and apps
    aren't flagged as random/debug-signed). Falls back to the debug key."""
    try:
        cfg = settings_store.load().get("signing") or {}
    except Exception:
        cfg = {}
    if cfg.get("mode", "studio") == "debug":
        return [], "debug key"
    if os.path.isfile(STUDIO_KEYSTORE):
        return (["--ks", STUDIO_KEYSTORE,
                 "--ksAlias", cfg.get("alias") or STUDIO_ALIAS,
                 "--ksPass", cfg.get("storepass") or STUDIO_STOREPASS,
                 "--ksKeyPass", cfg.get("keypass") or STUDIO_STOREPASS],
                "Reverse APK Studio (stable key)")
    return [], "debug key"


def signing_info():
    """What the UI shows in Settings → Build."""
    args, label = _studio_sign_args()
    if args:
        return {"mode": "studio", "label": "Reverse APK Studio (stable)",
                "detail": "Signed by: Reverse APK Studio (stable) — same "
                          "certificate on every rebuild"}
    return {"mode": "debug", "label": "Android Debug",
            "detail": "Signed by: Android Debug (studio keystore missing)"}


def build(root, sign=True, on_line=None):
    on_line = on_line or (lambda s: None)
    out_dir = os.path.join(util.LOGS_DIR, "build")
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_out = os.path.join(out_dir, f"{os.path.basename(root)}_{stamp}.apk")
    with _ops_lock:
        out = ""
        rc = 1
        repaired_total = []
        for round_i in range(4):
            tag = "" if round_i == 0 else f" (auto-repair round {round_i})"
            activity.activity(f"Building APK with apktool ...{tag}", "info")
            rc, out = _run_apktool(["b", root, "-o", raw_out], on_line, timeout=900)
            if rc == 0 and os.path.isfile(raw_out):
                break
            repaired = repair_res_errors(root, out)
            if not repaired or round_i == 3:
                raise ApiError(f"Build failed (rc={rc}):\n{_trim_build_error(out)}", 500)
            repaired_total.extend(repaired)
            activity.activity(
                f"🔧 Auto-repaired {len(repaired)} file(s): private framework refs + "
                f"invalid colors → safe values. Retrying build…", "ok")
            on_line(f"[auto-fix] repaired: {', '.join(repaired[:6])}")
            # drop stale intermediates so aapt2 recompiles the fixed XMLs
            shutil.rmtree(os.path.join(root, "build"), ignore_errors=True)
            if os.path.isfile(raw_out):
                try:
                    os.remove(raw_out)
                except OSError:
                    pass
        else:
            raise ApiError(f"Build failed after auto-repair:\n{_trim_build_error(out)}", 500)
        result = {"apk": raw_out, "signed": False, "log": out,
                  "repaired": repaired_total}
        if sign:
            if not os.path.exists(util.SIGNER_JAR):
                on_line("[sign] uber-apk-signer.jar missing — skipping signature")
                activity.activity("Signer jar missing — built but NOT signed", "warn")
            else:
                ks_args, ks_label = _studio_sign_args()
                activity.activity(f"Signing APK ({ks_label}) ...", "info")
                sign_dir = os.path.join(out_dir, f"signed_{stamp}")
                os.makedirs(sign_dir, exist_ok=True)
                rc2, out2 = util.run_cmd(
                    ["java", "-jar", util.SIGNER_JAR, "-a", raw_out, "-o", sign_dir]
                    + ks_args,
                    timeout=300, on_line=on_line)
                signed = None
                if os.path.isdir(sign_dir):
                    apks = [os.path.join(sign_dir, f) for f in os.listdir(sign_dir)
                            if f.endswith(".apk") and "idsig" not in f]
                    apks.sort(key=os.path.getmtime, reverse=True)
                    if apks:
                        signed = apks[0]
                if signed:
                    result["apk"] = signed
                    result["signed"] = True
                    activity.activity(f"Build OK, signed: {os.path.basename(signed)}", "ok")
                else:
                    activity.activity(f"Sign failed (rc={rc2}) — using unsigned APK", "warn")
        util.dump_json(os.path.join(root, ".agent_last_build.json"),
                       {"apk": result["apk"], "signed": result["signed"],
                        "at": datetime.datetime.now().isoformat(timespec="seconds")})
        return result


def last_build(root):
    return util.load_json(os.path.join(root, ".agent_last_build.json"), None)
