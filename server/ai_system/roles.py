"""Role definitions for the multi-agent AI system.

Planner plans + manages; 9 Workers each own a distinct job; the Checker
continuously validates and self-heals; the Builder proves the output APK.
"""

PLANNER = {
    "id": "planner",
    "name": "Planner",
    "emoji": "🧭",
    "duty": "Deep analysis, step planning, task decomposition, worker "
            "assignment and overall run management.",
}

WORKERS = {
    "ui": {
        "id": "ui", "name": "UI Worker", "emoji": "🎨",
        "duty": "Layouts, drawables, themes, colors, welcome/splash screens, "
                "strings for visible text — everything the user sees.",
        "focus": "res/layout, res/values (styles/colors/dimens), "
                 "res/drawable, activity smali for screens",
    },
    "code": {
        "id": "code", "name": "Smali/Code Worker", "emoji": "⚙️",
        "duty": "Logic edits, hooks, feature injection, method patches, "
                "smali-level behavior changes.",
        "focus": "smali/**, method bodies, const-string edits, "
                 "invoke/return changes",
    },
    "resource": {
        "id": "resource", "name": "Manifest/Resource Worker", "emoji": "📦",
        "duty": "AndroidManifest.xml, components, apktool.yml, resource "
                "registry, public.xml.",
        "focus": "AndroidManifest.xml, apktool.yml, res/values/public.xml",
    },
    "ads": {
        "id": "ads", "name": "Ads Worker", "emoji": "🚫",
        "duty": "Detect and remove ad SDKs (AdMob, AppLovin, Unity Ads, "
                "Facebook, IronSource, Vungle, AdColony, InMobi, StartApp, "
                "Mintegral, ChartBoost, TapJoy, custom networks): layout "
                "banners, smali calls, manifest entries — without breaking "
                "the app.",
        "focus": "res/layout ad views, smali ad packages, manifest ad "
                 "activities/meta-data, strings ad keys",
    },
    "strings": {
        "id": "strings", "name": "Strings/Localization Worker", "emoji": "🌐",
        "duty": "App names, labels, translations, locale files, rename "
                "flows across all res/values-* directories.",
        "focus": "res/values*/strings.xml, android:label, "
                 "app_launcher_name",
    },
    "assets": {
        "id": "assets", "name": "Asset/Media Worker", "emoji": "🖼️",
        "duty": "Icons, images, raw assets, sounds, fonts — replace, "
                "resize, clean.",
        "focus": "res/mipmap*, res/drawable*, assets/, res/raw",
    },
    "security": {
        "id": "security", "name": "Security/Permission Worker", "emoji": "🔐",
        "duty": "Permissions, exported components, attack-surface review, "
                "removal of dangerous/tracking permissions.",
        "focus": "uses-permission, exported flags, providers, "
                 "tracking components",
    },
    "optimize": {
        "id": "optimize", "name": "Optimization Worker", "emoji": "⚡",
        "duty": "Dead code, unused resources, size/perf cleanup, "
                "shrink noise.",
        "focus": "unused res files, unreachable smali, duplicated assets",
    },
    "float": {
        "id": "float", "name": "Float Worker", "emoji": "🔧",
        "duty": "Parallel overflow helper — takes whatever sub-task the "
                "Planner assigns when another worker is busy.",
        "focus": "as assigned by Planner",
    },
}

CHECKER = {
    "id": "checker", "name": "Checker", "emoji": "🔍",
    "duty": "Continuously validates every worker's output: static health "
            "check, crash-risk scan, resource sanity — detects errors and "
            "FIXES them itself (self-healing loop) until clean.",
}

BUILDER = {
    "id": "builder", "name": "Builder", "emoji": "🏗️",
    "duty": "Owns the build: compiles, signs with the stable studio "
            "certificate, verifies the output APK (exists, size, signed, "
            "manifest inside) before anything is handed to the user.",
}


def all_roles():
    out = [PLANNER] + list(WORKERS.values()) + [CHECKER, BUILDER]
    return out


def role_label(role_id):
    for r in all_roles():
        if r["id"] == role_id:
            return f"{r['emoji']} {r['name']}"
    return role_id
