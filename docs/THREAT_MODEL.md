# Threat Model

## Scope
This model covers the local Flask application, browser UI, decoded APK workspace, Java tooling, optional ADB integration, configured AI providers, and generated APK outputs. Reverse APK Studio is an experimental single-user utility, not a public multi-user service or a malware sandbox.

## Assets
- The user's computer, files, and operating-system account.
- Imported APKs, decoded project files, and rebuilt APKs.
- Provider API keys, signing keystores, and signing passwords.
- Local settings, logs, and project metadata.
- Connected Android devices and data available through ADB.
- Integrity and confidentiality of project changes and reports.

## Trust boundaries

| Boundary | Data crossing it | Main concern |
|---|---|---|
| Browser ↔ Flask | API requests, uploads, paths, edits, downloads | Local API exposure and untrusted request data |
| Flask ↔ filesystem | APKs, decoded files, settings, logs | Path handling, accidental overwrite, sensitive local data |
| Flask ↔ Java tools | APK input, project files, arguments, output | Malformed input, resource use, tool vulnerabilities |
| Agent ↔ AI provider | Prompts, project excerpts, tool results | Data disclosure, inaccurate output, provider retention |
| Computer ↔ Android | ADB commands, package metadata, APK pulls | Device trust and debugging access |

## Untrusted inputs
- APKs from unknown or third-party sources.
- Filenames, project names, relative paths, XML, resources, smali, and text.
- Browser API payloads and local file paths.
- Model responses and tool-call arguments.
- ADB device/package metadata and command output.
- Signing configuration and local provider settings.

## Existing safeguards
The codebase includes selected safeguards such as project-relative path validation in shared utilities, project-name validation, APK extension checks, subprocess timeouts, local runtime-data separation, credential-free default settings, and a default loopback bind address.

These controls are not a complete security boundary, have not been independently audited, and do not guarantee protection against malicious input.

## Risks and mitigations

| Risk | Limitation | Recommended practice |
|---|---|---|
| Network exposure | Custom host binding can expose the Flask API; do not assume API authentication. | Keep localhost binding; never expose the development server to untrusted networks. |
| Malformed APKs | Parsers and Java tools process complex untrusted files. | Use an up-to-date isolated environment for unknown samples. |
| AI data disclosure | Remote providers may receive prompts and relevant project excerpts. | Do not submit secrets or proprietary content without authorization; review provider terms. |
| Incorrect edits | Agent output and automated checks can be wrong. | Inspect changes and keep an untouched original APK. |
| Signing secret exposure | Local settings may contain signing credentials. | Protect `data/settings.json`; never commit keystores or passwords. |
| ADB trust | An authorized ADB host can access debugging functions. | Approve only trusted computers and disable USB debugging when not needed. |
| False confidence | Decode/build success and static checks do not prove safety or compatibility. | Treat results as diagnostics and test separately in a controlled environment. |

## Out of scope
The project does not claim to provide a hardened remote service, complete malware detection, dynamic APK sandboxing, forensic certification, or guaranteed crash-free modification.

## Future security requirements
- Add tests for API validation, upload boundaries, and build operations.
- Review all routes before supporting non-loopback deployment.
- Add explicit resource limits for uploads and expensive operations.
- Keep AI tool permissions narrow and review consequential changes.
- Maintain a documented Android/JDK/apktool compatibility matrix.
- Use synthetic test projects; do not commit private APKs or user data.
