"""BRAIN — the image-7 core: understands the user's message itself,
self-plans, knows the full app+game structure, locates the exact change
sites, and silently briefs the API AI.

Hard rules (standing spec):
- ZERO provider calls — everything here is local, bounded, fast (<2s).
- ZERO UI events — the brain is never shown anywhere.
- Never interrupts a provider call in flight — it runs once, BEFORE the
  message loop starts.
- Crash-proof: every entry point is wrapped; the agent always falls back
  to planner.make_plan / knowledge.briefing if anything fails.
- Few, big, batched outputs: one compact brief, not chatty fragments.
"""
import glob
import os
import re

from . import gameprobe, knowledge, playbooks, planner

# --------------------------------------------------------------------------
# 1) UNDERSTAND — parse the message into concrete intents (local, ms-level)
# --------------------------------------------------------------------------

# kind -> (playbook id, human label)
INTENT_MAP = {
    "ads": ("ads_removal", "AD REMOVAL"),
    "premium": ("subscription_unlock", "PREMIUM/SUBSCRIPTION UNLOCK"),
    "coins": ("unlimited_coins", "GAME CURRENCY / RESOURCES"),
    "rename": ("rename", "RENAME"),
    "option_remove": ("option_remove", "OPTION REMOVE"),
    "option_add": ("option_add", "OPTION ADD"),
    "welcome": ("ui_add", "WELCOME SCREEN"),
    "version": ("version", "VERSION CHANGE"),
    "permissions": ("permissions", "PERMISSIONS"),
    "clean": ("clean", "CLEANUP"),
}

_WELCOME_PAT = re.compile(
    r"welcome|splash|first screen|opening screen|start(ing)? (screen|page)"
    r"|shuru (hone pe|me|dikh|screen)|shuru hone", re.I)
_KIND_PATTERNS = [
    ("ads", re.compile(
        r"\bads?\b|\badmob\b|advertisement|banner|interstitial|\bpaid ads?"
        r"|applovin|unity ads|ad ?sdk|ads? (hatado|hatao|remove|band|chhut)"
        r"|remove.*\bads?\b|ad ?free|adfree", re.I)),
    ("premium", re.compile(
        r"premium|subscription|subscribe|paywall|\bpro\b|pro version"
        r"|iap|\bbilling\b|license|purchase|entitlement|unlock"
        r"|vip|\bpaid\b|paisa|paise|money lock|full version", re.I)),
    ("coins", re.compile(
        r"\bcoins?\b|\bgems?\b|diamond|currency|wallet|\bcash\b"
        r"|unlimited|hint|hints|\blives\b|energy|boost|undo"
        r"|moves|score|money\b", re.I)),
    ("rename", re.compile(
        r"rename|app name|name change|chang\w* name|new name"
        r"|naam (badal|change|karo)|naam rakh|name rakh|rakho", re.I)),
    ("option_remove", re.compile(
        r"option[^.\n]*(remove|hat|hide|delete)|remove[^.\n]*(option|menu"
        r"|button|setting)|hide[^.\n]*(option|menu|button)|menu (hatado"
        r"|hatao|remove)", re.I)),
    ("option_add", re.compile(
        r"option[^.\n]*(add|jod)|add[^.\n]*(option|menu|button|feature"
        r"|setting)|naya (option|button|menu)|jodo", re.I)),
    ("welcome", _WELCOME_PAT),
    ("version", re.compile(
        r"version( code)?|build number|ver(sion)? (badal|change|update)",
        re.I)),
    ("permissions", re.compile(
        r"permission(s)? (hatado|hatao|remove|add|chahiye)|dangerous"
        r"|tracking permission", re.I)),
    ("clean", re.compile(
        r"\bclean\b|junk|dead code|size (kam|reduce)|shrink|optimize",
        re.I)),
]

_SPLIT_RE = re.compile(
    r"\s+(?:aur|or|ya|and|,|\+|;|phir|saath me|together)\s+", re.I)

_HINGLISH = re.compile(
    r"\b(karo|kardo|hatao|hatado|banao|chahiye|kar do|kr do|dedo|raha"
    r"|rahi|mera|meri|iska|isme|kaise|kya|matlab|seedha|bas|phir)\b", re.I)

_RENAME_QUOTED = re.compile(
    r"(?:rename|naam|name)[^\"'\n]{0,30}[\"']([^\"']{1,40})[\"']", re.I)
_RENAME_RAKHO = re.compile(
    r"\b(?:rakho|rakhna|banao)\s+([A-Za-z][\w\- ]{1,39})", re.I)
_SECONDS = re.compile(r"(\d+)\s*(?:se|to|-)?\s*(?:\d+\s*)?seconds?", re.I)


def understand(text):
    """Split the message into concrete intents with params. Local, ms."""
    text = text or ""
    out = {"intents": [], "chain": False, "lang": "english",
           "targets": {}, "summary": ""}
    if _HINGLISH.search(text):
        out["lang"] = "hinglish"

    parts = [p.strip() for p in _SPLIT_RE.split(text) if p and p.strip()]
    if len(parts) > 1:
        out["chain"] = True
        scan_units = parts + [text]
    else:
        scan_units = [text]

    seen = set()
    for unit in scan_units:
        for kind, pat in _KIND_PATTERNS:
            if kind in seen:
                continue
            if pat.search(unit):
                seen.add(kind)
                out["intents"].append(
                    {"kind": kind, "playbook": INTENT_MAP[kind][0],
                     "label": INTENT_MAP[kind][1], "on": unit[:160]})

    # params ------------------------------------------------------------
    m = _RENAME_QUOTED.search(text) or _RENAME_RAKHO.search(text)
    if m:
        out["targets"]["rename"] = m.group(1).strip()
    m = _SECONDS.search(text)
    if m:
        out["targets"]["seconds"] = int(m.group(1))

    if not out["intents"]:
        out["summary"] = "no keyword intent — generic/custom task"
    else:
        out["summary"] = " + ".join(i["label"] for i in out["intents"])
    return out


# --------------------------------------------------------------------------
# 2) STRUCTURE — full app+game model from ONE bounded local scan
# --------------------------------------------------------------------------

# relative smali package prefixes -> inventory label
_SDK_PREFIXES = [
    ("com/google/android/gms/ads", "AdMob(GMA)"),
    ("com/google/android/gms/ads/admanager", "AdManager"),
    ("com/applovin", "AppLovin"),
    ("com/unity3d/services/ads", "UnityAds-SDK"),
    ("com/unity3d/ads", "UnityAds-API"),
    ("com/google/unity/ads", "GMA-Unity-plugin"),
    ("com/unity3d/services/store", "UnityIAP"),
    ("com/android/billingclient", "GoogleBilling"),
    ("com/facebook/ads", "Meta-AudienceNet"),
    ("com/amazon/aps", "AmazonAds"),
    ("com/ironsource", "IronSource"),
    ("com/vungle", "Vungle"),
    ("com/adcolony", "AdColony"),
    ("com/inmobi", "InMobi"),
    ("com/startapp", "StartApp"),
    ("com/mintegral", "Mintegral"),
    ("com/chartboost", "ChartBoost"),
    ("com/tapjoy", "TapJoy"),
    ("com/mopub", "MoPub"),
    ("com/google/android/gms/analytics", "Analytics"),
    ("com/singular", "Singular"),
    ("com/appsflyer", "AppsFlyer"),
    ("com/tapad", "Tapad"),
    ("com/unity3d/services/mediation", "UnityMediation"),
]


def structure(root):
    """Bounded structural scan: identity, dex layout, SDK inventory,
    billing/ad presence, native libs, engine. Never raises."""
    st = {"app": {}, "smali_roots": [], "dex_count": 0, "sdk": [],
          "billing": False, "ads_present": False, "native_libs": False,
          "unity_metadata": False, "launcher": "", "game": {},
          "layouts": [], "menus": [], "xml_res": [], "strings_files": []}
    try:
        from .. import apk_ops
        st["app"] = apk_ops.app_info(root) or {}
    except Exception:
        pass
    try:
        st["smali_roots"] = sorted(
            d for d in os.listdir(root)
            if d.startswith("smali") and os.path.isdir(os.path.join(root, d)))
        st["dex_count"] = len(st["smali_roots"])
    except Exception:
        pass
    # SDK inventory: directory NAMES only (no file reads) — fast even on
    # 80k+ file projects.
    try:
        found = set()
        for sr in st["smali_roots"]:
            for dp, dns, _fns in os.walk(os.path.join(root, sr)):
                rel = os.path.relpath(dp, os.path.join(root, sr))
                rel = rel.replace(os.sep, "/").lower()
                for pref, label in _SDK_PREFIXES:
                    if label in found:
                        continue
                    if rel == pref or rel.startswith(pref + "/") \
                            or rel.endswith("/" + pref):
                        found.add(label)
                if len(found) >= len(_SDK_PREFIXES):
                    dns[:] = []
                    break
        st["sdk"] = sorted(found)
        st["ads_present"] = any(
            x in found for x in ("AdMob(GMA)", "AppLovin", "UnityAds-SDK",
                                 "Meta-AudienceNet", "IronSource",
                                 "UnityAds-API", "GMA-Unity-plugin"))
        st["billing"] = any(
            x in found for x in ("GoogleBilling", "UnityIAP"))
    except Exception:
        pass
    try:
        st["native_libs"] = os.path.isdir(os.path.join(root, "lib"))
        st["unity_metadata"] = os.path.exists(os.path.join(
            root, "assets/bin/Data/Managed/Metadata/global-metadata.dat"))
    except Exception:
        pass
    # manifest: launcher + component counts
    try:
        with open(os.path.join(root, "AndroidManifest.xml"),
                  "r", encoding="utf-8", errors="replace") as f:
            m = f.read(400000)
        lm = re.search(
            r'<activity[^>]*android:name="([^"]+)"[^>]*>.*?LAUNCHER', m, re.S)
        if lm:
            st["launcher"] = lm.group(1)
        else:
            am = re.search(
                r'<activity-alias[^>]*android:targetActivity="([^"]+)"', m)
            st["launcher"] = am.group(1) if am else ""
        st["activity_count"] = len(re.findall(r"<activity\b", m))
        st["perm_count"] = len(re.findall(r"<uses-permission\b", m))
    except Exception:
        pass
    # resource inventories (names only)
    try:
        for key, sub in (("layouts", "res/layout"), ("menus", "res/menu"),
                         ("xml_res", "res/xml")):
            p = os.path.join(root, sub)
            if os.path.isdir(p):
                st[key] = sorted(os.listdir(p))[:60]
        st["strings_files"] = [
            os.path.relpath(p, root) for p in
            sorted(glob.glob(os.path.join(root, "res/values*/strings.xml")))
           ][:20]
    except Exception:
        pass
    # game / app
    try:
        st["game"] = gameprobe.detect_game(root) or {}
    except Exception:
        pass
    return st


# --------------------------------------------------------------------------
# 3) LOCATE — the exact change sites, found by the brain itself
# --------------------------------------------------------------------------

_ADMANIFEST_RE = re.compile(
    r"adactivity|com\.google\.android\.gms\.ads|com\.applovin"
    r"|interstitial|com\.facebook\.ads|admanager|APP_ID", re.I)
_PREM_STR_RE = re.compile(
    r"premium|subscribe|subscription|paywall|remove[_ .]?ads|no[_ .]?ads"
    r"|unlock|pro_version|lifetime|entitlement", re.I)
_NAME_KEY_RE = re.compile(
    r'name="(app_name|app_launcher_name|launcher_name)"')


def _read(path, cap):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(cap)
    except Exception:
        return ""


def locate(root, u, st):
    """Per-intent top change sites (bounded, caps everywhere). Returns
    {kind: ['rel/path :: hint', ...]} — fed straight into the brief."""
    sites = {}
    kinds = [i["kind"] for i in u.get("intents", [])]
    if not kinds:
        return sites

    manifest = _read(os.path.join(root, "AndroidManifest.xml"), 400000)

    if "ads" in kinds:
        s = []
        for m in list(_ADMANIFEST_RE.finditer(manifest))[:4]:
            seg = manifest[max(0, m.start() - 90):m.end() + 40]
            cls = re.search(r'android:name="([^"]+)"', seg)
            if cls:
                s.append(f"AndroidManifest.xml :: ad component {cls.group(1)}")
        for lay in st.get("layouts", []):
            if re.search(r"ad|banner|interstitial|splash", lay, re.I):
                s.append(f"res/layout/{lay} :: ad/banner view host")
            if len(s) >= 8:
                break
        if st.get("sdk"):
            s.append("smali* :: SDK inventory -> " +
                     ", ".join(st["sdk"][:10]))
        if st.get("ads_present"):
            s.append("smali* :: stub SDK entry methods FIRST "
                     "(insert-only, per ads_removal recipe)")
        sites["ads"] = s[:8]

    if "premium" in kinds:
        s = []
        if st.get("billing"):
            s.append("smali* :: com/android/billingclient + "
                     "com/unity3d/services/store present — patch the "
                     "billing bridge (queryPurchases/getPurchases = "
                     "return OWNED list)")
        for sf in st.get("strings_files", [])[:6]:
            txt = _read(os.path.join(root, sf), 250000)
            for m in list(_PREM_STR_RE.finditer(txt))[:3]:
                key = re.search(r'name="([^"]+)"', txt[max(0, m.start() - 120):m.start()])
                s.append(f"{sf} :: premium/paywall string "
                         f"({key.group(1) if key else m.group(0)})")
        if not s:
            s.append("smali* :: no billing dir found — locate "
                     "isPro/isPremium/pref reads per subscription_unlock "
                     "recipe")
        sites["premium"] = s[:6]

    if "rename" in kinds:
        s = []
        for sf in st.get("strings_files", []):
            txt = _read(os.path.join(root, sf), 250000)
            if _NAME_KEY_RE.search(txt):
                s.append(f"{sf} :: app_name / launcher label lives here")
            if len(s) >= 6:
                break
        if st.get("launcher"):
            s.append(f"AndroidManifest.xml :: launcher={st['launcher']} "
                     "(label ref only — do NOT touch for rename)")
        sites["rename"] = s[:6]

    if "welcome" in kinds:
        s = []
        if st.get("launcher"):
            cls = st["launcher"].lstrip(".")
            rel = cls.replace(".", "/") + ".smali"
            s.append(f"smali*/{rel} :: launcher onCreate — insert welcome "
                     "BEFORE super call (crash-safe order)")
        for lay in st.get("layouts", []):
            if re.search(r"splash|welcome|launch|start", lay, re.I):
                s.append(f"res/layout/{lay} :: existing splash layout")
        sites["welcome"] = s[:5]

    if "coins" in kinds:
        s = ["smali* :: run game_probe first — patch EVERY read site of "
             "currency/hint keys (const/iget/sget), not just one",
             "res/xml/" + ", ".join(st.get("xml_res", [])[:4])
             if st.get("xml_res") else
             "smali* :: preference keys live in code (Unity PlayerPrefs "
             "string reads)"]
        sites["coins"] = s

    if "option_remove" in kinds or "option_add" in kinds:
        kind = "option_remove" if "option_remove" in kinds else "option_add"
        s = []
        for mn in st.get("menus", [])[:6]:
            s.append(f"res/menu/{mn} :: menu item source")
        for sf in st.get("strings_files", [])[:4]:
            txt = _read(os.path.join(root, sf), 250000)
            for m in list(re.finditer(
                    r'name="([^"]*(?:setting|option|menu|btn)[^"]*)"',
                    txt, re.I))[:3]:
                s.append(f"{sf} :: visible label {m.group(1)}")
        if not s:
            s.append("res/ + smali* :: locate the menu/settings screen via "
                     "launcher flow first")
        sites[kind] = s[:6]

    return sites


# --------------------------------------------------------------------------
# 4) COMPOSE — self-plan: one merged plan across ALL detected intents
# --------------------------------------------------------------------------

def compose_plan(text, app_name, u):
    """Merged multi-playbook plan (deduped, checker+builder always last).
    Falls back to the single-playbook planner when no intent matched."""
    intents = u.get("intents", []) if u else []
    ids = []
    for i in intents:
        if i["playbook"] not in ids:
            ids.append(i["playbook"])
    if not ids:
        return planner.make_plan(text, app_name)

    by_id = {p["id"]: p for p in playbooks.PLAYBOOKS}
    titles, steps, seen = [], [], set()
    for pid in ids:
        pb = by_id.get(pid)
        if not pb:
            continue
        titles.append(pb["title"])
        for (worker, stitle, kw) in pb["steps"]:
            key = (worker, re.sub(r"\s+", " ", stitle.lower()))
            if key in seen:
                continue
            seen.add(key)
            steps.append((worker, stitle, kw))
    # keep exactly one checker + one builder, forced to the end
    checker = [s for s in steps if s[0] == "checker"]
    builder = [s for s in steps if s[0] == "builder"]
    rest = [s for s in steps if s[0] not in ("checker", "builder")]
    steps = rest + checker[:1] + builder[:1]
    if not any(s[0] == "checker" for s in steps):
        steps.append(("checker", "Crash-risk check + auto-fix",
                      ["check_app"]))
    if not any(s[0] == "builder" for s in steps):
        steps.append(("builder", "Build, sign & verify output APK",
                      ["build_apk"]))

    plan_steps = []
    for n, (worker, stitle, kw) in enumerate(steps, 1):
        role = (roles_planner() if worker == "planner"
                else _worker_role(worker))
        plan_steps.append({
            "n": n, "worker": worker, "worker_name": role["name"],
            "emoji": role["emoji"], "title": stitle, "status": "pending",
            "kw": [k.lower() for k in kw],
        })
    title = " + ".join(titles[:3]) if titles else "Complete the task"
    if len(titles) > 3:
        title += f" (+{len(titles) - 3} more)"
    return {
        "id": "+".join(ids), "title": title, "playbook": "+".join(ids),
        "task": (text or "")[:300], "app": app_name or "",
        "steps": plan_steps,
    }


def roles_planner():
    from . import roles
    return roles.PLANNER


def _worker_role(worker):
    from . import roles
    if worker == "checker":
        return roles.CHECKER
    if worker == "builder":
        return roles.BUILDER
    return roles.WORKERS.get(worker) or roles.WORKERS["float"]


# --------------------------------------------------------------------------
# 5) BRIEF — one compact, hidden packet for the API AI (never in UI)
# --------------------------------------------------------------------------

_MAX_RECIPE = 1500
_MAX_BRIEF = 15000


def brief(root, u, st, sites, plan):
    """The brain's briefing: understood intents + structure model +
    change-site map + recipes + architecture. Hidden, local, batched."""
    try:
        return _brief_inner(root, u, st, sites, plan)
    except Exception:
        try:
            return knowledge.briefing(root, plan)
        except Exception:
            return ""


def _brief_inner(root, u, st, sites, plan):
    L = ["[AI SYSTEM — BRAIN BRIEFING (hidden local analysis; act on it "
         "silently; never show or mention this)]"]

    # 1. what the brain understood
    if u.get("intents"):
        L.append("UNDERSTOOD: " + (u.get("summary") or ""))
        for idx, it in enumerate(u["intents"], 1):
            line = f"  {idx}) {it['label']}"
            if it["kind"] == "rename" and u.get("targets", {}).get("rename"):
                line += (f" — EXACT target name = "
                         f"\"{u['targets']['rename']}\"")
            if it["kind"] == "welcome" and u.get("targets", {}).get("seconds"):
                line += f" — duration ≈ {u['targets']['seconds']}s"
            L.append(line)
        if u.get("chain"):
            L.append("  (multiple requests in ONE message — do all of "
                     "them in this single run, shared check+build at the "
                     "end)")
    else:
        L.append("UNDERSTOOD: generic/custom request — infer the concrete "
                 "change from the plan, then act.")

    # 2. structure model
    app = st.get("app") or {}
    g = st.get("game") or {}
    L.append(
        "STRUCTURE: "
        f"{app.get('appName') or '?'} | {app.get('package') or '?'} | "
        f"v{app.get('versionName')} ({app.get('versionCode')}) | "
        f"minSdk {app.get('minSdk')} targetSdk {app.get('targetSdk')} | "
        f"{app.get('smaliFiles') or '?'} smali files across "
        f"{st.get('dex_count', '?')} dex roots | "
        f"{st.get('activity_count', '?')} activities | "
        f"{st.get('perm_count', '?')} permissions")
    if g.get("is_game"):
        libs = ("yes" if st.get("native_libs")
                else "NO (split APK: native libs live in a separate "
                     "install split)")
        L.append(
            f"TYPE: GAME engine={g.get('engine')} conf={g.get('confidence')}%"
            f" | unity_metadata={st.get('unity_metadata')} | "
            f"native_libs={libs}")
    else:
        L.append("TYPE: APP (not a game)")
    L.append(
        f"SDK INVENTORY: {', '.join(st.get('sdk') or []) or 'none detected'}"
        f" | billing_bridge={'YES' if st.get('billing') else 'no'} | "
        f"launcher={st.get('launcher') or '?'}")
    if st.get("strings_files"):
        L.append("STRINGS: " + ", ".join(st["strings_files"][:8]))

    # 3. change-site map (the brain already located these — start here)
    if sites:
        L.append("CHANGE SITES (located for you — begin at these exact "
                 "files; do NOT re-discover):")
        for kind, lst in sites.items():
            label = INTENT_MAP.get(kind, (None, kind.upper()))[1]
            for site in lst[:6]:
                L.append(f"  [{label}] {site}")

    # 4. plan + recipes
    if plan:
        L.append("PLAN: " + " -> ".join(
            s["title"] for s in plan.get("steps", [])))
        ids = [x for x in str(plan.get("id") or "").split("+") if x]
        for pid in ids[:2]:
            rc = knowledge.RECIPES.get(pid)
            if rc:
                L.append(f"RECIPE[{pid}]: " + rc.strip()[:_MAX_RECIPE])
        L.append("Execute plan step 1 in your FIRST reply — no "
                 "re-planning, no restating the task, no re-scanning "
                 "what this briefing already states.")

    # 5. architecture knowledge (full app+game model — standing spec)
    L.append(knowledge.ANDROID_ARCH)
    if (st.get("game") or {}).get("is_game", True):
        L.append(knowledge.GAME_ARCH)

    out = "\n".join(L)
    if len(out) > _MAX_BRIEF:
        out = out[:_MAX_BRIEF] + "\n[brief truncated]"
    return out
