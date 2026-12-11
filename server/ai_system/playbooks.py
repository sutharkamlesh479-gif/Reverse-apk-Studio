"""Task playbooks: ready-made plans for the most common jobs, which the
Planner adapts to the SPECIFIC app (paths, package, existing structure).

Each playbook = keyword match + ordered steps (worker, title, match-kw)
that drive the live mission-plan checklist in the UI.
"""

# step: (worker_id, title, [keywords that tool activity must touch to mark it])
# keywords are matched case-insensitively against tool name+args text.

PLAYBOOKS = [
    {
        "id": "ads_removal",
        "title": "Remove ads from the app",
        "match": [r"\bads?\b", r"\badmob\b", r"advertisement", r"banner",
                  r"interstitial", r"ad free", r"adfree", r"remove.*ad",
                  r"applovin", r"unity ads", r"ad SDK"],
        "steps": [
            ("planner", "Analyze app & locate ad SDKs", ["overview", "search", "list_files", "get_app_info"]),
            ("ads", "Map ad components: layouts, smali, manifest", ["search", "read_file"]),
            ("ads", "Remove/disable ad views & calls safely", ["write_file", "run_command"]),
            ("resource", "Clean manifest ad activities/meta-data", ["AndroidManifest"]),
            ("optimize", "Remove leftover ad resources/strings", ["write_file", "search"]),
            ("checker", "Crash-risk check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "ui_add",
        "title": "Add new UI to the app",
        "match": [r"welcome", r"\bui\b.*add", r"add.*ui", r"add.*screen",
                  r"add.*activity", r"splash", r"new (screen|ui|page)",
                  r"landing", r"start(ing)? screen", r"show.*on open"],
        "steps": [
            ("planner", "Analyze app structure & entry points", ["overview", "get_app_info", "list_files"]),
            ("ui", "Design layout + strings + colors", ["res/layout", "res/values", "write_file"]),
            ("code", "Create activity smali (crash-safe)", ["smali", "write_file"]),
            ("resource", "Register activity in manifest & wire launcher", ["AndroidManifest", "write_file"]),
            ("strings", "Apply app name / visible text changes", ["strings", "edit_app_info"]),
            ("checker", "Crash-risk check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "rename",
        "title": "Rename app / change name",
        "match": [r"rename", r"app name", r"name change", r"chang\w* name",
                  r"rename.*(app|game)", r"new name"],
        "steps": [
            ("planner", "Find where the name lives", ["overview", "get_app_info", "search"]),
            ("strings", "Update label across ALL locales", ["edit_app_info", "strings"]),
            ("resource", "Verify manifest label/icon refs", ["AndroidManifest"]),
            ("checker", "Check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "rebrand",
        "title": "Rebrand: icon / visuals",
        "match": [r"icon", r"logo", r"rebrand", r"change.*theme",
                  r"app icon", r"launcher icon"],
        "steps": [
            ("planner", "Locate current icon/theme assets", ["overview", "search"]),
            ("assets", "Replace icon assets (all densities)", ["mipmap", "drawable", "write_file"]),
            ("ui", "Align theme colors/styles", ["styles", "colors", "write_file"]),
            ("checker", "Check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "version",
        "title": "Change version / build info",
        "match": [r"version", r"versioncode", r"versionname"],
        "steps": [
            ("planner", "Read current versions", ["get_app_info"]),
            ("resource", "Apply version change in manifest", ["edit_app_info"]),
            ("checker", "Check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "permissions",
        "title": "Permissions / security pass",
        "match": [r"permission", r"tracking", r"privacy", r"remove.*access",
                  r"exported"],
        "steps": [
            ("planner", "Audit manifest permissions & components", ["overview", "AndroidManifest"]),
            ("security", "Remove dangerous/tracking permissions", ["AndroidManifest", "write_file"]),
            ("security", "Harden exported components", ["AndroidManifest", "write_file"]),
            ("checker", "Check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "clean",
        "title": "Clean / optimize the app",
        "match": [r"clean", r"optimi[sz]e", r"remove unused", r"shrink",
                  r"debloat", r"remove.*junk"],
        "steps": [
            ("planner", "Survey unused resources & dead code", ["overview", "search", "list_files"]),
            ("optimize", "Remove unused resources/strings/assets", ["write_file", "run_command"]),
            ("optimize", "Remove dead smali where safe", ["smali", "write_file"]),
            ("checker", "Check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "unlimited_coins",
        "title": "Unlimited coins / currency mod",
        "match": [r"coin", r"\bgem", r"diamond", r"unlimited", r"infinite",
                  r"currency", r"\bgold\b", r"\bmoney\b", r"cheat", r"hack",
                  r"free purchase", r"max.*resource", r"diagmod", r"mod menu"],
        "steps": [
            ("planner", "game_probe: game/app? engine? currency reads?", ["game_probe"]),
            ("planner", "Analyze chosen currency read sites", ["search", "read_file"]),
            ("code", "Patch reads → unlimited values (insert-only)", ["smali", "write_file"]),
            ("checker", "Crash-risk check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "subscription_unlock",
        "title": "Remove subscription / unlock premium",
        "match": [r"subscription", r"premium", r"\bpro\b.*(unlock|remove|free)",
                  r"unlock.*(pro|premium|premium)", r"iap", r"in.?app purchase",
                  r"paid feature", r"remove.*(pay|purchase|billing)",
                  r"license check", r"money wall", r"paywall"],
        "steps": [
            ("planner", "Locate billing / license / premium checks", ["overview", "search", "get_app_info"]),
            ("code", "Find isPro/subscription/purchase methods & prefs", ["search", "read_file"]),
            ("code", "Stub premium checks to always pass (crash-safe)", ["write_file", "run_command"]),
            ("resource", "Neutralize billing UI / paywall screens if present", ["write_file", "search"]),
            ("checker", "Crash-risk check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "option_remove",
        "title": "Remove an option / menu item / feature",
        "match": [r"option (remove|hat|delete|hata)", r"remove (the )?option",
                  r"menu (item )?remove", r"hide (the )?(option|menu|button)",
                  r"remove (the )?(menu|button|setting|tab|feature)",
                  r"disable (the )?(option|feature|setting)", r"hatao", r"hatana"],
        "steps": [
            ("planner", "Locate where the option lives (menu/xml/layout/smali)", ["overview", "search", "list_files"]),
            ("ui", "Hide/remove the option at its source", ["write_file", "run_command"]),
            ("resource", "Keep ids registered so code refs stay safe", ["res/menu", "res/xml", "AndroidManifest"]),
            ("checker", "Crash-risk check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "option_add",
        "title": "Add a new working option / feature",
        "match": [r"option (add|jodo|daalo)", r"add (an? )?(option|menu|button|setting|feature|tab)",
                  r"new (menu|option|button|setting)", r"enable (the )?(option|feature)",
                  r"jodo", r"add.*shortcut"],
        "steps": [
            ("planner", "Analyze existing option/menu patterns in the app", ["overview", "search", "list_files"]),
            ("ui", "Create the new option entry (menu/xml/layout)", ["write_file"]),
            ("code", "Wire it to real working behavior (handler/intent)", ["smali", "write_file"]),
            ("resource", "Register ids/resources so build stays clean", ["public.xml", "AndroidManifest"]),
            ("checker", "Crash-risk check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
    {
        "id": "custom",
        "title": "Custom feature / modification",
        "match": [r"custom", r"add feature", r"mod\b", r"patch", r"hack",
                  r"chang\w+ (the )?(app|game)", r"make .* work"],
        "steps": [
            ("planner", "Analyze app & design the change", ["overview", "get_app_info", "search"]),
            ("code", "Implement the change (smali/resources)", ["write_file"]),
            ("resource", "Wire manifest/resources if needed", ["AndroidManifest"]),
            ("checker", "Check + auto-fix", ["check_app"]),
            ("builder", "Build, sign & verify output APK", ["build_apk"]),
        ],
    },
]

GENERIC_STEPS = [
    ("planner", "Analyze app structure", ["overview", "get_app_info", "list_files"]),
    ("planner", "Inspect the exact files to change", ["read_file", "search"]),
    ("float", "Apply the changes", ["write_file", "edit_app_info", "run_command"]),
    ("checker", "Crash-risk check + auto-fix", ["check_app"]),
    ("builder", "Build, sign & verify output APK", ["build_apk"]),
]


def pick(text):
    """Return the best-matching playbook for a task (or None)."""
    t = (text or "").lower()
    best, best_hits = None, 0
    for pb in PLAYBOOKS:
        hits = sum(1 for pat in pb["match"] if _re_search(pat, t))
        if hits > best_hits:
            best, best_hits = pb, hits
    return best


def _re_search(pat, text):
    import re
    try:
        return re.search(pat, text, re.I) is not None
    except re.error:
        return pat in text
