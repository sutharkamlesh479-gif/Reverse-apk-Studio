"""Game & currency probe — detects whether the target is a GAME or a plain
APP, identifies the engine, and scans EVERY place a currency (coins, gems,
gold, diamonds, …) is read, so the agent can patch reads safely.

Purely static analysis — zero API cost, runs in milliseconds.
"""
import json
import os
import re

# ---------------------------------------------------------------- detection

GAME_SMALI_PKGS = (
    "com/unity3d", "com/google/unity", "org/cocos2dx", "org/cocos2d",
    "com/badlogic", "net/openfdg", "com/unity", "tv/ouya", "com/epicgames",
    "com/google/android/gms/games", "com/google/play/games",
)
UNITY_ASSET_MARKERS = ("bin/Data/Managed/Metadata", "globalgamemanagers",
                       "data.unity3d", "resources.assets")
GAME_WORDS = re.compile(
    r"\b(score|level|stage|player|enemy|health|ammo|boss|spawn|quest|"
    r"inventory|attack|damage|hp|xp)\b", re.I)
STRONG_APP_CATS = ("game",)


def _read(path, limit=400000):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def detect_game(root):
    """Return {is_game, confidence, engine, evidence:[...]}"""
    evidence = []
    score = 0
    engine = "unknown"

    # manifest signals
    m = _read(os.path.join(root, "AndroidManifest.xml"))
    if re.search(r'android:appCategory="game"', m):
        evidence.append("manifest: android:appCategory=\"game\"")
        score += 40
    if re.search(r'android:isGame="true"', m):
        evidence.append("manifest: android:isGame=\"true\"")
        score += 40
    if 'android.software.game' in m:
        evidence.append("manifest: uses-feature android.software.game")
        score += 30

    # native libs / engine
    lib = os.path.join(root, "lib")
    libs = set()
    if os.path.isdir(lib):
        for r, _d, files in os.walk(lib):
            for f in files:
                libs.add(f.lower())
    if any("il2cpp" in x for x in libs):
        evidence.append("engine: libil2cpp.so (Unity IL2CPP)")
        engine, score = "unity", score + 50
    elif any("unity" in x for x in libs):
        evidence.append("engine: libunity.so (Unity)")
        engine, score = "unity", score + 50
    if any(x.startswith(("libgdx", "libbadlogic")) for x in libs):
        evidence.append("engine: libGDX")
        engine, score = ("libgdx", score + 45) if engine == "unknown" else (engine, score + 45)
    if any("cocos" in x for x in libs):
        evidence.append("engine: Cocos2d-x")
        engine, score = ("cocos", score + 45) if engine == "unknown" else (engine, score + 45)

    # unity/assets markers
    assets = os.path.join(root, "assets")
    if os.path.isdir(assets):
        for r, _d, files in os.walk(assets):
            rel = r.replace(os.sep, "/")
            for marker in UNITY_ASSET_MARKERS:
                if marker in rel:
                    evidence.append(f"assets: {marker}")
                    score += 35
                    if engine == "unknown":
                        engine = "unity"
                    break
            for f in files:
                if f in ("globalgamemanagers", "data.unity3d", "il2cpp_symbols"):
                    evidence.append(f"assets: {f}")
                    score += 30
            if score > 60:
                break

    # smali package signals
    smali = os.path.join(root, "smali")
    pkg_hits = set()
    if os.path.isdir(smali):
        for r, _d, _f in os.walk(smali):
            rel = r.replace(os.sep, "/")
            for pkg in GAME_SMALI_PKGS:
                if pkg in rel:
                    pkg_hits.add(pkg)
    for p in sorted(pkg_hits):
        evidence.append(f"smali package: {p}")
        score += 25
        if "unity" in p and engine == "unknown":
            engine = "unity"

    # strings.xml game-word density
    values = os.path.join(root, "res", "values", "strings.xml")
    s = _read(values, 200000)
    names = re.findall(r'<string name="([^"]+)"', s)
    game_name_hits = [n for n in names
                      if GAME_WORDS.search(n.replace("_", " "))]
    if len(game_name_hits) >= 5:
        evidence.append(
            f"strings: {len(game_name_hits)} game-like keys "
            f"({', '.join(game_name_hits[:6])})")
        score += min(25, len(game_name_hits) * 3)

    score = min(score, 100)
    return {
        "is_game": score >= 45,
        "confidence": score,
        "engine": engine,
        "evidence": evidence[:12],
        "game_string_keys": game_name_hits[:20],
    }


# ---------------------------------------------------------------- currency

# spendable currencies (what the user wants unlimited)
CURRENCY_KEYWORDS = (
    "coin", "coins", "gem", "gems", "diamond", "diamonds", "gold",
    "money", "cash", "credit", "credits", "currency", "token", "tokens",
    "shard", "shards", "fragment", "fragments", "budget", "wealth",
    "rupee", "rupees", "coinage", "buck", "bucks",
)
# secondary (resources that act like currency)
SECONDARY_KEYWORDS = (
    "energy", "stamina", "mana", "lives", "key", "keys", "orb", "orbs",
    "essence", "dust", "scroll", "ticket", "tickets",
)
# stats (not currency, but reported so the user knows what exists)
STAT_KEYWORDS = ("score", "points", "point", "xp", "experience", "level",
                 "rating", "stars")

# In real smali the key is loaded FIRST (const-string vN, "coins") and the
# invoke references only the register — so we track const-string registers
# per method and match them against SharedPreferences getter invokes.
CONST_STR_RE = re.compile(r'const-string(?:/jumbo)?\s+(v\d+),\s*"([^"]+)"')
READ_INVOKE_RE = re.compile(
    r"invoke-\w+\s+\{([^}]*)\},\s*\S+->"
    r"(getInt|getLong|getFloat|getString|getBoolean)\(")
METHOD_RE = re.compile(r"^\.method\s+(?:[\w/]+ )*([\w$<>]+)\(", re.M)
LOCALS_RE = re.compile(r"^\.locals\s+(\d+)", re.M)
REGISTERS_RE = re.compile(r"^\.registers\s+(\d+)", re.M)

# smali files that are obviously not game logic
SKIP_SMALI = ("android/support", "androidx/", "kotlin/", "okhttp3/",
              "retrofit2/", "com/google/android", "org/intellij")


def _match_kind(key):
    k = key.lower()
    for w in CURRENCY_KEYWORDS:
        if w in k:
            return "currency"
    for w in SECONDARY_KEYWORDS:
        if w in k:
            return "resource"
    for w in STAT_KEYWORDS:
        if w in k:
            return "stat"
    return None


def scan_currencies(root, max_hits=120):
    """Find every SharedPreferences-style read of a currency-like key."""
    hits = []
    seen = set()

    def add(kind, key, file, line, method, invoke, snippet):
        sig = (kind, key, file, line)
        if sig in seen:
            return
        seen.add(sig)
        hits.append({"kind": kind, "key": key, "file": file, "line": line,
                     "method": method or "", "invoke": invoke or "",
                     "snippet": snippet[:180]})

    # 1) smali: getInt/getLong/... ("coins")
    smali = os.path.join(root, "smali")
    if os.path.isdir(smali):
        for r, _d, files in os.walk(smali):
            rel_dir = r.replace(os.sep, "/")
            if any(s in rel_dir for s in SKIP_SMALI):
                continue
            for fn in files:
                if not fn.endswith(".smali"):
                    continue
                p = os.path.join(r, fn)
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        lines = f.readlines()
                except OSError:
                    continue
                cur_method = ""
                pending = {}      # register -> (key, const_line)
                for i, line in enumerate(lines, 1):
                    mm = METHOD_RE.match(line)
                    if mm:
                        cur_method = mm.group(1)
                        pending = {}
                        continue
                    cm = CONST_STR_RE.search(line)
                    if cm:
                        pending[cm.group(1)] = (cm.group(2), i)
                        if len(pending) > 12:
                            # keep it small — oldest regs evicted
                            pending = dict(list(pending.items())[-8:])
                        continue
                    im = READ_INVOKE_RE.search(line)
                    if not im:
                        continue
                    regs = [r.strip() for r in im.group(1).split(",")
                            if r.strip()]
                    key = None
                    key_line = 0
                    for reg in reversed(regs):     # string arg is last param
                        if reg in pending:
                            key, key_line = pending[reg]
                            break
                    if key is None:
                        continue
                    kind = _match_kind(key)
                    if not kind:
                        continue
                    # context: const-string line + invoke + following move-result
                    nxt = ""
                    for j in range(i, min(i + 3, len(lines))):
                        if lines[j].strip():
                            nxt = lines[j].strip()
                            break
                    snippet = (f"{lines[key_line-1].strip()}  |  "
                               f"{line.strip()}  |  {nxt}")
                    add(kind, key, rel, i, cur_method, im.group(2), snippet)
                    if len(hits) >= max_hits:
                        return hits

    # 2) res/xml preference keys
    res = os.path.join(root, "res")
    if os.path.isdir(res):
        for r, _d, files in os.walk(res):
            for fn in files:
                if not fn.endswith(".xml"):
                    continue
                p = os.path.join(r, fn)
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                txt = _read(p, 100000)
                for km in re.finditer(r'android:key="([^"]+)"', txt):
                    kind = _match_kind(km.group(1))
                    if kind:
                        line = txt[:km.start()].count("\n") + 1
                        add(kind, km.group(1), rel, line, "pref",
                            "Preference", km.group(0))
                        if len(hits) >= max_hits:
                            return hits

    # 3) assets JSON/config keys
    assets = os.path.join(root, "assets")
    if os.path.isdir(assets):
        for r, _d, files in os.walk(assets):
            for fn in files:
                if not fn.lower().endswith((".json", ".txt", ".cfg", ".ini",
                                            ".xml", ".lang", ".properties")):
                    continue
                p = os.path.join(r, fn)
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                txt = _read(p, 300000)
                if not txt:
                    continue
                for km in re.finditer(
                        r'"([A-Za-z0-9_\- ]*(?:%s)[A-Za-z0-9_\- ]*)"\s*:'
                        % "|".join(CURRENCY_KEYWORDS[:14]), txt, re.I):
                    kind = _match_kind(km.group(1)) or "currency"
                    line = txt[:km.start()].count("\n") + 1
                    add(kind, km.group(1), rel, line, "asset", "json-key",
                        km.group(0)[:160])
                    if len(hits) >= max_hits:
                        return hits

    return hits


def patch_recipe(hit):
    """Exact smali insertion recipe for making one read unlimited.
    Returns instructions the agent (or a helper) must apply."""
    inv = hit.get("invoke", "")
    return {
        "key": hit["key"],
        "file": hit["file"],
        "line": hit["line"],                # the invoke line
        "insert_after_line": hit["line"],   # move-result is the next insn
        "rules": {
            "getInt": "const <reg>, 0x7fffffff",
            "getLong": "const-wide <reg>, 0x7fffffffffffffffL",
            "getFloat": "const <reg>, 0x4a23f2c0   # ≈ 1e6.0f bit pattern",
            "getString": None,   # numeric-string keys: patch the writer instead
            "getBoolean": None,
        }.get(inv, "const <reg>, 0x7fffffff"),
        "note": ("The hit line is the invoke. Its move-result[-wide] is the "
                 "very next instruction — insert ONLY one const line right "
                 "after that move-result, targeting the SAME register "
                 "<reg>. Insert-only; change nothing else."),
    }


def probe(root):
    """Full game + currency probe (one tool call)."""
    game = detect_game(root)
    currencies = scan_currencies(root)
    by_kind = {"currency": [], "resource": [], "stat": []}
    for c in currencies:
        by_kind.setdefault(c["kind"], []).append(c)
    return {
        "game": game,
        "currencies": by_kind.get("currency", [])[:40],
        "resources": by_kind.get("resource", [])[:30],
        "stats": by_kind.get("stat", [])[:20],
        "totals": {k: len(v) for k, v in by_kind.items()},
        "read_sites_total": len(currencies),
        "summary": (
            f"{'GAME' if game['is_game'] else 'APP'} "
            f"(confidence {game['confidence']}%, engine {game['engine']}) — "
            f"{len(by_kind.get('currency', []))} currency read site(s), "
            f"{len(by_kind.get('resource', []))} resource(s), "
            f"{len(by_kind.get('stat', []))} stat key(s)"
        ),
        "next": ("Patch currency reads per the GAME MODDING rules in your "
                 "system prompt, then check_app + build."
                 if by_kind.get("currency") else
                 "No currency reads found — for games check assets/JSON or "
                 "report honestly what exists."),
    }
