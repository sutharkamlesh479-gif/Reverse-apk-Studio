<!-- Reverse APK Studio | Project Overview -->
<div align="center">

# 🧩 Reverse APK Studio

### ANDROID APK INSPECTION · PROJECT ANALYSIS · REVIEWED REBUILD WORKFLOWS

**A local browser-based workspace for inspecting and understanding Android application packages.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-5865F2?style=for-the-badge)](#requirements)
[![Status](https://img.shields.io/badge/Status-Experimental-orange?style=for-the-badge)](#project-status)
[![CI](https://github.com/sutharkamlesh479-gif/Reverse-apk-Studio/actions/workflows/python-checks.yml/badge.svg)](https://github.com/sutharkamlesh479-gif/Reverse-apk-Studio/actions/workflows/python-checks.yml)

*Created and developed by **Kamlesh Suthar***

[Getting Started](#getting-started) · [Architecture](docs/ARCHITECTURE.md) · [Security](SECURITY.md) · [Workflows](docs/WORKFLOWS.md)

</div>

---

## ◈ Project overview

Reverse APK Studio combines a Python/Flask service, a browser-based workspace, Android APK command-line tooling, optional ADB device support, and configurable AI-provider integrations.

It is intended for **authorized inspection and modification** of Android APKs. The application can decode a selected package, expose its project files for review, assist with analysis and edits, run available checks, and orchestrate a rebuild/signing workflow.

> [!IMPORTANT]
> Use this project only with applications and devices you own or have explicit permission to assess. An APK decoding successfully does not establish that it is safe, and a successful rebuild does not guarantee compatibility or crash-free behavior. Review every change before testing or distributing an output.

## ◈ Explore the workspace

| Area | Capabilities |
|---|---|
| **APK workspace** | Import an APK, decode it, browse project files and inspect package metadata. |
| **Agent workspace** | Ask for explanations, project analysis, and assistance with authorized changes. |
| **Editor** | Inspect and edit supported text files in the decoded project. |
| **Validation** | Run available project checks and review diagnostic output. |
| **Build pipeline** | Rebuild and sign a project using locally configured Android tooling. |
| **Device support** | Optionally detect an authorized Android device and retrieve selected installed packages through ADB. |
| **Provider settings** | Configure supported Google or OpenAI-compatible AI endpoints. |

## ◈ System architecture

```mermaid
flowchart TB
    U["👤 User"] --> UI["🌐 Browser workspace"]
    UI <-->|"HTTP API · Server-Sent Events"| API["🐍 Flask application"]
    API --> APK["APK project operations"]
    API --> AG["Agent runtime"]
    API --> PRE["Preflight checks"]
    API --> SET["Local settings"]
    API --> DEV["Optional ADB integration"]
    AG --> PLAN["Planning · analysis · verification modules"]
    AG <-->|"Configured API requests"| LLM["External AI provider"]
    APK --> DEC["apktool decode / inspect"]
    APK --> BUILD["Rebuild / signing"]
    DEV --> ADB["Android Debug Bridge"]
    DEC --> WS[("Local data workspace")]
    BUILD --> WS
    SET --> WS
```

The full mind map, component map, request lifecycle, and data boundaries are documented in **[Architecture](docs/ARCHITECTURE.md)**.

## ◈ Main workflow

```mermaid
flowchart LR
    A["Select authorized APK"] --> B["Preflight checks"]
    B --> C["Decode with apktool"]
    C --> D["Browse and inspect"]
    D --> E["Plan / review requested edits"]
    E --> F["Apply approved project changes"]
    F --> G["Run available checks"]
    G --> H["Rebuild and sign"]
    H --> I["Review output and test separately"]
```

## ◈ Technology stack

| Layer | Technology |
|---|---|
| Backend | Python, Flask, Requests |
| Frontend | HTML, CSS, JavaScript |
| APK decoding / rebuilding | Java, apktool |
| APK signing | uber-apk-signer |
| Android device integration | Android Debug Bridge (ADB) |
| AI integration | Google Gemini and OpenAI-compatible endpoints |
| Live activity | HTTP API and Server-Sent Events |

## ◈ Repository structure

```text
Reverse-apk-Studio/
├── docs/
│   ├── ARCHITECTURE.md       # Mind map, system design and data flow
│   ├── THREAT_MODEL.md       # Assets, trust boundaries and limitations
│   └── WORKFLOWS.md          # Setup, usage and troubleshooting
├── server/
│   ├── ai_system/            # Planning, analysis, checks and reports
│   ├── activity.py           # Live activity/event bus
│   ├── agent.py              # Agent run orchestration
│   ├── apk_ops.py            # Decode, inspect, edit, check and build
│   ├── app.py                # Flask routes and SSE endpoint
│   ├── phone.py              # Optional ADB integration
│   ├── preflight.py          # Host and tool checks
│   ├── providers.py          # AI provider adapters
│   ├── settings_store.py     # Local settings persistence
│   └── util.py               # Shared helpers and path utilities
├── tests/                    # Automated smoke and utility tests
├── tools/                    # apktool, signer and bundled Windows ADB
├── web/                      # Browser UI, styles and client behavior
├── .github/workflows/        # GitHub Actions checks
├── default_settings.json     # Credential-free provider defaults
├── requirements.txt
├── run.py
├── run.bat
├── run.sh
├── SECURITY.md
├── CONTRIBUTING.md
└── CHANGELOG.md
```

## ◈ Getting started

### Requirements

- Python 3.10 or newer.
- Java 8 or newer available on PATH.
- Windows, Linux, or macOS.
- ADB is optional. The repository bundles Windows ADB support; on other platforms, install Android Platform Tools separately if you need device integration.
- Internet access is needed only for installing dependencies or using a remote AI provider.

### Windows

1. Install Python and Java.
2. Download or clone this repository.
3. Open the repository folder.
4. Run `run.bat`, or start it manually:

```powershell
python run.py
```

### Linux / macOS

```bash
chmod +x run.sh
./run.sh
```

### Manual dependency installation

```bash
python -m pip install -r requirements.txt
python run.py
```

The launcher defaults to **http://127.0.0.1:8765** and opens the browser automatically.

Useful options:

```bash
python run.py --port 9000 --no-browser
```

For the complete setup and operating guide, see **[Workflows](docs/WORKFLOWS.md)**.

## ◈ AI provider configuration

1. Start the application and open **Settings**.
2. Select a provider or enter a compatible endpoint.
3. Add your own API key and model configuration.
4. Test the provider connection before saving.

Provider integrations are optional. When a remote provider is enabled, prompts and relevant project excerpts may be transmitted to that provider. Review its privacy and retention terms before sending sensitive or proprietary content.

**Never commit API keys, signing keystores, signing passwords, or private configuration files.** Local runtime data is stored under `data/` and is excluded from Git.

## ◈ Security and responsible use

- Work only with APKs and devices you are authorized to inspect or modify.
- Treat imported APKs and decoded files as untrusted input.
- Keep the local server bound to `127.0.0.1` unless you have independently secured the deployment.
- The Flask service is a local single-user utility; do not expose it directly to the public internet.
- Review AI-suggested changes and build output before using them.
- Do not interpret automated checks as a security certification or proof that an APK is safe.

Read the **[Security Policy](SECURITY.md)** and **[Threat Model](docs/THREAT_MODEL.md)** before using unknown samples or changing network exposure.

## ◈ Development and quality checks

Install runtime dependencies:

```bash
python -m pip install -r requirements.txt
```

Run the automated checks:

```bash
python -m compileall -q run.py server tests
python -m unittest discover -s tests -v
python -m json.tool default_settings.json
```

GitHub Actions runs the same syntax, smoke-test, and JSON validation checks on pushes and pull requests. Passing these checks does not establish APK compatibility, agent correctness, or security.

See **[Contributing](CONTRIBUTING.md)** for change and test expectations.

## ◈ Project status

This repository is an experimental development project. The local application, core modules, and documentation are present, but comprehensive real-device compatibility testing, security hardening, and broad automated coverage remain ongoing work.

### Roadmap

- [x] Local Flask application and browser workspace
- [x] APK decode, project browsing, editing, checks, and rebuild orchestration
- [x] Agent planning and live activity updates
- [x] Configurable AI provider adapters
- [x] Optional ADB device integration
- [x] Initial architecture, workflow, and security documentation
- [x] Baseline CI and smoke tests
- [ ] Expand unit and integration test coverage
- [ ] Add controlled real-device compatibility checks
- [ ] Review and harden local API trust boundaries
- [ ] Improve provider error handling and configuration validation
- [ ] Document supported Android and tool-version matrix

Roadmap items are plans, not claims that the work is already complete.

## ◈ Documentation

| Resource | Description |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | System mind map, modules, lifecycle and data flow |
| [Workflows](docs/WORKFLOWS.md) | Installation, APK workflow, provider setup and troubleshooting |
| [Threat Model](docs/THREAT_MODEL.md) | Assets, trust boundaries, threats and known limits |
| [Security Policy](SECURITY.md) | Safe operation and vulnerability reporting |
| [Contributing](CONTRIBUTING.md) | Development workflow and quality expectations |
| [Changelog](CHANGELOG.md) | Project history |

## ◈ License

No license file is currently included. Unless and until a license is added, no permission to redistribute or reuse this repository's code should be assumed.

---

<div align="center">

**Reverse APK Studio — Inspect carefully. Understand deeply. Rebuild responsibly.**

Created and developed by **Kamlesh Suthar**

</div>
