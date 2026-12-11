#!/usr/bin/env python3
"""APK Agent Studio — launcher.
Usage:
  python run.py                 # start on http://127.0.0.1:8765 and open browser
  python run.py --port 9000
  python run.py --host 0.0.0.0  # expose on LAN / preview
  python run.py --no-browser
"""
import argparse
import os
import subprocess
import sys
import time
import webbrowser

BASE = os.path.dirname(os.path.abspath(__file__))


def ensure_deps():
    missing = []
    for mod, pkg in (("flask", "flask"), ("requests", "requests")):
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"[setup] Installing: {', '.join(missing)} ...")
        subprocess.call([sys.executable, "-m", "pip", "install", "--quiet"] + missing)


def main():
    ap = argparse.ArgumentParser(description="APK Agent Studio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    ensure_deps()
    sys.path.insert(0, BASE)

    from server.app import create_app
    application = create_app()

    url = f"http://{args.host}:{args.port}"
    print("=" * 62)
    print("  APK AGENT STUDIO")
    print(f"  UI:      {url}")
    print("  Controls: drag & drop APK -> AGENT | APP tabs")
    print("  Settings: gear icon, bottom-right corner")
    print("=" * 62)

    if not args.no_browser:
        threading_mod = __import__("threading")

        def _open():
            time.sleep(1.2)
            try:
                webbrowser.open("http://127.0.0.1:%d" % args.port)
            except Exception:
                pass
        threading_mod.Thread(target=_open, daemon=True).start()

    application.run(host=args.host, port=args.port, threaded=True,
                    debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
