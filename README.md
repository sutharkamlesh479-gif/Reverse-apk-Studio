# Reverse APK Studio

A local desktop-friendly workspace for inspecting and modifying Android APK projects you own or are authorized to analyze. It combines an agent chat, decoded-project browser/editor, static checks, and APK rebuild workflow in a browser-based interface served from your computer.

> **Use responsibly:** Only inspect, modify, or redistribute applications for which you have permission. This project is provided as-is; review all generated changes before installing or distributing an APK.

## Features

- **Agent workspace:** interact with the project assistant and view its activity feed.
- **Decoded APK browser:** import an APK, browse decoded files, and edit project text/resources.
- **Project checks:** run static checks on manifest, resources, and decoded code.
- **Build workflow:** rebuild and sign an APK after reviewing changes and configuring a signing identity.
- **Provider settings:** configure supported OpenAI-compatible or Google AI endpoints with your own API keys. Provider credentials are not included in this repository.
- **Optional Android device support:** the bundled Android Debug Bridge tools can communicate with a device when USB debugging is enabled and the device is authorized.

## Requirements

- Python 3.9 or newer
- Java 8 or newer (required by apktool)
- Windows, macOS, or Linux

The `tools/` directory contains the APK tooling used by the application.

## Quick start

### Windows

1. Install Python and Java.
2. Open this folder in File Explorer.
3. Double-click `run.bat`, or run:

```powershell
python run.py
```

### macOS / Linux

```bash
chmod +x run.sh
./run.sh
```

The application normally opens at **http://127.0.0.1:8765**. To choose another port or suppress automatic browser launch:

```bash
python run.py --port 9000 --no-browser
```

Install dependencies manually if needed:

```bash
python -m pip install -r requirements.txt
```

## Configure an AI provider

1. Start the application and open Settings (gear icon).
2. Add or select a provider.
3. Enter the provider's API key and model details.
4. Test the connection, then save.

All providers are disabled by default in the public repository. Keep API keys in the application's local settings only; never commit them.

## APK signing

No private keystore or signing password is distributed in this repository. Configure a keystore you control before using signed-build features. Keep the keystore and its passwords outside version control.

## Project layout

```text
Reverse-APK-STUDIO/
├── server/                 # Flask API, agent, APK operations and checks
│   └── ai_system/          # Planning, analysis and build-support modules
├── web/                    # Browser UI assets
├── tools/                  # APK tools and optional ADB binaries
├── default_settings.json   # Safe, credential-free defaults
├── requirements.txt
├── run.py
├── run.bat
└── run.sh
```

## Data and privacy

Runtime projects, uploads, logs, and local settings are stored under `data/` and are excluded from Git. Do not upload APKs, decoded app contents, API keys, tokens, passwords, signing files, or personal data unless you have reviewed and intentionally chosen to publish them.

## Troubleshooting

- **Python dependency errors:** run `python -m pip install -r requirements.txt`.
- **Java / apktool errors:** verify that `java -version` works in your terminal.
- **Provider errors:** check the endpoint, model name, API key, and provider account limits in Settings.
- **Port already in use:** start with `python run.py --port 9000`.

## License

No license file is currently included. Unless a license is added, the source remains subject to its default copyright; do not assume permission to redistribute or reuse it.
