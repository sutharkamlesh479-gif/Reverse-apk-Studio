"""The Planner: turns a user task into an adaptive, worker-assigned plan.

Fast path is fully local (zero API cost): playbook selection + keyword
routing. The plan is what the UI shows as the live mission checklist.
"""
from . import playbooks, roles


def make_plan(task, app_name=""):
    """Build the mission plan. Returns a dict:
    {id, title, playbook, steps: [{n, worker, worker_name, emoji, title,
     status, kw}]}"""
    pb = playbooks.pick(task)
    if pb:
        steps_src, playbook_id, title = pb["steps"], pb["id"], pb["title"]
    else:
        steps_src, playbook_id, title = (
            playbooks.GENERIC_STEPS, "generic", "Complete the requested task")

    steps = []
    for i, (worker, stitle, kw) in enumerate(steps_src, 1):
        role = roles.PLANNER if worker == "planner" else roles.WORKERS.get(
            worker) or (roles.CHECKER if worker == "checker"
                        else roles.BUILDER if worker == "builder"
                        else roles.WORKERS["float"])
        steps.append({
            "n": i, "worker": worker, "worker_name": role["name"],
            "emoji": role["emoji"], "title": stitle,
            "status": "pending", "kw": [k.lower() for k in kw],
        })
    return {
        "id": playbook_id,
        "title": title,
        "playbook": playbook_id,
        "task": (task or "")[:300],
        "app": app_name,
        "steps": steps,
    }


def system_context(plan, task):
    """Hidden system-prompt context: plan + active workers. Never shown
    verbatim to the user — the UI renders the checklist itself."""
    if not plan:
        return ""
    lines = [f"\n\n[AI SYSTEM — PLAN for this task: {plan['title']}]",
             "Roles working on this run:"]
    seen = set()
    for s in plan["steps"]:
        if s["worker"] not in seen:
            seen.add(s["worker"])
            if s["worker"] == "planner":
                r = roles.PLANNER
            elif s["worker"] == "checker":
                r = roles.CHECKER
            elif s["worker"] == "builder":
                r = roles.BUILDER
            else:
                r = roles.WORKERS.get(s["worker"], roles.WORKERS["float"])
            lines.append(f"- {r['emoji']} {r['name']}: {r['duty']}")
    lines.append(
        "Work through the plan efficiently: BATCH independent tool calls in "
        "ONE reply, call project_overview first instead of many small reads, "
        "and never re-read a file you already saw.")
    return "\n".join(lines)


class PlanState:
    """Live progress tracker: advances statuses from real tool activity."""

    def __init__(self, plan, emit=None):
        self.plan = plan or {}
        self.emit = emit or (lambda ev: None)

    def _push(self):
        self.emit({"type": "plan_update", "plan": self.plan})

    def current(self):
        for s in self.plan.get("steps", []):
            if s["status"] == "running":
                return s
        return None

    def first_pending(self):
        for s in self.plan.get("steps", []):
            if s["status"] == "pending":
                return s
        return None

    def mark_tool(self, tool_name, args_text=""):
        """Advance the checklist based on what tool actually ran."""
        steps = self.plan.get("steps", [])
        if not steps:
            return
        blob = f"{tool_name} {args_text}".lower()

        # explicit phase events
        if tool_name == "check_app":
            self._finish_through("checker")
            return
        if tool_name == "build_apk":
            self._finish_through("builder")
            return

        target = None
        # does the activity match a pending/running step's keywords?
        for s in steps:
            if s["status"] in ("pending", "running"):
                if any(k in blob for k in s["kw"]):
                    target = s
                    break
        if target is None:
            return
        # everything before it that is still pending -> done (auto-advance)
        for s in steps:
            if s is target:
                if s["status"] == "pending":
                    s["status"] = "running"
                break
            if s["status"] == "pending":
                s["status"] = "done"
        # checker/builder only flip to done via their own success
        if target["status"] == "running" and target["worker"] in (
                "checker", "builder"):
            pass  # wait for success signal
        self._push()

    def mark_done(self, worker):
        for s in self.plan.get("steps", []):
            if s["worker"] == worker and s["status"] in ("pending", "running"):
                s["status"] = "done"
        self._push()

    def _finish_through(self, worker):
        """Mark checker/builder step done and close all earlier pending."""
        seen_worker = False
        for s in self.plan.get("steps", []):
            if s["worker"] == worker:
                seen_worker = True
                s["status"] = "done"
            elif not seen_worker and s["status"] != "done":
                s["status"] = "done"
        self._push()

    def finish_all(self, ok=True):
        for s in self.plan.get("steps", []):
            if s["status"] != "done":
                s["status"] = "done" if ok else "skipped"
        self._push()

    def fail_current(self):
        cur = self.current() or self.first_pending()
        if cur:
            cur["status"] = "failed"
            self._push()
