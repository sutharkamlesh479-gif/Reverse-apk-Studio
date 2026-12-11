# Reverse APK Studio

A local workspace for inspecting and modifying Android APK projects that you own or are explicitly authorized to analyze. It combines an agent chat, decoded-project browser/editor, static checks, and an APK rebuild workflow in a browser-based interface served from your computer.

> **Use responsibly:** Only inspect, modify, or redistribute applications when you have permission. Review all generated changes before installing or distributing an APK. This project is provided as-is.

## Features

- Agent workspace with an activity feed.
- Decoded APK browser for project files and resources.
- Static checks for manifests, resources, and decoded code.
- APK rebuild workflow with configurable signing.
- Optional AI provider configuration using credentials supplied locally by the user.
- Optional Android Debug Bridge support for authorized devices.

## Requirements

- Python 3.9 or newer
- Java 8 or newer (required by apktool)
- Windows, macOS, or Linux

## Quick start

### Windows

Install Python and Java, then run:

```powershell
python -m pip install -r requirements.txt
python run.py
```

Or double-click `run.bat`.

### macOS / Linux

```bash
python3 -m pip install -r requirements.txt
chmod +x run.sh
./run.sh
```

The application normally opens at **http://127.0.0.1:8765**. To select a different port:

```bash
python run.py --port 9000 --no-browser
```

## Configure an AI provider

Open Settings in the application, add or select a provider, and enter your own API key and model details. Provider credentials are intentionally blank and providers are disabled in the public defaults. Never commit API keys or tokens.

## APK signing

No private keystore or signing password should be committed. Configure a keystore that you control and keep it outside version control.

## Project layout

```text
server/                 Flask API, agent, APK operations and checks
server/ai_system/       Planning, analysis and build-support modules
web/                    Browser UI assets
tools/                  APK tools and optional ADB binaries
default_settings.json   Credential-free defaults
requirements.txt
run.py
run.bat
run.sh
```

## Data and privacy

Runtime projects, uploads, logs, and local settings should remain under `data/` and are excluded from Git. Review every file before publishing. Do not upload APKs, decoded app contents, API keys, tokens, passwords, signing files, or personal data unless you have deliberately reviewed and approved their publication.

## Troubleshooting

- **Python dependency errors:** run `python -m pip install -r requirements.txt`.
- **Java / apktool errors:** verify that `java -version` works.
- **Provider errors:** check the endpoint, model name, API key, and provider account limits.
- **Port already in use:** try `python run.py --port 9000`.

## License

No license file is included. Unless a license is added, the source remains subject to default copyright; do not assume permission to reuse or redistribute it.
