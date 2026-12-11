# Reverse APK Studio

**A local workspace for authorized Android APK inspection, project review, and rebuild workflows.**

Reverse APK Studio combines a browser-based project workspace with a Python/Flask service, APK tooling, optional Android Debug Bridge support, and configurable AI-provider integrations.

> **Responsible use:** Work only with APKs and devices you own or are explicitly authorized to assess. Review every proposed change and build result before testing or distributing an APK.

## At a glance

- **Inspect:** decode APKs and review app metadata, manifests, resources and project files.
- **Understand:** use the agent workspace and live activity stream to explore a decoded project.
- **Edit:** review and modify supported project files in the browser.
- **Validate:** run available project checks and inspect operation logs.
- **Rebuild:** orchestrate APK rebuild and signing with locally configured tools.
- **Extend:** configure supported AI providers and optional ADB device support.

## Architecture

```mermaid
flowchart LR
  User --> Browser[Browser workspace]
  Browser <-->|HTTP + SSE| Flask[Local Flask service]
  Flask --> Agent[Agent and analysis]
  Flask --> APKOps[APK operations]
  Flask --> Settings[Local settings]
  Agent --> Providers[Configured AI provider]
  APKOps --> Tooling[apktool and signer]
  APKOps --> Workspace[(Local data workspace)]
  Settings --> Workspace
```

See [Architecture & Mind Map](docs/ARCHITECTURE.md) for the full component map, sequence diagram and module responsibilities.

## Requirements

- Python 3.9 or newer
- Java 8 or newer (used by apktool)
- Windows, macOS or Linux

The repository includes the APK tooling under `tools/`. Provider API keys and private signing material are not included.

## Quick start

### Windows

1. Install Python and Java.
2. Open the repository folder.
3. Run `run.bat`, or use:

   ```powershell
   python run.py
   ```

### macOS / Linux

```bash
chmod +x run.sh
./run.sh
```

The app normally opens at **http://127.0.0.1:8765**.

Useful launcher options:

```bash
python run.py --port 9000 --no-browser
```

Install dependencies manually if required:

```bash
python -m pip install -r requirements.txt
```

For the complete step-by-step workflow, see [Workflows & User Guide](docs/WORKFLOWS.md).

## Configure an AI provider

1. Start the application and open Settings.
2. Select a provider or configure a compatible endpoint.
3. Enter your own API key and model details.
4. Test the connection, then save.

Providers are disabled by default in the public configuration. Keep credentials in local settings only. When remote AI is enabled, relevant prompts and project excerpts may be sent to the selected provider.

## APK signing

No private keystore or signing password is distributed in this repository. Configure a signing identity you control and keep its keystore and passwords outside version control.

## Repository layout

```text
.
├── docs/
│   ├── ARCHITECTURE.md       # Component map, mind map and sequence diagrams
│   └── WORKFLOWS.md          # Setup and usage guide
├── server/
│   ├── ai_system/            # Agent planning and analysis modules
│   ├── app.py                # Flask API and event stream
│   ├── apk_ops.py            # Decode, inspect, edit, check and build
│   ├── agent.py              # Agent orchestration
│   ├── providers.py          # AI provider adapters
│   └── preflight.py          # Host/tool checks
├── tools/                    # APK tooling and optional ADB binaries
├── web/                      # Browser UI
├── default_settings.json     # Credential-free defaults
├── requirements.txt
├── run.py
├── run.bat
└── run.sh
```

## Data and privacy

Runtime uploads, decoded projects, logs and local settings are stored under `data/` and are excluded from Git. Review files before sharing them; APKs and decoded project contents may contain proprietary code, personal data or embedded secrets.

## Security

This is a local development utility, not a hardened multi-user service. Keep it bound to localhost unless you have independently secured the deployment. Read [SECURITY.md](SECURITY.md) before changing the bind address or handling unknown APKs.

## Project status

The repository currently provides a working local application structure, but this documentation does not claim production hardening, comprehensive automated test coverage or compatibility with every APK. Verify behavior in your own environment.

## License

No license file is currently included. Until a license is added, do not assume permission to redistribute or reuse this source code.
