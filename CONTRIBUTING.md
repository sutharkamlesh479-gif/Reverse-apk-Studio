# Contributing

Thank you for your interest in Reverse APK Studio.

## Before making changes
1. Read the README, [Architecture](docs/ARCHITECTURE.md), and [Threat Model](docs/THREAT_MODEL.md).
2. Open an issue before substantial behavior changes.
3. Keep changes focused and explain their purpose.
4. Do not commit APK samples, private application code, signing material, API keys, local settings, or personal data.
5. Use synthetic fixtures for tests and documentation examples.

## Development setup
```bash
python -m venv .venv
```

Activate the environment and install dependencies.

**Windows PowerShell**
```powershell
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**Linux / macOS**
```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Before opening a pull request
```bash
python -m compileall -q run.py server tests
python -m unittest discover -s tests -v
python -m json.tool default_settings.json
```

For changes involving APK operations, Java tooling, or ADB, describe the environment and exact manual verification performed. Do not claim physical-device testing unless completed.

## Code expectations
- Validate external input and keep project operations scoped to the intended workspace.
- Prefer subprocess argument arrays over shell string interpolation.
- Keep timeouts and useful error reporting for external tools.
- Avoid logging credentials, signing passwords, or private data.
- Treat AI provider output as untrusted and review tool arguments before consequential operations.
- Document platform dependencies and known limitations.
- Add or update tests for new behavior and error paths.
- Preserve the original APK and explain project changes clearly.

## Pull request checklist
- [ ] Clear purpose and limited scope.
- [ ] Documentation updated where needed.
- [ ] Automated checks pass.
- [ ] No secrets, private APKs, or personal data included.
- [ ] Security and authorization implications considered.
- [ ] Testing claims match the checks actually performed.
