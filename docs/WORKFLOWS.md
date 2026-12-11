# Workflows & User Guide

## 1. Start the studio

### Windows

1. Install Python 3.9+ and Java 8+.
2. Open the repository folder.
3. Run `run.bat`, or execute:

   ```powershell
   python run.py
   ```

### macOS / Linux

```bash
chmod +x run.sh
./run.sh
```

The default local address is `http://127.0.0.1:8765`. Use `python run.py --port 9000 --no-browser` to select a port and prevent automatic browser launch.

## 2. Import and inspect an APK

1. Use an APK that you own or have explicit permission to assess.
2. Select **Browse APK** or drag the APK into the import area.
3. Allow the local service to decode the package with apktool.
4. Review the app metadata and decoded project tree.
5. Use the project checks to review the manifest, resources and decoded content.

## 3. Work with the decoded project

- Browse folders in the project tree.
- Open supported text files in the editor.
- Review edits before saving.
- Use the activity panel to follow long-running operations.
- Keep an untouched copy of the original APK outside the working project.

## 4. Configure an AI provider

1. Open Settings.
2. Select a supported provider or configure a compatible endpoint.
3. Enter your own API key and model details.
4. Test the connection before saving.
5. Avoid sending secrets, personal data or third-party proprietary content to an AI endpoint unless you have permission and understand its data policy.

Provider credentials are intentionally absent from the public repository. Local settings are stored under `data/`; protect that folder like any other file containing credentials.

## 5. Rebuild and sign

1. Review every project change.
2. Run the available project checks.
3. Configure a signing identity that you control.
4. Rebuild the APK and inspect the output/logs.
5. Test the resulting package in a controlled environment before considering distribution.

A successful build does not guarantee that an APK will behave correctly on every device or Android version.

## 6. Optional Android device support

The Phone feature uses ADB. Connect only a device you own or are authorized to administer, enable USB debugging only when needed, and approve the computer on the device. Disable USB debugging when finished if you do not routinely use it.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Python import error | Run `python -m pip install -r requirements.txt`. |
| Java or apktool error | Confirm `java -version` works and that the bundled JAR is present. |
| Port is busy | Choose another port with `python run.py --port 9000`. |
| AI provider fails | Check the base URL, model, API key, network and provider quota. |
| ADB finds no device | Check the USB cable, authorization prompt and platform-tools status. |
| Build fails | Read the build log, confirm Java/tool versions and review project changes. |

For architecture diagrams and component responsibilities, see [Architecture & Mind Map](ARCHITECTURE.md). For security boundaries, see [Security](../SECURITY.md).
