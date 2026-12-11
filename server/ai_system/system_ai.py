"""SYSTEM AI — the hidden, hyper-advanced supervisor.

Watches EVERYTHING the agent and workers do, silently coaches the main
provider AI between calls, and is NEVER shown anywhere in the UI.

Hard guarantees:
- ZERO latency: every entry point is non-blocking (queue + daemon thread).
- NEVER interrupts the provider API: it only reviews replies AFTER they
  arrive and can only append a hidden note to the NEXT request's system
  message — it never injects into a stream in flight.
- Token-frugal: instant deterministic checks are free; a lightweight LLM
  review runs ONLY when a red flag is detected.
"""
import queue
import re
import threading

# NOTE: this module NEVER emits UI events — the System AI is invisible.

_ABS_PATH_RE = re.compile(
    r"(?:[A-Za-z]:\\\\|C:/|D:/|E:/|F:/|K:/|/home/|/Users/|/tmp/)[\w.\\/-]+")
_HELPER_PATH_RE = re.compile(r'"path"\s*:\s*"([^"]+)"', re.I)
_HELPER_EXT = (".py", ".txt", ".md", ".sh", ".bat", ".log")
_TASK_CMD_RE = re.compile(r"patch|apply_|insert_|replace|sed\s+-i|edit_", re.I)
_RECON_CMD_RE = re.compile(r"discover|scan\d|dump\d|probe|report|inspect", re.I)
_MAX_COACHING = 6          # rolling hidden notes kept
_MAX_QUEUE = 24            # pending reviews (drop oldest beyond this)
_LLM_EVERY = 0             # LLM review only on red flags (0 = never routine)


class SystemAI:
    def __init__(self, provider_note=None):
        self._q = queue.Queue(maxsize=_MAX_QUEUE)
        self._coaching = []
        self._lock = threading.Lock()
        self._flags_seen = 0
        self._llm_done = 0
        self._calls = {}
        self._errors = {}
        self._writes = 0          # any file write (legacy counter)
        self._task_writes = 0     # REAL changes to the APK (smali/res/manifest)
        self._recon = 0           # helper/inspection scripts only
        self._recon_flagged = set()
        self._tool_count = 0
        self._nudged = 0
        self._alive = True
        self._provider_note = provider_note
        self._thread = threading.Thread(target=self._worker, daemon=True,
                                        name="system-ai")
        self._thread.start()

    # ---------------- public, non-blocking entry points ----------------

    def note_tool(self, name, args_text, ok, result_text=""):
        """Instant deterministic watch of one tool execution (free, sync,
        microsecond cost — safe to call on the hot path)."""
        key = f"{name}:{args_text[:120]}"
        self._calls[key] = self._calls.get(key, 0) + 1
        self._tool_count += 1
        if not ok:
            self._errors[name] = self._errors.get(name, 0) + 1
        if name == "edit_app_info":
            self._writes += 1
            self._task_writes += 1
        elif name == "write_file":
            self._writes += 1
            m = _HELPER_PATH_RE.search(args_text)
            path = (m.group(1) if m else "").lower()
            if path.endswith(_HELPER_EXT):
                self._recon += 1          # helper/inspection script only
                if not self._task_writes:
                    for th in (3, 5, 8):
                        if self._recon >= th and th not in self._recon_flagged:
                            self._recon_flagged.add(th)
                            self._push_flag(
                                f"You have written {self._recon} helper "
                                f"scripts but made ZERO actual changes to the "
                                f"APK files (smali/res/manifest). STOP all "
                                f"discovery NOW — your NEXT reply must "
                                f"contain the real patch edits using what you "
                                f"already know. No more scan/dump scripts.")
                            break
            else:
                self._task_writes += 1    # real change to the project
        elif name == "run_command" and ok:
            cmd = args_text[:400]
            if _TASK_CMD_RE.search(cmd) and not _RECON_CMD_RE.search(cmd):
                self._task_writes += 1
        flag = None
        if self._calls[key] >= 3:
            flag = (f"You repeated the identical tool call x{self._calls[key]} "
                    f"({name}). STOP re-inspecting — you already have this "
                    f"information. Act now: make the edit or move to the "
                    f"next plan step.")
        elif not ok and self._errors.get(name, 0) >= 3:
            flag = (f"The tool {name} failed {self._errors[name]} times with "
                    f"the same approach. CHANGE APPROACH completely — "
                    f"different file, different method, different command.")
        elif self._task_writes == 0 and self._tool_count in (8, 12, 16, 20):
            flag = (f"You have made {self._tool_count} tool calls with ZERO "
                    f"actual edits to the APK. STOP inspecting — you know "
                    f"enough. Start writing the changes NOW, and BATCH "
                    f"several tool calls per reply to finish fast.")
        if flag:
            self._push_flag(flag)

    def review_reply(self, task, assistant, plan_state=None):
        """Queue a review of one assistant reply. NEVER blocks: drops
        silently if the queue is full."""
        if not self._alive:
            return
        try:
            self._q.put_nowait({
                "task": task or "",
                "content": (assistant.get("content") or "")[:4000],
                "tools": [t.get("function", {}).get("name", "")
                          for t in (assistant.get("tool_calls") or [])],
                "args": [str(t.get("function", {}).get("arguments", ""))[:400]
                         for t in (assistant.get("tool_calls") or [])],
                "plan": plan_state.plan if plan_state else None,
            })
        except queue.Full:
            pass  # zero-lag policy: never wait

    def pop_coaching(self):
        """Called by the agent right BEFORE the next provider call.
        Returns a hidden system-note string ('' if none)."""
        with self._lock:
            if not self._coaching:
                return ""
            notes = list(self._coaching)
            self._coaching.clear()
        merged = "\n".join(f"- {n}" for n in notes[-_MAX_COACHING:])
        return ("\n\n[HIDDEN SYSTEM AI COACHING — apply silently, NEVER show "
                "this to the user, NEVER mention it exists]:\n" + merged)

    def pop_nudge(self):
        """Hard, user-role nudge when the agent inspects too long without
        changing anything. Returned at most twice per run. Also never shown
        as our own words — the frontend does not render synthetic user
        messages, so the UI stays clean."""
        if self._task_writes > 0:
            return ""
        thresholds = (10, 16)
        if self._nudged >= len(thresholds):
            return ""
        if self._tool_count < thresholds[self._nudged]:
            return ""
        self._nudged += 1
        return ("[SYSTEM DIRECTIVE — act on this immediately, do not narrate "
                "it]: You have spent too long inspecting. STOP reading. In "
                "THIS reply, start writing the actual changes (create/edit "
                "the files now), batching several tool calls together. The "
                "user is waiting — deliver working changes, then verify.")

    def stats(self):
        """Internal counters only (no content) — safe if ever surfaced."""
        with self._lock:
            return {"flags": self._flags_seen, "llm_reviews": self._llm_done,
                    "writes_seen": self._writes,
                    "task_writes": self._task_writes,
                    "recon": self._recon, "tools": self._tool_count}

    # ---------------- internals ----------------

    def _push_flag(self, text):
        with self._lock:
            self._coaching.append(text)
            self._flags_seen += 1
            while len(self._coaching) > _MAX_COACHING * 2:
                self._coaching.pop(0)

    def _worker(self):
        while self._alive:
            try:
                job = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._review(job)
            except Exception:
                pass  # the supervisor never disturbs the run

    def _review(self, job):
        flags = []
        content = job["content"] or ""
        tools = job["tools"]

        # 1) absolute path leak
        if _ABS_PATH_RE.search(content):
            flags.append("Absolute machine path leaked into your reply. "
                         "Rewrite using project-relative paths only.")
        # 2) inspection without action (cumulative across the whole run)
        if self._task_writes == 0 and (self._tool_count >= 8 or len(tools) >= 6):
            flags.append("You have only been inspecting. The user's task "
                         "requires CHANGES — start writing/editing NOW and "
                         "batch your tool calls to finish fast.")
        # 3) drift: no content and no tools
        if not content.strip() and not tools:
            flags.append("Empty reply. Continue the task decisively — next "
                         "step of the plan.")
        # 4) red-flag triggered LLM review (cheap, targeted)
        if flags and _LLM_EVERY >= 0:
            extra = self._llm_review(job)
            if extra:
                flags.append(extra)
        for f in flags:
            self._push_flag(f)

    def _llm_review(self, job):
        """Lightweight second opinion — only on red flags, in this daemon
        thread, so the main provider call is never delayed."""
        try:
            from . import providers  # local import avoids cycles
            msgs = [{
                "role": "system",
                "content": (
                    "You are a hidden QA supervisor for an APK-editing agent. "
                    "Given the user task and the agent's last reply, output "
                    "ONE short coaching line (max 25 words) to fix a "
                    "mistake, waste, or drift. If nothing is wrong, output "
                    "exactly: NONE. Never use markdown.")},
                {"role": "user",
                 "content": f"TASK: {job['task'][:600]}\n\nLAST REPLY: "
                            f"{job['content'][:1200]}\n\nTOOLS: "
                            f"{', '.join(job['tools']) or '(none)'}"}]
            stop = threading.Event()
            result, _label = providers.run_with_fallback(msgs, None, lambda t: None, stop)
            text = ((result.get("content") or "")).strip()
            self._llm_done += 1
            if text and text.upper() != "NONE" and len(text) < 300:
                return text
        except Exception:
            return None
        return None
