# Workflows & User Guide

## 1. Prepare the environment
Install Python 3.10+ and Java 8+; ensure `java` is on PATH. ADB is optional. Windows ADB binaries are bundled; other platforms should install Android Platform Tools separately.

## 2. Install and launch

**Windows**
```powershell
python run.py
```
Or run `run.bat`.

**Linux / macOS**
```bash
chmod +x run.sh
./run.sh
```

**Manual dependency setup**
```bash
python -m pip install -r requirements.txt
python run.py
```

The default address is `http://127.0.0.1:8765`. To select a port and suppress browser launch:
```bash
python run.py --port 9000 --no-browser
```
Keep the default localhost binding unless the deployment has been independently secured. See [Security](../SECURITY.md).

## 3. Import an APK
1. Use an APK you own or are authorized to inspect.
2. Select **Browse APK**, drag it into the import area, or use the local path option.
3. Wait for preflight and apktool decoding.
4. Review package metadata and the decoded project tree.
5. Keep an untouched original APK outside the working project.

## 4. Inspect and edit
- Browse the decoded project tree and review the manifest, resources, and supported text files.
- Use the editor to inspect and make deliberate changes.
- Run available checks and review diagnostics.
- Agent assistance can explain project structure and perform supported project operations. Model output is not authoritative; inspect resulting files before proceeding.

## 5. Configure an AI provider
1. Open **Settings**.
2. Select a listed provider or add a compatible endpoint.
3. Enter your own API key and model name where required.
4. Test the connection and save.

Provider credentials are stored under `data/`. Remote providers may receive prompts and project excerpts. Do not send private or proprietary content without authorization and review of the provider's data policy.

## 6. Rebuild and sign
1. Review intended project changes.
2. Run available project checks and resolve issues where possible.
3. Configure a signing identity you control.
4. Start the rebuild/signing workflow.
5. Review logs and generated output.
6. Test separately in a controlled environment before distribution.

A successful build does not guarantee correct behavior on every device.

## 7. Optional ADB workflow
1. Install Platform Tools if ADB is unavailable.
2. Connect a device you own or are authorized to administer.
3. Enable USB debugging only when required.
4. Approve the computer's authorization prompt.
5. Confirm the device is visible to ADB.
6. Use the Phone integration only for authorized package inspection/retrieval.
7. Disable USB debugging when finished if not routinely needed.

## 8. Troubleshooting

| Symptom | Checks |
|---|---|
| Python import error | Run `python -m pip install -r requirements.txt`. |
| Java not found | Run `java -version`; check PATH. |
| apktool missing | Confirm `tools/apktool.jar` exists. |
| Port busy | Use `python run.py --port 9000`. |
| Browser cannot connect | Confirm the server is running and use its displayed address. |
| Provider test fails | Check URL, model, key, network, quota, and provider status. |
| ADB device missing | Check cable, platform-tools, authorization, and USB debugging. |
| Rebuild fails | Review logs, Java version, signing configuration, and project changes. |

## 9. Development checks
```bash
python -m compileall -q run.py server tests
python -m unittest discover -s tests -v
python -m json.tool default_settings.json
```
See [Contributing](../CONTRIBUTING.md).
