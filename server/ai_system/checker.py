"""The Checker: continuous validation of every worker's output with a
self-healing loop — detects errors and FIXES them itself before they ever
reach the model (or the user)."""
import os
import re

from .. import apk_ops, activity


class Checker:
    def __init__(self, root, emit=None):
        self.root = root
        self.emit = emit or (lambda ev: None)
        self.heal_log = []

    # ---------- detection ----------
    def check(self):
        """Static health check. Returns {issues, passed, errors}."""
        res = apk_ops.check_app(self.root)
        errors = [i for i in res["issues"] if i["severity"] == "error"]
        return {"issues": res["issues"], "passed": not errors,
                "errors": errors,
                "warnings": len(res["issues"]) - len(errors)}

    # ---------- self-healing ----------
    def heal(self, log_text=""):
        """Try to auto-fix known build/check problems WITHOUT the model.
        Returns list of actions taken (empty = nothing we could fix)."""
        actions = []
        # 1) resource problems from a build/check log (private refs, junk hex)
        try:
            changed = apk_ops.repair_res_errors(self.root, log_text or "")
            if changed:
                actions.append(f"repaired resources in {', '.join(changed[:5])}")
                activity.activity(
                    f"🛡 Checker self-healed: {len(changed)} resource file(s) fixed",
                    "ok")
        except Exception as e:
            actions.append(f"resource heal error: {e}")

        # 2) unbalanced smali methods (common hand-edit mistake)
        fixed_smali = 0
        for r, _d, files in os.walk(self.root):
            if os.sep + "original" in r or os.sep + "build" in r:
                continue
            for fn in files:
                if not fn.endswith(".smali"):
                    continue
                p = os.path.join(r, fn)
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        txt = f.read()
                except OSError:
                    continue
                m_count = len(re.findall(r"^\s*\.method\b", txt, re.M))
                e_count = len(re.findall(r"^\s*\.end method\b", txt, re.M))
                if m_count != e_count and e_count < m_count:
                    # append missing .end method closers at EOF
                    missing = m_count - e_count
                    try:
                        with open(p, "a", encoding="utf-8") as f:
                            f.write("\n" + (".end method\n" * missing))
                        fixed_smali += 1
                    except OSError:
                        pass
        if fixed_smali:
            actions.append(f"closed {fixed_smali} unbalanced smali method(s)")
            activity.activity(
                f"🛡 Checker self-healed: {fixed_smali} smali file(s) balanced",
                "ok")

        # 3) activities whose onCreate never calls super.onCreate (or calls
        #    it AFTER setContentView) — insert/move the standard prologue.
        #    Insert-only, registers untouched = crash-safe.
        fixed_super = 0
        for r, _d, files in os.walk(self.root):
            if os.sep + "original" in r or os.sep + "build" in r:
                continue
            for fn in files:
                if not fn.endswith(".smali"):
                    continue
                p = os.path.join(r, fn)
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        txt = f.read()
                except OSError:
                    continue
                if "onCreate(Landroid/os/Bundle;)V" not in txt:
                    continue
                sm = re.search(r"^\.super (\S+)", txt, re.M)
                if not sm or not sm.group(1).rstrip(";").endswith("Activity"):
                    continue
                sup = sm.group(1)
                header_m = re.search(
                    r"^\.method[^\n]*\bonCreate\(Landroid/os/Bundle;\)V\b[^\n]*$",
                    txt, re.M)
                if not header_m:
                    continue
                blocks = re.split(r"(?=^\.method )", txt, flags=re.M)
                changed = False
                new_blocks = []
                for b in blocks:
                    first = b.split("\n", 1)[0]
                    if not (b.startswith(".method")
                            and re.search(r"onCreate\(Landroid/os/Bundle;\)V\b",
                                          first)
                            and ".end method" in b
                            and not re.search(r"\b(abstract|native)\b", first)):
                        new_blocks.append(b)
                        continue
                    lines_b = b.split("\n")
                    ins = (f"    invoke-super {{p0}}, {sup}"
                           f"->onCreate(Landroid/os/Bundle;)V")
                    # find existing invoke-super for onCreate
                    super_idx = next(
                        (i for i, ln in enumerate(lines_b)
                         if "invoke-super" in ln and "->onCreate(" in ln),
                        None)
                    # prologue position: after .locals + param/annotation
                    # directives, before the first real instruction
                    loc_idx = next(
                        (i for i, ln in enumerate(lines_b)
                         if ln.strip().startswith(".locals")), None)
                    if loc_idx is None:
                        loc_idx = 0
                    j = loc_idx + 1
                    while j < len(lines_b):
                        s = lines_b[j].strip()
                        if (s.startswith(".param") or s.startswith(".annotation")
                                or s.startswith(".end annotation")
                                or s.startswith(".registers") or s == ""
                                or s.startswith("#")):
                            j += 1
                        else:
                            break
                    scv_idx = next(
                        (i for i, ln in enumerate(lines_b)
                         if "setContentView" in ln), None)
                    if super_idx is None:
                        lines_b.insert(j, ins)
                        changed = True
                    elif scv_idx is not None and super_idx > scv_idx:
                        # super AFTER setContentView — move it to prologue
                        the_line = lines_b.pop(super_idx)
                        if j > super_idx:
                            j -= 1
                        lines_b.insert(j, the_line)
                        changed = True
                    new_blocks.append("\n".join(lines_b))
                if changed:
                    try:
                        with open(p, "w", encoding="utf-8") as f:
                            f.write("".join(new_blocks))
                        fixed_super += 1
                    except OSError:
                        pass
        if fixed_super:
            actions.append(
                f"super.onCreate prologue fixed in {fixed_super} activity "
                f"file(s)")
            activity.activity(
                f"🛡 Checker self-healed: super.onCreate fixed in "
                f"{fixed_super} activity file(s)", "ok")

        # 4) broken XML in res (re-parse after other heals)
        self.heal_log.extend(actions)
        return actions

    def verify(self, log_text=""):
        """check + heal + re-check loop. Returns final result dict."""
        first = self.check()
        if first["passed"] and not log_text:
            return first
        actions = self.heal(log_text)
        if actions:
            second = self.check()
            second["healed"] = actions
            return second
        first["healed"] = []
        return first
