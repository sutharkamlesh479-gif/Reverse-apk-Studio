# Security Policy

## Scope
This policy covers issues in Reverse APK Studio itself, including local API exposure, project path handling, upload/decode boundaries, disclosure of local settings, unsafe UI rendering, and unintended exposure of the local service.

This repository is an experimental local utility, not a hardened multi-user service or malware sandbox.

## Reporting a vulnerability
Do not publish API keys, signing material, private APKs, personal data, device identifiers, or a working exploit in a public issue.

If GitHub private vulnerability reporting is enabled, use it. Otherwise, open a minimal issue requesting a private reporting channel. Share technical details only after a private channel is established.

Include where possible:
- Affected commit or version.
- Operating system and Python/Java versions.
- Impact and affected component.
- Reproducible steps using synthetic or non-sensitive input.
- Relevant logs with secrets and personal information removed.

Please allow reasonable time to investigate before public disclosure.

## Security expectations
- Use only APKs and Android devices you own or are authorized to assess.
- Keep the Flask service bound to localhost unless the deployment has been independently secured.
- Do not expose the development server directly to the public internet.
- Keep provider keys, signing passwords, keystores, and local settings out of source control.
- Treat imported APKs, decoded content, model responses, and ADB output as untrusted.
- Review AI-generated edits and build outputs before use.
- Do not interpret static checks or successful builds as proof of safety.

## Known limitations
The application does not claim production-grade authentication, multi-user isolation, comprehensive APK sandboxing, complete security analysis, or guaranteed compatibility. See [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).
