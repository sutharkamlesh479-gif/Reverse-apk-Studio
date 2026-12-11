"""The Builder: owns the build step and PROVES the output APK is real
before anyone is told it's done — exists, non-trivial size, signed, and a
valid zip with AndroidManifest.xml inside."""
import os
import zipfile

from .. import activity, apk_ops, util


class Builder:
    def __init__(self, root, emit=None):
        self.root = root
        self.emit = emit or (lambda ev: None)

    def build(self, sign=True, on_line=None):
        """Run the full build + strict output verification.
        Returns {apk, signed, verified, checks: [...], repaired}."""
        on_line = on_line or (lambda s: None)
        activity.activity("🏗️ Builder: compiling + signing + verifying output",
                          "info")
        res = apk_ops.build(self.root, sign=sign, on_line=on_line)
        checks = self._verify_apk(res["apk"], res.get("signed", False),
                                  require_signed=sign)
        failed = [c for c in checks if not c["ok"]]
        res["checks"] = checks
        res["verified"] = not failed
        if failed:
            activity.activity(
                "🏗️ Builder: output verification FAILED — " +
                "; ".join(c["name"] for c in failed), "err")
            raise util.ApiError(
                "Built APK failed verification: " +
                "; ".join(f"{c['name']}: {c['detail']}" for c in failed), 500)
        activity.activity(
            f"🏗️ Builder: output verified ({os.path.basename(res['apk'])}, "
            f"{util.human_size(os.path.getsize(res['apk']))}, signed="
            f"{res.get('signed')})", "ok")
        return res

    def _verify_apk(self, apk_path, signed, require_signed=True):
        checks = []

        def add(name, ok, detail):
            checks.append({"name": name, "ok": bool(ok), "detail": detail})

        exists = os.path.isfile(apk_path)
        add("APK file exists", exists, os.path.basename(apk_path) if exists
            else "missing")
        if not exists:
            return checks
        size = os.path.getsize(apk_path)
        add("APK size sane", size > 10_000,
            util.human_size(size) if size else "empty file")
        try:
            with zipfile.ZipFile(apk_path) as zf:
                names = zf.namelist()
                has_manifest = "AndroidManifest.xml" in names
                has_dex = any(n.startswith("classes") and n.endswith(".dex")
                              for n in names)
                bad = zf.testzip()
                add("Valid zip structure", bad is None,
                    "corrupt entry: " + str(bad) if bad else f"{len(names)} entries")
                add("Contains AndroidManifest.xml", has_manifest, "manifest present"
                    if has_manifest else "manifest missing!")
                add("Contains classes.dex", has_dex, "dex present" if has_dex
                    else "no dex!")
        except Exception as e:
            add("Valid zip structure", False, str(e))
        if require_signed:
            add("Signed", signed, "studio/debug signature applied" if signed
                else "unsigned output")
        else:
            add("Signature step skipped (test build)", True,
                "signing happens on the real 🔧 Build")
        return checks
