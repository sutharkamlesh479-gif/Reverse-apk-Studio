"""Flask application: REST API + SSE live event stream + static frontend."""
import json
import os
import queue
import re
import threading
import time
import traceback

from flask import (Flask, Response, abort, jsonify, request,
                   send_file, send_from_directory)

from . import (activity, agent as agent_mod, apk_ops, phone, preflight,
               settings_store, util)
from .util import ApiError

app = Flask(__name__, static_folder=None)
app.config["JSON_AS_ASCII"] = False

_agent_state = {"run": None}
_agent_lock = threading.Lock()

ALLOWED_DOWNLOAD_EXTS = {".apk", ".txt", ".log", ".xml", ".smali", ".yml", ".json",
                         ".png", ".jpg", ".jpeg", ".webp", ".gif", ".md", ".version"}


# ------------------------------------------------------------ error handling

@app.errorhandler(ApiError)
def handle_api_error(e):
    payload = {"ok": False, "error": e.message}
    payload.update(e.extra or {})
    return jsonify(payload), e.status


@app.errorhandler(404)
def handle_404(e):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "Not found"}), 404
    return send_from_directory(util.WEB_DIR, "index.html")


@app.errorhandler(Exception)
def handle_unexpected(e):
    if request.path.startswith("/api/"):
        traceback.print_exc()
        return jsonify({"ok": False, "error": f"{type(e).__name__}: {e}"}), 500
    raise e


def _json():
    data = request.get_json(silent=True) or {}
    return data


# ------------------------------------------------------------ frontend + SSE

@app.get("/")
def index():
    return send_from_directory(util.WEB_DIR, "index.html")


@app.get("/web/<path:fname>")
def web_static(fname):
    return send_from_directory(util.WEB_DIR, fname)


@app.get("/api/health")
def health():
    return jsonify(util.ok(status="up"))


@app.get("/api/events")
def events():
    """SSE stream: activity feed + agent tokens + tool events (live, no polling)."""
    q, snapshot = activity.subscribe()

    def gen():
        try:
            for ev in snapshot[-60:]:
                yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
            while True:
                try:
                    ev = q.get(timeout=25)
                    yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
                except queue.Empty:
                    yield ": keep-alive\n\n"
        except GeneratorExit:
            pass
        finally:
            activity.unsubscribe(q)

    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                             "Connection": "keep-alive"})


# ------------------------------------------------------------ preflight

@app.get("/api/preflight")
def api_preflight():
    fast = request.args.get("fast") == "1"
    return jsonify(util.ok(checks=preflight.run_checks(fast=fast)))


@app.post("/api/preflight/fix")
def api_preflight_fix():
    res = preflight.auto_fix()
    return jsonify(util.ok(**res))


# ------------------------------------------------------------ projects / apk

@app.get("/api/projects")
def api_projects():
    return jsonify(util.ok(projects=apk_ops.list_projects()))


@app.post("/api/upload")
def api_upload():
    f = request.files.get("file")
    if not f or not f.filename:
        raise ApiError("No file provided", 400)
    name = os.path.basename(f.filename)
    if not name.lower().endswith(".apk"):
        raise ApiError("Please provide an .apk file", 400)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    util.ensure_dirs()
    dest = os.path.join(util.UPLOADS_DIR, safe)
    f.save(dest)
    activity.activity(f"APK received: {safe} ({util.human_size(os.path.getsize(dest))})", "ok")
    return jsonify(util.ok(path=dest, name=safe, size=os.path.getsize(dest)))


@app.post("/api/open_path")
def api_open_path():
    """Open an APK from an absolute path on this machine (file selector for power users)."""
    data = _json()
    path = os.path.expanduser(str(data.get("path", "")).strip().strip('"').strip("'"))
    if not path or not os.path.isfile(path):
        raise ApiError("File not found: " + path, 404)
    if not path.lower().endswith(".apk"):
        raise ApiError("Path is not an .apk file", 400)
    activity.activity(f"APK selected from disk: {path}", "info")
    return jsonify(util.ok(path=path, name=os.path.basename(path),
                           size=os.path.getsize(path)))


@app.post("/api/decompile")
def api_decompile():
    data = _json()
    apk_path = data.get("apk_path") or ""
    if not os.path.isfile(apk_path):
        raise ApiError("apk_path not found", 404)
    lines = []

    def on_line(s):
        lines.append(s)
        activity.activity(s, "info")

    project = apk_ops.decompile(apk_path, data.get("name"), on_line)
    info = apk_ops.app_info(apk_ops.project_root(project))
    return jsonify(util.ok(project=project, info=info, log=lines[-40:]))


@app.get("/api/project")
def api_project():
    name = request.args.get("name", "")
    root = apk_ops.project_root(name)
    info = apk_ops.app_info(root)
    return jsonify(util.ok(project=name, info=info,
                           last_build=apk_ops.last_build(root)))


@app.get("/api/tree")
def api_tree():
    name = request.args.get("name", "")
    path = request.args.get("path", "")
    root = apk_ops.project_root(name)
    return jsonify(util.ok(items=apk_ops.tree(root, path)))


@app.get("/api/file")
def api_file():
    name = request.args.get("name", "")
    path = request.args.get("path", "")
    root = apk_ops.project_root(name)
    offset = int(request.args.get("offset", 1))
    limit = int(request.args.get("limit", 5000))
    return jsonify(util.ok(file=apk_ops.read_file(root, path, offset, limit)))


@app.post("/api/file")
def api_save_file():
    data = _json()
    root = apk_ops.project_root(data.get("name", ""))
    res = apk_ops.write_file(root, data.get("path", ""), data.get("content", ""))
    return jsonify(util.ok(**res))


@app.get("/api/icon")
def api_icon():
    name = request.args.get("name", "")
    path = request.args.get("path", "")
    root = apk_ops.project_root(name)
    full = util.safe_join(root, path)
    if not os.path.isfile(full):
        abort(404)
    return send_file(full, conditional=True)


@app.get("/api/appinfo")
def api_appinfo():
    name = request.args.get("name", "")
    root = apk_ops.project_root(name)
    return jsonify(util.ok(info=apk_ops.app_info(root)))


@app.post("/api/appinfo/edit")
def api_appinfo_edit():
    data = _json()
    root = apk_ops.project_root(data.get("name", ""))
    res = apk_ops.edit_app_info(root, data.get("field", ""), data.get("value", ""))
    info = apk_ops.app_info(root)
    return jsonify(util.ok(result=res, info=info))


@app.post("/api/check")
def api_check():
    data = _json()
    root = apk_ops.project_root(data.get("name", ""))
    return jsonify(util.ok(**apk_ops.check_app(root)))


@app.post("/api/build")
def api_build():
    data = _json()
    root = apk_ops.project_root(data.get("name", ""))
    sign = bool(data.get("sign", True))
    lines = []

    def on_line(s):
        if s.strip().startswith("at ") or "SourceFile" in s:
            return
        lines.append(s)
        activity.activity(s, "info")

    res = apk_ops.build(root, sign=sign, on_line=on_line)
    activity.emit({"type": "build_result", "apk": res["apk"], "signed": res["signed"]})
    return jsonify(util.ok(apk=res["apk"], signed=res["signed"], log=lines[-40:]))


@app.get("/api/download")
def api_download():
    """Download a built APK or a project file. Path must live under data/."""
    kind = request.args.get("kind", "file")
    data_root = os.path.normpath(util.DATA_DIR)
    if kind == "apk":
        path = request.args.get("path", "")
        full = os.path.normpath(path)
        if not full.startswith(data_root + os.sep) or not full.lower().endswith(".apk"):
            raise ApiError("Invalid download path", 400)
        if not os.path.isfile(full):
            raise ApiError("File not found", 404)
        return send_file(full, as_attachment=True, download_name=os.path.basename(full))
    # project file
    name = request.args.get("name", "")
    rel = request.args.get("path", "")
    root = apk_ops.project_root(name)
    full = util.safe_join(root, rel)
    if not os.path.isfile(full):
        raise ApiError("File not found", 404)
    ext = os.path.splitext(full)[1].lower()
    if ext not in ALLOWED_DOWNLOAD_EXTS and os.path.getsize(full) > 5 * 1024 * 1024:
        raise ApiError("File type not downloadable from browser", 400)
    return send_file(full, as_attachment=True, download_name=os.path.basename(full))


# ------------------------------------------------------------ settings

@app.get("/api/settings")
def api_settings_get():
    s = settings_store.load()
    # never echo keys back in full — mask them
    s2 = json.loads(json.dumps(s))
    for p in s2.get("providers", []):
        k = p.get("api_key") or ""
        if k:
            p["api_key_set"] = True
            p["api_key"] = ""
            p["api_key_masked"] = (k[:8] + "…" + k[-4:]) if len(k) > 14 else "••••"
        else:
            p["api_key_set"] = False
    # strip signing passwords from the echo — only display info goes out
    if isinstance(s2.get("signing"), dict):
        s2["signing"] = {k: v for k, v in s2["signing"].items()
                         if k not in ("storepass", "keypass")}
    return jsonify(util.ok(settings=s2, signing=apk_ops.signing_info()))


@app.post("/api/settings")
def api_settings_set():
    data = _json()
    current = settings_store.load()
    incoming = data.get("settings", data)
    if isinstance(incoming, dict) and isinstance(incoming.get("providers"), list):
        for p in incoming["providers"]:
            pid = p.get("id")
            if p.get("api_key") in ("", None) and pid:
                for cp in current.get("providers", []):
                    if cp.get("id") == pid and cp.get("api_key"):
                        p["api_key"] = cp["api_key"]  # empty input = keep existing key
    saved = settings_store.save(incoming)
    activity.activity("Settings saved", "ok")
    return jsonify(util.ok(settings=saved))


@app.post("/api/settings/test")
def api_settings_test():
    from .providers import test_provider
    data = _json()
    cfg = data.get("provider", {})
    if not cfg:
        raise ApiError("No provider given", 400)
    ok_, msg = test_provider(cfg)
    return jsonify(util.ok(success=ok_, message=msg))


# ------------------------------------------------------------ agent

def _get_agent(project):
    with _agent_lock:
        run = _agent_state["run"]
        if run is None or run.project != project:
            run = agent_mod.AgentRun(project, on_event=activity.emit)
            _agent_state["run"] = run
        return run


@app.get("/api/agent/status")
def api_agent_status():
    run = _agent_state["run"]
    return jsonify(util.ok(busy=bool(run and run.busy),
                           project=run.project if run else None))


@app.post("/api/agent/stop")
def api_agent_stop():
    run = _agent_state["run"]
    if run:
        run.stop()
    return jsonify(util.ok(stopped=bool(run)))


@app.get("/api/phone/status")
def api_phone_status():
    return jsonify(phone.status())


@app.get("/api/phone/packages")
def api_phone_packages():
    return jsonify(phone.packages(request.args.get("q", "")))


@app.post("/api/phone/pull")
def api_phone_pull():
    """Pull an APK from the connected phone into data/uploads/."""
    data = _json()
    pkg = str(data.get("package", "")).strip()
    res = phone.pull(pkg)
    if res.get("error"):
        raise ApiError(res["error"], 400)
    activity.activity(
        f"Pulled {pkg} from phone ({res['bytes'] // 1048576} MB)", "ok")
    return jsonify(util.ok(apk_path=res["apk"], bytes=res["bytes"],
                           package=pkg))


@app.post("/api/agent/message")
def api_agent_message():
    data = _json()
    project = data.get("name", "")
    text = str(data.get("message", "")).strip()
    if not text:
        raise ApiError("Empty message", 400)
    apk_ops.project_root(project)  # validates project exists
    history = data.get("history") or []
    run = _get_agent(project)
    run.start(text, history)
    return jsonify(util.ok(started=True))


def create_app():
    util.ensure_dirs()
    settings_store.load()
    return app
