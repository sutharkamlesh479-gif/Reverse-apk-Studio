# Architecture & Mind Map

This document describes the current repository structure and runtime flow. It is based on the implementation in `run.py`, `server/app.py`, `server/apk_ops.py`, `server/agent.py`, `server/providers.py`, `server/preflight.py`, `server/settings_store.py`, and `server/phone.py`.

## Product mind map

```mermaid
mindmap
  root((Reverse APK Studio))
    User interface
      Agent workspace
      APK project browser
      Text editor
      App information
      Activity stream
      Settings
    Local Python service
      Flask routes
      Health and preflight
      Project management
      File access
      Build and download
    Analysis and agent
      Project overview
      Planning modules
      Tool execution
      Static checks
      Review and verification
    Android tooling
      apktool
      APK signer
      Android Debug Bridge
    AI providers
      OpenAI-compatible APIs
      Google AI
      Custom endpoint
      Provider fallback
    Local data
      Uploads
      Decoded projects
      Logs
      Local settings
```

## Runtime architecture

```mermaid
flowchart LR
  U[User] --> UI[Browser UI<br/>web/]
  UI <-->|HTTP API + SSE| API[Flask application<br/>server/app.py]
  API --> PRE[Preflight checks]
  API --> OPS[APK operations<br/>server/apk_ops.py]
  API --> AG[Agent runtime<br/>server/agent.py]
  API --> SET[Settings store]
  API --> PHONE[ADB phone support]
  AG --> AI[Planning and analysis<br/>server/ai_system/]
  AG --> PROV[Provider adapters<br/>server/providers.py]
  OPS --> APK[apktool.jar]
  OPS --> SIGN[uber-apk-signer.jar]
  PHONE --> ADB[ADB binaries]
  PROV --> EXT[Configured AI endpoint]
  OPS --> DATA[(Local data/)]
  SET --> DATA
  PRE --> SYS[Host tools and disk checks]
```

## Main components

| Path | Responsibility |
|---|---|
| `run.py`, `run.bat`, `run.sh` | Start the local application and select host/port options. |
| `server/app.py` | Flask routes, API responses, server-sent activity events, upload and download endpoints. |
| `server/apk_ops.py` | APK decoding, project browsing, file editing, static checks, rebuilding and signing orchestration. |
| `server/agent.py` | Agent run lifecycle, tool orchestration, progress events and verification flow. |
| `server/ai_system/` | Planning, analysis, knowledge and report-support modules used by the agent. |
| `server/providers.py` | Streaming provider adapters, tool-call parsing, retry/backoff and provider fallback. |
| `server/preflight.py` | Checks host prerequisites, available storage and configured tools. |
| `server/settings_store.py` | Loads defaults and persists local provider/signing settings. |
| `server/phone.py` | Optional ADB device detection and package/APK retrieval. |
| `web/` | Browser interface, styles and client-side behavior. |
| `tools/` | Bundled APK tooling and Windows ADB support. |

## Request and build lifecycle

```mermaid
sequenceDiagram
  actor User
  participant UI as Browser UI
  participant API as Flask API
  participant Ops as APK operations
  participant Agent as Agent runtime
  participant Tools as Local tools
  User->>UI: Select an authorized APK
  UI->>API: Upload / open APK
  API->>Ops: Validate path and decode request
  Ops->>Tools: Run apktool
  Tools-->>Ops: Decoded project
  Ops-->>API: Project name and app metadata
  API-->>UI: Project ready
  User->>UI: Request inspection or a change
  UI->>API: Agent request
  API->>Agent: Start agent run
  Agent-->>UI: Progress via activity events
  Agent->>Ops: Read, inspect, or update project
  Ops->>Tools: Run checks / rebuild when requested
  Tools-->>Ops: Results and logs
  Ops-->>Agent: Operation result
  Agent-->>UI: Summary and verification status
```

## Data boundaries

- The application is designed to run locally; the default launcher host is `127.0.0.1`.
- Runtime uploads, decoded projects, logs and settings are stored below `data/`.
- Provider credentials and signing secrets belong in local settings, not source control.
- APK parsing and rebuilding are performed by local command-line tools; the application does not need to install or execute the imported APK to decode it.
- Treat imported APKs and decoded files as untrusted input. Work only with files you are authorized to inspect or modify.

## Current implementation notes

- The UI communicates with Flask over HTTP and receives live activity through a server-sent events endpoint.
- The backend uses a local filesystem workspace and invokes Java-based APK tooling.
- AI provider requests leave the computer and go to the endpoint configured by the user. Review that provider's privacy and retention terms before sending project content.
- The launcher supports a custom host. Binding beyond loopback changes the exposure of the local API; see [Security](../SECURITY.md).
