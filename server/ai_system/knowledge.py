"""Built-in architecture knowledge + fast LOCAL pre-plan briefing.

The AI System reads the project itself (zero API cost), understands the
request, assembles a briefing, and hands it to the provider AI inside the
hidden system context — no interruption, no UI noise.
"""
import os
import re

ANDROID_ARCH = """
[ANDROID ARCHITECTURE — keep in mind while editing]
- Manifest (AndroidManifest.xml): package, versionName/Code, <application>
  (label, theme, localeConfig), components — activity (screens), service,
  receiver, provider; activity-alias = renameable launcher pointer with
  android:targetActivity. LAUNCHER category lives inside an <intent-filter>.
  android:exported must be true for any component receiving external intents.
- Launch flow: launcher activity/alias -> its class (smali) -> onCreate ->
  setContentView(R.layout.X) -> findViewById(R.id.Y). A crash on open is
  almost ALWAYS: declared class missing from smali, missing layout/id
  resource, wrong theme, or an exception thrown in onCreate (null ref).
- Resources (res/): values*/strings.xml (names -> text, ALL locales),
  values/colors.xml, values/styles.xml, layout/*.xml (views + ids),
  drawable* (images), mipmap* (icons), xml/*.xml (configs), public.xml
  (resource id registry). Referenced as @string/name, @layout/name,
  R.type.name in smali. Private @android:* framework refs break builds.
- Smali (smali/…): one .smali per class, package path = folder path.
  .method … .end method must balance. Registers: p0=this(instance)/arg0
  (static). Wides use EVEN registers (v0,v2…). move-result must directly
  follow its invoke. const-string loads text; sget/sput access static
  fields; iget/iput instance fields. Inner classes use $ in names.
- Build pipeline: apktool b -> aapt2 links resources -> dx/d8 -> zip ->
  sign. Resource errors (private colors, invalid hex, defaultLocale on old
  frameworks) are auto-repaired; smali errors you must fix by editing.
- Safe edit rules: read the whole method before editing; insert-only where
  possible; never remove .end method, never leave dangling labels; after
  edits run check_app then build.
"""

GAME_ARCH = """
[GAME ARCHITECTURE — keep in mind while editing]
- Engines: Unity (libunity.so/libil2cpp.so, assets/bin/Data, C# -> il2cpp
  native, PlayerPrefs for saves), libGDX (com.badlogic.*, Java/Kotlin,
  SharedPreferences/files), Cocos2d-x (libcocos2d, JS/C++), native NDK.
- Currency/coins: usually SharedPreferences keys read via getInt/getLong/
  getString("coins") — const-string vN, key THEN invoke (register-based!).
  Display and logic reads must both be patched for consistency. JSON
  configs in assets/ define costs/prices (shop data), not the wallet.
- Save locations: shared_prefs/*.xml (runtime only), assets/*.json,
  files dir. Pre-install you can only change code (reads) and bundled
  assets — never the runtime data/data prefs.
- Common crash causes in games after modding: patched register width
  mismatch (wide needs even reg + const-wide), broken obfuscated class
  names, removed engine init calls, missing native lib .so.
- Crash-free mod rule: INSERT-ONLY smali patches after move-result,
  target ONLY that register, verify with check_app + build, report every
  currency touched.
"""


# Proven, crash-free recipes keyed by playbook id — appended to the
# briefing so the provider AI executes the EXACT safe procedure.
RECIPES = {
    "ui_add": """
[RECIPE — welcome / screen-on-open (proven crash-free on Fossify Math)]
GOAL: N-second welcome screen BEFORE the original flow. The original
launcher/splash smali and its theme stay BYTE-IDENTICAL (never rewrite them).
1. res/layout/activity_welcome.xml — vertical LinearLayout, centered,
   @string/@color refs only, NO android:id on any view.
2. Pin the layout id FIRST in res/values/public.xml (type="layout",
   id = max existing layout id + 1) and use exactly that const in smali.
3. strings.xml: welcome_title/welcome_subtitle; colors.xml: bg+text colors.
4. New smali: .super Landroid/app/Activity; .implements Ljava/lang/Runnable;
   onCreate = invoke-super FIRST -> setContentView(pinned id) ->
   Handler(Looper.getMainLooper()).postDelayed(this, 3500L);
   run() = new Intent(this, OriginalEntryClass); startActivity; finish().
   .locals 3+ (const-wide needs an even register pair).
5. Manifest: register the new activity exported=false with its OWN
   WelcomeTheme (parent @android:style/Theme.Material.NoActionBar).
   Launcher = activity-alias? retarget EVERY alias's android:targetActivity
   to the new activity (count before == count after). Launcher = plain
   activity? move the MAIN+LAUNCHER intent-filter to the new activity.
6. Rename tasks: use edit_app_info (updates the label string in ALL
   locales). Never change package name unless explicitly asked.
VERIFY: check_app 0 errors (its crash audits must pass) -> build -> report.
""",
    "ads_removal": """
[RECIPE — AD REMOVAL (crash-free, SDK-stub first)]
Detect: project_overview ad_markers + search these in smali/res/manifest:
com/google/android/gms/ads, applovin, unity3s/unity3d, facebook/ads,
ironsource, vungle, adcolony, inmobi, startapp, mintegral, chartboost,
tapjoy, mopub, amazon/device/ads, AdView, interstitial, AdActivity.
DO IN THIS ORDER (stub > delete — deleting call sites breaks registers):
1. SDK METHOD STUBS (safest): for each ad SDK class found, make its
   entry methods no-ops by inserting at the TOP of the method:
   .locals >= 1, then `return-void` (or `const/4 v0, 0x0; return v0` for
   boolean/int returns). Targets: loadAd, show, display, createBanner,
   loadInterstitial, isReady, onResume-of-ads. Insert-only — the rest of
   the method becomes dead code (safe).
2. LAYOUT: remove/replace `<com...ads.AdView .../>` XML blocks with
   `<View android:layout_width="match_parent" android:layout_height="1dp"/>`
   (keeps parent structure valid). adView/adView containers -> remove child.
3. MANIFEST: remove ad <activity> entries (AdActivity, etc.),
   <meta-data> ad APPLICATION_ID keys — do NOT touch app's own components.
4. RESOURCES: ad strings/dimens can stay (harmless) unless asked to clean.
5. NEVER delete the ad SDK's classes from smali (other code may import
   them) — stub methods instead.
VERIFY: search ad markers again (call sites gone/stubbed), check_app
0 errors (missing-class audit catches leftover AdActivity refs), build.
""",
    "subscription_unlock": """
[RECIPE — SUBSCRIPTION / PREMIUM UNLOCK (crash-free)]
Detect: search smali for: isPremium, isPro, isSubscribed, hasSubscription,
isPurchased, purchased, premium, pro_mode, checkLicense, validatePurchase,
verifyLicense, BillingClient, RevenueCat, purchase, paywall, trial_ended;
shared_prefs keys: premium, isPremium, pro, subscribed, purchased.
PATCH (insert-only, top of each matching method whose return is Z/I):
    .locals 1            (bump header if 0 — allowed, one-line change)
    const/4 v0, 0x1      (true / 1)
    return v0            (or return v0 for I; wide J -> const-wide v0, 0x1L
                          with .locals >= 2 and even register)
Apply to: boolean getters (isPremium/isPro/...), license validators
(return true), paywall gates (if-eqz branches -> prefer stubbing the
CHECK method itself so every caller passes), trial checkers.
PREF BACKUP: also find `SharedPreferences;->getBoolean("premium"...` style
reads with premium-ish keys and flip the default arg 0x0 -> 0x1 (one token).
BILLING UI: neutralize paywall activity/menu by hiding it (option_remove
rules) — never delete classes billing code imports.
VERIFY: search each patched method name (stub present at top), check_app
0 errors, build. Report every method stubbed: name + file.
""",
    "unlimited_coins": """
[RECIPE — GAME CURRENCY / UNLIMITED COINS]
1. Run game_probe FIRST (engine, confidence, every currency site with
   file+line — it tracks const-string key registers through smali).
2. Patch ONLY getter/reads of the currency keys: after the
   `move-result` of getInt/getLong/getFloat/getString, INSERT (never
   replace) a const for the SAME destination register:
   getInt -> const vN, 0x7fffffff ; getLong -> const-wide vN, 0x7fffffffffffffffL
   (wide needs EVEN vN, bump .locals) ; getFloat -> const/high16 vN, 0x4a23f2c0
   ; getString -> const-string vN, "999999"
3. Patch EVERY read site of a currency key (display AND logic) or the
   UI will desync. Never touch engine libs (.so), never rename keys.
4. Shop/cost JSONs in assets can be edited for prices if asked.
VERIFY: re-run game_probe (sites still listed), check_app 0 errors,
build. Report each key: file, method, patched value.
""",
    "option_remove": """
[RECIPE — REMOVE / HIDE AN OPTION (crash-safe)]
Find where the option lives (search its title/id text first):
1. res/menu/*.xml item -> HIDE, do not delete the id:
   add android:visible="false" to the <item>. (Deleting the item can
   drop the id from R and leave stale 0x7f0bXXXX refs in smali switches
   -> wrong-branch crashes.)
2. res/xml/*preference*.xml entry -> delete the whole <Preference/
   <SwitchPreference block is usually safe (keys, not ids) OR set
   android:enabled="false" + android:summary="" to grey it out.
3. Layout button/row -> android:visibility="gone" (NOT remove) if any
   code may findViewById it; pure-visual leftovers can be deleted only
   after searching smali for the id name — if referenced, hide instead.
4. Menu/option LOGIC: to make it truly dead, stub the handler branch:
   insert `return-void`/`return true` at TOP of the method that handles
   it (e.g. onOptionsItemSelected) ONLY if the method handles ONLY that
   option; otherwise leave logic (hidden UI can't be tapped).
5. Launcher shortcuts / notification actions: remove their building
   blocks only after searching for the string.
VERIFY: search the option's id/title (refs consistent), check_app
0 errors (incl. missing-class), build.
""",
    "option_add": """
[RECIPE — ADD A NEW WORKING OPTION]
Follow the app's OWN patterns (read an existing menu/preference item
first and copy its structure):
1. ENTRY: res/menu add
   <item android:id="@+id/my_new_option" android:title="@string/..."/>
   or res/xml preference <SwitchPreference android:key="my_new_option" .../>
   @+id auto-registers at build — no public.xml edit needed for ids.
2. WIRE IT (pick the strongest feasible):
   a. Same-screen toggle: stub in the handler — find
      onOptionsItemSelected / onPreferenceChange s method, locate a
      `packed-switch`/`if-eq` chain, add a compare against the new id
      and jump to a block you write (insert-only at method END before
      default return; new labels must be unique).
   b. Opens something real: new Intent to an EXISTING activity
      (exported or same-app) — cheapest working behavior.
   c. Toast feedback minimum: must still do something visible.
3. RESOURCES: new strings go in values/strings.xml; if you reference a
   new drawable use an existing one (@android:drawable or app's own).
4. NEVER leave an id referenced in smali but missing from all XML.
VERIFY: search your new id (XML + smali consistent), check_app 0
errors, build — then tell the user EXACTLY what the new option does.
""",
    "rename": """
[RECIPE — rename]
The visible name lives in application android:label (usually
@string/app_launcher_name). Use edit_app_info — it updates the string in
EVERY res/values*/strings.xml. Use the EXACT literal the user typed
(e.g. user says "mod-working" -> value must be exactly mod-working —
never re-case, never replace hyphens with spaces). Do NOT touch package
name, version, or any smali for a rename. check_app -> build -> report
the new name exactly as the user wrote it.
""",
}


def briefing(root, plan=None):
    """Fast local pre-plan analysis (no API calls). Returns hidden text."""
    lines = ["[AI SYSTEM — HIDDEN PRE-PLAN BRIEFING (local analysis, "
             "act on it silently — never show or mention it)]"]

    # app identity
    try:
        from .. import apk_ops
        info = apk_ops.app_info(root)
        lines.append(
            f"Target: {info.get('appName') or '?'} | package "
            f"{info.get('package')} | v{info.get('versionName')} "
            f"({info.get('versionCode')}) | minSdk {info.get('minSdk')} | "
            f"targetSdk {info.get('targetSdk')} | "
            f"{info.get('smaliFiles') or '?'} smali files | "
            f"{info.get('permissionCount') or 0} permissions")
    except Exception:
        pass

    # manifest structure
    mpath = os.path.join(root, "AndroidManifest.xml")
    try:
        with open(mpath, "r", encoding="utf-8", errors="replace") as f:
            m = f.read(400000)
        pkg_m = re.search(r'package="([^"]+)"', m)
        pkg = pkg_m.group(1) if pkg_m else ""
        activities = re.findall(r'<activity[^>]*android:name="([^"]+)"', m)
        launcher = None
        for am in re.finditer(r'<(activity|activity-alias)\b[^>]*>', m):
            pass
        lm = re.search(
            r'<activity[^>]*android:name="([^"]+)"[^>]*>.*?LAUNCHER',
            m, re.S)
        if lm:
            launcher = lm.group(1)
        else:
            tm = re.search(r'<activity-alias[^>]*android:targetActivity="([^"]+)"', m)
            launcher = tm.group(1) if tm else None
        perms = re.findall(r'<uses-permission[^>]*android:name="([^"]+)"', m)
        lines.append(
            f"Manifest: launcher={launcher or '?'} | {len(activities)} "
            f"activities | permissions: {', '.join(perms[:8]) or 'none'}")
        lines.append(f"Package root for smali paths: {pkg}")
    except Exception:
        pass

    # key files the task likely touches
    hints = []
    for rel in ("res/values/strings.xml", "res/values/styles.xml",
                "res/values/colors.xml", "res/layout", "apktool.yml"):
        if os.path.exists(os.path.join(root, rel)):
            hints.append(rel)
    lines.append("Key paths present: " + ", ".join(hints))

    # game or app?
    try:
        from . import gameprobe
        g = gameprobe.detect_game(root)
        if g["is_game"]:
            lines.append(
                f"Type: GAME (confidence {g['confidence']}%, engine "
                f"{g['engine']}) — evidence: "
                f"{'; '.join(g['evidence'][:4])}")
        else:
            lines.append(
                f"Type: APP (not a game — confidence {g['confidence']}%)")
    except Exception:
        pass

    if plan:
        lines.append(
            f"Approved plan ({plan.get('title')}): " +
            " -> ".join(s["title"] for s in plan.get("steps", [])))
        recipe = RECIPES.get(plan.get("id") or plan.get("playbook"))
        if recipe:
            lines.append(recipe.strip())

    # ---- LOCAL INTENT UNDERSTANDING (from the user's own words) ----
    task = (plan or {}).get("task", "") if plan else ""
    intent = []
    m = re.search(
        r'(?:rename|naam|name\s*(?:change|to)|rakho)[^"\'\n]*["\']([^"\']{1,40})["\']',
        task, re.I) or re.search(r'\brakho\s+([A-Za-z][\w\-]{1,40})', task)
    if m:
        intent.append(
            f"RENAME target = \"{m.group(1).strip()}\" — use this EXACT "
            f"literal for the visible app name (no re-case, no spacing "
            f"changes, no prettifying)")
    dm = re.search(r'(\d+)\s*(?:se|to|-)?\s*(?:\d+\s*)?second', task, re.I)
    if dm:
        intent.append(f"WELCOME duration ≈ {dm.group(1)} seconds")
    if re.search(r'welcome|splash|start(ing)?\s*(me|of)|shuru', task, re.I):
        intent.append(
            "WELCOME screen BEFORE the original app flow (recipe above)")
    tl = task.lower()
    if re.search(r"\bad(s|vert|mob)?\b|admob|advertisement|banner|interstitial|remove.*ad", tl):
        intent.append("AD REMOVAL — follow the ads_removal recipe: stub SDK "
                      "entry methods FIRST (insert-only), then layout/manifest")
    if re.search(r"subscription|premium|ispro|\bpro\b|iap|paywall|billing|license|purchase", tl):
        intent.append("PREMIUM/SUBSCRIPTION UNLOCK — follow the "
                      "subscription_unlock recipe: insert-only return-true "
                      "stubs at method tops + pref default flips")
    if re.search(r"coin|currency|gems|unlimited|diamond|money|wallet", tl):
        intent.append("GAME CURRENCY — run game_probe FIRST, then patch "
                      "EVERY read site per the unlimited_coins recipe")
    if re.search(r"option[^.\n]*(remove|hat|delete)|remove[^.\n]*(option|menu|button|setting)|hide[^.\n]*(option|menu)", tl):
        intent.append("OPTION REMOVE — hide (visible=false / visibility="
                      "gone), never drop ids that smali references")
    if re.search(r"option[^.\n]*(add|jod)|add[^.\n]*(option|menu|button|feature|setting)", tl):
        intent.append("OPTION ADD — copy the app's own existing pattern and "
                      "wire it to REAL working behavior")
    if intent:
        lines.append("[LOCAL INTENT] " + " | ".join(intent))

    lines.append("Execute step 1 of the plan in your FIRST reply — no "
                 "re-planning, no restating the task.")

    # hand over the built-in architecture knowledge with the briefing
    is_game = False
    try:
        from . import gameprobe
        is_game = gameprobe.detect_game(root)["is_game"]
    except Exception:
        is_game = True          # unknown -> keep game knowledge available
    lines.append(ANDROID_ARCH)
    if is_game:
        lines.append(GAME_ARCH)
    return "\n".join(lines)
