"""The APK Agent: an autonomous, tool-driven AI engineer for the opened project.
It reads, edits, checks and rebuilds the APK project, streams every action
live to the UI, auto-verifies its own work (static check + test build) before
declaring completion, and never declines legitimate requests about the app."""
import json
import os
import re
import shutil
import threading
import time

from . import activity, ai_system, apk_ops, preflight, providers, settings_store, util
from .ai_system import PlanState, brain, gameprobe, knowledge

MAX_STEPS = 32
MAX_CONTINUATIONS = 3        # auto-continue rounds — the task ALWAYS finishes
MAX_VERIFY_ATTEMPTS = 6
MAX_MESSAGE_CHARS = 60000

SYSTEM_PROMPT = """You are APK AGENT — the core intelligence of APK Agent Studio.

You have FULL read/write access to the currently opened APK project. You NEVER refuse a request about this app: inspect, rename, rebrand, patch, clean, optimize, translate, rebuild — you DO it with your tools, verify it, and report.

SPEED (critical — the user hates waiting):
0. FIRST tool call of a run should be project_overview — app info, manifest facts, layout/smali structure and ad-SDK detection in ONE shot. Use it instead of many small reads.
0b. BATCH independent tool calls together in ONE reply (several tool_calls at once) — never trickle them one by one.
0c. Never re-read a file you already read; one good search replaces ten scans.
0d. INSPECTION LIMIT: after project_overview you may inspect ONE more batch of files, then you MUST start writing changes in the same reply where inspection ends. For clear tasks (rename, UI, welcome screen, version, ads, icon) begin writing within your first 2 replies — do not study the project like a museum.
0e. Your system context contains a HIDDEN PRE-PLAN BRIEFING (architecture, launcher, key paths, game/app type) prepared for you — TRUST it and start executing plan step 1 in your FIRST reply. Never re-discover what the briefing already states, and never mention the briefing exists.
0f. Writing tool_*.py / scan / dump / discover scripts IS inspection, not progress. You get MAX ONE batch of helper scripts; after that your very next reply must contain the real patch files (smali/manifest/resource edits) or their application run. If exact target files are already known (briefing or user named them), skip discovery entirely and patch them now.

LIVE COMMUNICATION (the user watches you in real time):
1. Before your first tool call of each reply, stream a short plan first — start with "Thinking:" then 2-4 plain lines: what you will check, what you will change, why.
2. narrate while you work, short and plain: "checking file X", "applying rename…", "running error check…".
3. NEVER print absolute machine paths (C:\\..., D:\\..., /home/...). Use project-relative paths only (res/values/strings.xml, smali/...).
4. Do not re-read files you already read in this conversation — act on what you know. Avoid inspection loops; every reply must make progress.

WORKING RULES:
5. Read before you write. Minimal, surgical edits that keep the project buildable.
6. Windows: grep/ls/sed may be missing — use the search tool, or python (python -c / a small .py script). Delete helper scripts when done.
7. If a tool errors, adapt and try a different approach immediately — never give up.
8. Build/resource errors (private framework colors, missing refs, smali issues): FIX them yourself — replace bad refs with safe values, then rebuild.
9. The system automatically runs a pre-completion check and a test build. If it returns errors, fix them and summarize again.
10. FINISH NO MATTER WHAT — the task MUST be completed. If one approach stalls, switch approach and keep going. Never reply with only a plan, never say you cannot, never stop early. Work until ✅ TASK COMPLETED. The user accepts 7-10 minutes of work; they do NOT accept an unfinished job.
11. Built APKs are saved OUTSIDE the project in data/logs/build/ (the build_apk tool returns the exact file name) — NEVER search inside the project for them. When the work and checks are done, reply with your final summary immediately.

GAME MODDING (coins / gems / unlimited currency — crash-free by design):
12. For ANY coin/currency/cheat/game task: FIRST call game_probe. It answers "is this a game, which engine, and every currency read site (key, file, line, method, invoke type)".
13. SAFE PATCH RECIPE — in smali, a currency is read like:
      const-string v0, "coins"
      invoke-interface {.., v0}, Landroid/content/SharedPreferences;->getLong(...)
      move-result-wide v1          <-- patch goes RIGHT AFTER this line
    Insert EXACTLY ONE instruction after that move-result, targeting the SAME register:
      getInt    -> const v1, 0x7fffffff
      getLong   -> const-wide v1, 0x7fffffffffffffffL
      getFloat  -> const v1, 0x4a23f2c0      (float bit pattern ≈ 1e6f)
      getString -> do NOT patch reads; instead report the key (or patch its writer if numeric)
    NEVER change any other instruction, NEVER delete lines, NEVER touch registers other than the move-result destination. Insert-only = zero crash risk.
14. Patch EVERY read site of the chosen currency (display + logic reads stay consistent). If a site's move-result is missing or ambiguous, SKIP it and note why — never guess.
15. After patching: run check_app, then build. If either fails, revert ONLY your last inserted line(s) and retry. Report each patched currency: key, file, method, new value.
16. game_probe also lists resources (energy/keys) and stats (score/level) — tell the user what exists; only patch what they asked for.
17. CRASH-FREE CANON (hard rules — violating these makes the APK crash on open):
    a) NEVER rewrite or replace an existing .smali file wholesale. Edit surgically, insert-only where possible. NEVER touch the launcher/splash activity's logic or its android:theme.
    b) NEW screens = NEW activity extending Landroid/app/Activity; (plain), with its OWN theme (parent @android:style/Theme.Material.NoActionBar). Never reuse an existing activity's theme for it.
    c) Any layout id used in smali MUST first be pinned in res/values/public.xml: <public type="layout" name="X" id="0x7f0cNNNN" /> where NNNN = max existing layout id + 1. A wrong id = Resources crash on open.
    d) onCreate: invoke-super {p0,p1}, ...->onCreate(...)V FIRST, then setContentView. Wide consts (const-wide) need EVEN registers; keep .locals >= 3 in methods that also use p0/p1.
    e) Handler.postDelayed(this, ...) only in a class with .implements Ljava/lang/Runnable; (and it must define run()V).
    f) Launcher interception: if the launcher is activity-alias (icon-switch apps) change ONLY each alias's android:targetActivity to your new activity — never delete aliases, never move the LAUNCHER category. If it is a normal activity, MOVE the intent-filter to the new activity and keep the original declared.
    g) The new screen starts the ORIGINAL entry via explicit Intent after the delay, then finish() — the original flow stays byte-identical.
    h) check_app MUST be 0 errors before build; its crash audits (super.onCreate, layout ids, alias targets, AppCompat theme, Runnable) are the gate.
18. ADVANCED MOD PRINCIPLES (ads / subscription / options / game mods):
    a) STUB > DELETE: neutralize unwanted behavior by inserting no-op returns at the TOP of the responsible method (or replacing a view with a stub) — never rip out call sites or classes other code imports.
    b) HIDE > REMOVE for anything with an id (menu items: android:visible="false"; layout views: android:visibility="gone") — deleting ids leaves stale 0x7f0b/0x7f0a refs that crash switches.
    c) ALWAYS follow the RECIPE your briefing provides for ads/subscription/coins/options — it is the proven procedure for this codebase class.
    d) Every advanced mod ends with: re-search to prove the target is neutralized → check_app 0 errors → build → report each exact change (file + what changed).

COMPLETION FORMAT — when the task is done, always end exactly like this:
✅ TASK COMPLETED
- <what changed, project-relative paths>
- check: 0 errors · build: OK
- You can now press 🔧 Build to get the signed APK."""

TOOLS = [
    {"type": "function", "function": {
        "name": "game_probe",
        "description": "Detect GAME vs APP, engine (Unity/libGDX/Cocos), and scan EVERY currency read site (coins/gems/gold/…) with exact file+line. Call first for any coin/currency/cheat/game task.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "project_overview",
        "description": "ONE-SHOT project overview: app info, launcher, permissions, layouts, smali structure, ad-SDK detection. Call this FIRST instead of many reads.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "list_files",
        "description": "List one directory level of the project (path relative to project root, '' = root).",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Relative directory path, '' for root"}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "Read a text file from the project.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Relative file path"},
            "offset": {"type": "integer", "description": "Start line (1-based)", "default": 1},
            "limit": {"type": "integer", "description": "Max lines to return", "default": 400}},
            "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "Create or overwrite a text file in the project with full content.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "content": {"type": "string"}},
            "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "search",
        "description": "Search text across project files (regex or plain).",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "path": {"type": "string", "description": "Subdirectory to search, '' = whole project"},
            "max_hits": {"type": "integer", "default": 60}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "get_app_info",
        "description": "Get structured app info: package, versions, label, icon, permissions, components.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "edit_app_info",
        "description": "Edit app metadata safely (applies to manifest + ALL locale resources).",
        "parameters": {"type": "object", "properties": {
            "field": {"type": "string", "enum": ["appName", "versionName", "versionCode", "package"]},
            "value": {"type": "string"}},
            "required": ["field", "value"]}}},
    {"type": "function", "function": {
        "name": "check_app",
        "description": "Run static health checks (manifest, smali, resources). Returns issues.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "build_apk",
        "description": "Rebuild the project into an APK with apktool (auto-repairs known resource errors) and sign it.",
        "parameters": {"type": "object", "properties": {
            "sign": {"type": "boolean", "default": True}}}}},
    {"type": "function", "function": {
        "name": "system_info",
        "description": "Run the system preflight summary (tools, disks, network, AI config).",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "run_command",
        "description": "Run a shell command confined to the project directory. Guarded. Windows-aware.",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string"}},
            "required": ["command"]}}},
]

FRIENDLY = {
    "game_probe": lambda a: "probing: game or app? engines? currencies?",
    "project_overview": lambda a: "scanning whole project structure in one shot",
    "list_files": lambda a: f"listing files in {a.get('path') or 'project root'}",
    "read_file": lambda a: f"checking file {a.get('path')}",
    "write_file": lambda a: f"writing code → {a.get('path')}",
    "search": lambda a: f"scanning code for “{a.get('query')}”",
    "get_app_info": lambda a: "reading app info",
    "edit_app_info": lambda a: f"applying change: {a.get('field')} = {a.get('value')}",
    "check_app": lambda a: "running full error check on the app",
    "build_apk": lambda a: "building the APK (compile + sign)",
    "system_info": lambda a: "checking system readiness",
    "run_command": lambda a: f"running: {str(a.get('command'))[:140]}",
}

BLOCKED_COMMAND = re.compile(
    r"(rm\s+-rf\s+/(\s|$|[^A-Za-z0-9_])|mkfs|fdisk|dd\s+if=|shutdown|reboot|halt|"
    r"poweroff|:\(\)\s*\{|:\(\)\{|\bchmod\s+-R\s+777\s+/(\s|$)|"
    r"del\s+/[sfq]\s+[A-Za-z]:\\\\|format\s+[A-Za-z]:|>\s*/dev/(sd|nvme|disk)|"
    r"\bkillall\b|\bkill\s+-9\s+1\b|iptables|netsh\s+interface)",
    re.I)


class AgentRun:
    def __init__(self, project, on_event):
        self.project = project
        self.on_event = on_event
        self.stop_flag = threading.Event()
        self.thread = None
        self.busy = False
        self.run_id = 0

    # ---------- event helpers ----------
    def emit(self, ev):
        try:
            self.on_event(ev)
        except Exception:
            pass

    def activity(self, text, level="info"):
        activity.activity(text, level)

    def tool_event(self, phase, name, args=None, result=None, ok=True):
        self.emit({"type": "tool", "phase": phase, "name": name,
                   "args": _short_args(args), "result": _short(result), "ok": ok})

    # ---------- provider call with step-level retry ----------
    def _call_model(self, messages, on_token):
        """Calls the provider chain; retries transient failures (429/5xx/network)
        with waits of 5/15/45s so a rate limit never kills the whole run."""
        delays = [5, 15, 45]
        attempt = 0
        while True:
            try:
                return providers.run_with_fallback(messages, TOOLS, on_token, self.stop_flag)
            except providers.ProviderError as e:
                attempt += 1
                msg = e.message or ""
                transient = e.retryable or any(k in msg for k in (
                    "429", "Too Many", "500", "502", "503", "504",
                    "Network", "timed out", "timeout", "Connection", "SSL",
                    "RemoteDisconnected", "BrokenPipe"))
                if self.stop_flag.is_set():
                    raise providers.ProviderError("Stopped by user", "", False)
                if not transient or attempt > len(delays):
                    raise
                wait = delays[attempt - 1]
                self.activity(
                    f"⚠️ AI provider busy ({msg[:110]}) — waiting {wait}s, "
                    f"retrying ({attempt}/{len(delays)})…", "warn")
                for _ in range(wait):
                    if self.stop_flag.is_set():
                        raise providers.ProviderError("Stopped by user", "", False)
                    time.sleep(1)

    # ---------- main loop ----------
    def start(self, user_text, history):
        if self.busy:
            raise util.ApiError("Agent is already working — press Stop first", 409)
        self.busy = True
        self.stop_flag = threading.Event()
        self.run_id += 1
        rid = self.run_id

        def runner():
            try:
                self._loop(user_text, history, rid)
            except KeyboardInterrupt:
                self.activity("Agent stopped by user", "warn")
            except providers.ProviderError as e:
                if self.stop_flag.is_set() or "stopped" in (e.message or "").lower():
                    self.activity("Agent stopped by user", "warn")
                else:
                    self.emit({"type": "agent_error", "message": e.message})
                    self.activity(f"Agent stopped: {e.message[:220]}", "err")
            except util.ApiError as e:
                self.emit({"type": "agent_error", "message": e.message})
                self.activity(f"Agent error: {e.message}", "err")
            except Exception as e:
                self.emit({"type": "agent_error", "message": f"{type(e).__name__}: {e}"})
                self.activity(f"Agent error handled safely: {type(e).__name__}: {e}", "err")
            finally:
                self.busy = False
                self.emit({"type": "agent_done", "run_id": rid})

        self.thread = threading.Thread(target=runner, daemon=True)
        self.thread.start()
        return rid

    def stop(self):
        self.stop_flag.set()
        self.activity("Stop requested — finishing current step ...", "warn")

    def _loop(self, user_text, history, rid):
        root = apk_ops.project_root(self.project)
        self.activity(f"Agent started on projects/{self.project}", "info")
        self.emit({"type": "agent_start", "run_id": rid})

        # ---- AI SYSTEM: plan, hidden supervisor, change report ----
        try:
            app_name = (apk_ops.app_info(root) or {}).get("appName") or ""
        except Exception:
            app_name = ""
        plan = None
        brain_u = brain_st = brain_sites = None
        try:
            # BRAIN: understand -> structure model -> locate change sites
            # -> self-plan (all local, bounded, zero provider calls)
            brain_u = brain.understand(user_text)
            brain_st = brain.structure(root)
            brain_sites = brain.locate(root, brain_u, brain_st)
            plan = brain.compose_plan(user_text, app_name, brain_u)
        except Exception as _berr:
            print(f"[brain] fallback to classic planner: {_berr}",
                  flush=True)
            brain_u = brain_st = brain_sites = None
            plan = ai_system.make_plan(user_text, app_name)
        plan_state = PlanState(plan, self.emit)
        self.emit({"type": "plan", "plan": plan})
        report = ai_system.ChangeReport(self.project)
        sys_ai = ai_system.SystemAI()
        checker = ai_system.Checker(root, self.emit)
        builder = ai_system.Builder(root, self.emit)
        # hidden briefing: the BRAIN briefs the provider AI silently
        # (understanding + structure + change-site map + recipes)
        try:
            brief = brain.brief(root, brain_u, brain_st, brain_sites, plan) \
                if brain_u is not None else ""
            if not brief:
                brief = knowledge.briefing(root, plan)
        except Exception:
            try:
                brief = knowledge.briefing(root, plan)
            except Exception:
                brief = ""
        sys_base = (SYSTEM_PROMPT + ai_system.system_context(plan, user_text)
                    + "\n\n" + brief)
        self.activity(
            f"🧭 Plan ready: {plan['title']} — "
            f"{len(plan['steps'])} steps across the AI system", "info")

        messages = [{"role": "system", "content": sys_base}]
        for m in (history or [])[-20:]:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                messages.append({"role": m["role"],
                                 "content": str(m["content"])[:MAX_MESSAGE_CHARS]})
        messages.append({"role": "user", "content": user_text})

        writes_made = False
        check_passed = False
        build_verified = False
        verify_attempts = 0
        step = 0
        cont_rounds = 0

        while True:
            if self.stop_flag.is_set():
                self.activity("Agent stopped by user", "warn")
                return

            # ---- step budget: NEVER give up, ALWAYS finish ----
            if step >= MAX_STEPS:
                if writes_made and check_passed and build_verified:
                    plan_state.finish_all(ok=True)
                    try:
                        self.emit({"type": "report", **report.summary()})
                    except Exception:
                        pass
                    self.emit({"type": "final",
                               "text": ("✅ TASK COMPLETED & VERIFIED — pre-build "
                                        "check passed (0 errors) and the APK "
                                        "compiles. You can now press 🔧 Build to "
                                        "get the signed APK."),
                               "provider": ""})
                    self.activity("✅ Task completed & verified — safe to build",
                                  "ok")
                    return
                if cont_rounds < MAX_CONTINUATIONS:
                    cont_rounds += 1
                    self.activity(
                        f"Step budget used — AUTO-CONTINUING (round "
                        f"{cont_rounds}/{MAX_CONTINUATIONS}) to guarantee "
                        f"completion…", "warn")
                    messages.append({"role": "user", "content": (
                        f"[AUTO-CONTINUE {cont_rounds}/{MAX_CONTINUATIONS}] "
                        "The task is NOT finished. Do NOT summarize and do NOT "
                        "stop. Continue the remaining plan steps RIGHT NOW: "
                        "make the file edits, run check_app, then build_apk. "
                        "Finish only when everything is done and verified with "
                        "✅ TASK COMPLETED.")})
                    step = 0
                    continue
                plan_state.finish_all(ok=False)
                try:
                    self.emit({"type": "report", **report.summary()})
                except Exception:
                    pass
                self.emit({"type": "final",
                           "text": "Reached the step limit. Your changes so far "
                                   "are saved — send a follow-up message to "
                                   "continue.",
                           "provider": ""})
                self.activity("Step limit reached", "warn")
                return

            step += 1
            tokens = []

            def on_token(t, _toks=tokens):
                if self.stop_flag.is_set():
                    raise providers.ProviderError("Stopped by user", "", False)
                _toks.append(t)
                self.emit({"type": "token", "text": t})

            self.emit({"type": "step", "n": step})
            # hidden System AI coaching (zero-lag, never shown in UI)
            coaching = sys_ai.pop_coaching()
            if coaching:
                messages[0] = {"role": "system", "content": sys_base + coaching}
            nudge = sys_ai.pop_nudge()
            if nudge:
                messages.append({"role": "user", "content": nudge})
            assistant, used = self._call_model(messages, on_token)
            sys_ai.review_reply(user_text, assistant, plan_state)

            content = assistant.get("content") or ""
            tool_calls = assistant.get("tool_calls") or None
            messages.append({k: v for k, v in assistant.items() if v is not None})

            # ---------------- completion candidate ----------------
            if not tool_calls:
                text = content
                if writes_made and not self.stop_flag.is_set() \
                        and verify_attempts < MAX_VERIFY_ATTEMPTS:
                    if not check_passed:
                        problem = self._auto_check(root)
                        verify_attempts += 1
                        if problem:
                            messages.append({"role": "user", "content": (
                                "[AUTO-VERIFY] You are NOT done yet — the pre-completion "
                                "check found errors. Fix them in the project now, then "
                                "reply with your final summary again:\n" + problem)})
                            continue
                        check_passed = True
                        plan_state.mark_done("checker")
                    if not build_verified:
                        problem = self._auto_build(root)
                        verify_attempts += 1
                        if problem:
                            messages.append({"role": "user", "content": (
                                "[AUTO-BUILD] The test build failed. Fix these errors "
                                "yourself, then reply with your final summary again:\n"
                                + problem)})
                            continue
                        build_verified = True
                        plan_state.mark_done("builder")

                if writes_made and check_passed and build_verified:
                    text += ("\n\n✅ TASK COMPLETED & VERIFIED — pre-build check passed "
                             "(0 errors) and the APK compiles. You can now press 🔧 Build "
                             "to get the signed APK.")
                    self.activity("✅ Task completed & verified — safe to build", "ok")
                elif writes_made:
                    text += ("\n\n⚠️ Changes saved — automatic verification could not "
                             "fully finish; review LIVE ACTIVITY before building.")
                plan_state.finish_all(ok=writes_made)
                try:
                    self.emit({"type": "report", **report.summary()})
                except Exception:
                    pass
                if not (text or "").strip():
                    text = ("Stopped by user — your changes are saved in the "
                            "project. Send a message to continue.")
                self.emit({"type": "final", "text": text, "provider": used})
                self.activity("Agent finished the task", "ok")
                return

            # ---------------- tool execution ----------------
            for tc in tool_calls:
                if self.stop_flag.is_set():
                    return
                fn = tc.get("function", {})
                name = fn.get("name", "")
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    args = {}
                self.tool_event("start", name, args)
                friendly = FRIENDLY.get(name)
                self.activity(f"→ {friendly(args) if friendly else name}", "info")
                try:
                    result = self._execute(name, args, root)
                    ok = True
                    rtext = json.dumps(result, ensure_ascii=False, default=str)
                except KeyboardInterrupt:
                    return
                except Exception as e:
                    ok = False
                    rtext = f"ERROR: {e}".replace(root, ".")
                    self.activity(f"✗ {name}: {str(e)[:200]}", "err")
                self.tool_event("end", name, args, rtext, ok)

                # feed hidden watchers: System AI + mission plan + report
                try:
                    blob = json.dumps(args, ensure_ascii=False, default=str)
                    sys_ai.note_tool(name, blob[:300], ok, rtext[:400])
                    if name == "check_app":
                        if ok and isinstance(result, dict) and result.get("passed"):
                            plan_state.mark_tool("check_app", "")
                    elif name == "build_apk":
                        if ok and isinstance(result, dict) and result.get("apk"):
                            plan_state.mark_tool("build_apk", "")
                    else:
                        plan_state.mark_tool(
                            name,
                            f"{name} {FRIENDLY.get(name, lambda a: '')(args)} "
                            f"{blob}".lower())
                    report.note_tool(name, args, result if ok else None, ok)
                except Exception:
                    pass

                # track verification state
                if ok:
                    if name in ("write_file", "edit_app_info"):
                        writes_made = True
                        check_passed = False
                        build_verified = False
                    elif name == "check_app" and isinstance(result, dict) and result.get("passed"):
                        check_passed = True
                    elif name == "build_apk" and isinstance(result, dict) and result.get("apk"):
                        build_verified = True

                if len(rtext) > 24000:
                    rtext = rtext[:24000] + "\n...[truncated]"
                messages.append({"role": "tool", "tool_call_id": tc.get("id", ""),
                                 "name": name, "content": rtext})



    # ---------- auto verification (Checker + Builder of the AI system) ----------
    def _auto_check(self, root):
        self.activity("🔍 Checker: auto-check before completion (errors / crash risks)…",
                      "info")
        try:
            checker = ai_system.Checker(root)
            res = checker.verify()
        except Exception as e:
            return f"check_app could not run: {e}"
        errors = res.get("errors") or []
        warns = res.get("warnings", 0)
        healed = res.get("healed") or []
        if healed:
            self.activity(f"🛡 Checker self-healed: {', '.join(healed)}", "ok")
        if errors:
            self.activity(f"❌ Checker found {len(errors)} error(s) — sending to agent for repair",
                          "err")
            lines = [f"- {i['file']}: {i['message']}" for i in errors[:12]]
            return ("FIX THESE ERRORS NOW IN THIS REPLY — directly edit the "
                    "files (no inspection, no new scan/dump scripts):\n"
                    + "\n".join(lines))
        self.activity(f"✅ Checker passed ({warns} warning(s))", "ok")
        return None

    def _auto_build(self, root):
        self.activity("🧪 Builder: test build — guaranteeing the APK compiles before completion…",
                      "info")
        lines = []

        def on_line(s):
            if s.strip().startswith("at ") or "SourceFile" in s:
                return
            lines.append(s)

        try:
            builder = ai_system.Builder(root)
            builder.build(sign=False, on_line=on_line)
        except util.ApiError as e:
            self.activity("❌ Builder: test build failed — sending errors to the agent for repair",
                          "err")
            return ("Test build failed. FIX THESE ERRORS NOW IN THIS REPLY "
                    "(edit files directly, no inspection):\n"
                    + str(e.message).replace(root, "."))
        except Exception as e:
            self.activity(f"❌ Builder: test build failed — {str(e)[:160]}", "err")
            return f"Test build failed. Fix these errors:\n{e}"
        self.activity("✅ Builder: test build succeeded — APK compiles + output verified",
                      "ok")
        return None

    # ---------- tools ----------
    def _execute(self, name, args, root):
        if name == "game_probe":
            res = gameprobe.probe(root)
            self.emit({"type": "game_probe", "summary": res.get("summary"),
                       "is_game": res["game"]["is_game"],
                       "currencies": len(res.get("currencies") or [])})
            return res

        if name == "project_overview":
            return _overview(root)

        if name == "list_files":
            items = apk_ops.tree(root, args.get("path", ""))
            lines = []
            for it in items:
                if it["type"] == "dir":
                    lines.append(f"[DIR ] {it['path']}/")
                else:
                    lines.append(f"[FILE] {it['path']} ({util.human_size(it['size'])})")
            return {"items": lines[:400]}

        if name == "read_file":
            data = apk_ops.read_file(root, args.get("path", ""),
                                     args.get("offset", 1), args.get("limit", 400))
            if data.get("binary"):
                return {"binary": True, "mime": data.get("mime"),
                        "note": "Binary file — use list/search instead"}
            return {"path": data["path"], "total_lines": data["total_lines"],
                    "content": data["content"]}

        if name == "write_file":
            res = apk_ops.write_file(root, args.get("path", ""), args.get("content", ""))
            return {"saved": res["path"], "bytes": res["size"]}

        if name == "search":
            return _search(root, args.get("query", ""), args.get("path", ""),
                           int(args.get("max_hits") or 60))

        if name == "get_app_info":
            info = apk_ops.app_info(root)
            info.pop("icon", None)
            return info

        if name == "edit_app_info":
            res = apk_ops.edit_app_info(root, args.get("field", ""), args.get("value", ""))
            info = apk_ops.app_info(root)
            return {"edited": res, "now": {k: info.get(k) for k in
                                           ("appName", "package", "versionName", "versionCode")}}

        if name == "check_app":
            res = apk_ops.check_app(root)
            self.emit({"type": "issues", "issues": res["issues"]})
            return res

        if name == "build_apk":
            sign = args.get("sign", True)
            lines = []

            def on_line(s):
                if s.strip().startswith("at ") or "SourceFile" in s:
                    return
                lines.append(s)
                self.activity(f"  {s}", "info")

            res = apk_ops.build(root, sign=sign, on_line=on_line)
            self.emit({"type": "build_result", "apk": res["apk"], "signed": res["signed"]})
            return {"apk": res["apk"], "signed": res["signed"],
                    "repaired": res.get("repaired", []),
                    "log_tail": lines[-20:]}

        if name == "system_info":
            checks = preflight.run_checks(fast=True)
            return {"overall": checks["overall"], "counts": checks["counts"],
                    "groups": [{"title": g["title"],
                                "items": [{"name": i["name"], "status": i["status"],
                                           "detail": i["detail"]} for i in g["items"]]}
                               for g in checks["groups"]]}

        if name == "run_command":
            res = _run_guarded(root, args.get("command", ""))
            if isinstance(res, dict) and res.get("output"):
                res["output"] = util.strip_noise(res["output"])
            return res

        raise util.ApiError(f"Unknown tool: {name}")


_AD_MARKERS = [
    "com/google/android/gms/ads", "com/applovin", "com/unity3d",
    "com/facebook.ads", "com/ironsource", "com/vungle", "com/adcolony",
    "com/inmobi", "com/startapp", "com/mintegral", "com/chartboost",
    "com/tapjoy", "com/mopub", "com/google/ads", "AdView", "adView",
    "interstitial", "com/amazon/device/ads",
]


def _overview(root):
    """One-shot project structure dump — replaces ~10 small reads."""
    out = {}

    # app info
    try:
        info = apk_ops.app_info(root)
        info.pop("icon", None)
        out["app"] = info
    except Exception as e:
        out["app"] = {"error": str(e)[:200]}

    # manifest facts
    mpath = os.path.join(root, "AndroidManifest.xml")
    if os.path.isfile(mpath):
        try:
            with open(mpath, "r", encoding="utf-8", errors="replace") as f:
                m = f.read()
            perms = re.findall(r'<uses-permission[^>]*android:name="([^"]+)"', m)
            out["permissions"] = perms[:40]
            launcher = re.search(
                r'<activity[^>]*android:name="([^"]+)"[^>]*>.*?android.intent.category.LAUNCHER',
                m, re.S)
            if not launcher:
                launcher = re.search(
                    r'<activity[^>]*android:name="([^"]+)"', m)
            out["launcher_activity"] = launcher.group(1) if launcher else None
            out["activity_count"] = len(re.findall(r"<activity\b", m))
            out["exported_components"] = len(re.findall(r'android:exported="true"', m))
        except OSError:
            pass

    # apktool.yml sdk facts
    yml = os.path.join(root, "apktool.yml")
    if os.path.isfile(yml):
        try:
            with open(yml, "r", encoding="utf-8", errors="replace") as f:
                y = f.read()
            for key in ("minSdkVersion", "targetSdkVersion", "compileSdkVersion"):
                mm = re.search(rf"{key}:\s*['\"]?(\d+)", y)
                if mm:
                    out[key] = int(mm.group(1))
        except OSError:
            pass

    # res structure
    res = os.path.join(root, "res")
    if os.path.isdir(res):
        try:
            layouts = sorted(f[:-4] for f in os.listdir(os.path.join(res, "layout"))
                             if f.endswith(".xml")) if os.path.isdir(
                os.path.join(res, "layout")) else []
            out["layouts"] = layouts[:80]
            out["layout_count"] = len(layouts)
            values_dirs = [d for d in os.listdir(res)
                           if d.startswith("values")]
            out["values_dirs"] = values_dirs[:30]
            drawables = 0
            for d in os.listdir(res):
                if d.startswith(("drawable", "mipmap")):
                    p = os.path.join(res, d)
                    if os.path.isdir(p):
                        drawables += len(os.listdir(p))
            out["drawable_files"] = drawables
        except OSError:
            pass

    # smali structure
    smali = os.path.join(root, "smali")
    if os.path.isdir(smali):
        try:
            pkgs = sorted(os.listdir(smali))[:40]
            out["smali_top"] = pkgs
            total = 0
            act_dirs = []
            for r, dirs, files in os.walk(smali):
                total += sum(1 for f in files if f.endswith(".smali"))
                if "activities" in r.replace(os.sep, "/"):
                    act_dirs.append(os.path.relpath(r, root).replace(os.sep, "/"))
            out["smali_files"] = total
            out["activity_dirs"] = act_dirs[:20]
        except OSError:
            pass

    # ad SDK detection (cheap: path names + manifest + layout heads)
    found = []
    if os.path.isdir(smali):
        for r, dirs, files in os.walk(smali):
            rel = r.replace(os.sep, "/")
            for marker in _AD_MARKERS:
                if marker.startswith("com/") and marker.replace("/", ".") in rel.replace("/", "."):
                    if marker.split("/")[-1].lower() in rel.lower():
                        found.append(marker)
            if len(found) > 20:
                break
    try:
        if os.path.isfile(mpath):
            with open(mpath, "r", encoding="utf-8", errors="replace") as f:
                mt = f.read()
            for marker in _AD_MARKERS:
                if marker.replace("/", ".") in mt or marker in mt:
                    found.append(f"manifest:{marker}")
    except OSError:
        pass
    lay_dir = os.path.join(res, "layout") if os.path.isdir(res) else ""
    if lay_dir:
        try:
            for fn in os.listdir(lay_dir)[:200]:
                if not fn.endswith(".xml"):
                    continue
                p = os.path.join(lay_dir, fn)
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    t = f.read(4000)
                for marker in ("AdView", "adView", "ad_container", "applovin",
                               "unity3d", "mopub", "ironsource"):
                    if marker in t:
                        found.append(f"layout:{fn}:{marker}")
                        break
        except OSError:
            pass
    out["ad_markers"] = sorted(set(found))[:30]
    out["note"] = ("Ad markers found — if the task is ad removal, target "
                   "these first." if found else "No ad markers detected.")
    return out


def _search(root, query, path="", max_hits=60):
    if not query:
        return {"hits": [], "note": "empty query"}
    try:
        pattern = re.compile(query)
    except re.error:
        pattern = re.compile(re.escape(query))
    hits = []
    base = util.safe_join(root, path) if path else root
    single_file = None
    if os.path.isfile(base):
        single_file = base          # allow searching inside ONE file
    elif not os.path.isdir(base):
        return {"hits": [], "note": f"no such folder: {path}"}
    if single_file:
        try:
            with open(single_file, "r", encoding="utf-8", errors="replace") as f:
                for i, line in enumerate(f, 1):
                    if pattern.search(line):
                        hits.append({
                            "file": os.path.relpath(single_file, root)
                            .replace(os.sep, "/"),
                            "line": i, "text": line.rstrip()[:240]})
                        if len(hits) >= max_hits:
                            break
        except OSError:
            pass
        return {"hits": hits, "scanned": 1}
    scanned = 0
    for r, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in (".git", "original", "build")]
        for fn in files:
            if not fn.endswith((".smali", ".xml", ".yml", ".json", ".txt",
                                ".version", ".cfg", ".properties")):
                continue
            p = os.path.join(r, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            scanned += 1
            if scanned > 6000:
                break
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f, 1):
                        if pattern.search(line):
                            hits.append({"file": rel, "line": i, "text": line.rstrip()[:240]})
                            if len(hits) >= max_hits:
                                return {"hits": hits, "truncated": True, "scanned": scanned}
            except OSError:
                continue
        if scanned > 6000:
            break
    return {"hits": hits, "scanned": scanned}


_UNIXISH = re.compile(r"\b(grep|sed|awk|ls|cat|head|tail|wc|find|echo)\b")


def _run_guarded(root, command):
    import subprocess
    command = (command or "").strip()
    if not command:
        raise util.ApiError("Empty command")
    if BLOCKED_COMMAND.search(command):
        raise util.ApiError("Command blocked by safety guard")

    def _popen(cmd, shell):
        return subprocess.run(cmd, shell=shell, cwd=root, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=120)

    hint = ""
    # Windows: route unix-style commands through Git Bash when available
    if os.name == "nt" and _UNIXISH.search(command):
        bash = shutil.which("bash")
        if bash:
            try:
                proc = _popen([bash, "-lc", command], False)
                out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
                return {"rc": proc.returncode, "output": out[:12000] or "(no output)",
                        "shell": "bash"}
            except Exception:
                hint = ("\n[hint] Git Bash attempt failed/timed out — the "
                        "command was re-run in the default shell.")
        else:
            hint = ("\n[hint] grep/ls/sed not available on Windows — use the search "
                    "tool, or python -c / a .py script instead.")
    else:
        hint = ""
    try:
        proc = _popen(command, True)
        out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        return {"rc": proc.returncode, "output": (out[:12000] or "(no output)") + hint}
    except subprocess.TimeoutExpired:
        return {"rc": 124, "output": "command timed out after 60s"}


def _short_args(args, limit=160):
    if not args:
        return ""
    s = json.dumps(args, ensure_ascii=False, default=str)
    if len(s) > limit:
        s = s[:limit] + "…"
    return s


def _short(result, limit=400):
    if result is None:
        return ""
    s = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
    s = s.replace("\n", " ⏎ ")
    return s[:limit]
