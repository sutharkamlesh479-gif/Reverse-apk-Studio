# Security Notes

Reverse APK Studio is a local development utility, not a hardened multi-user service. Use it only with APKs and devices you own or are explicitly authorized to assess.

## Important deployment boundary

- The launcher defaults to `127.0.0.1`, which limits access to the local machine.
- The launcher also accepts a custom `--host`. Do not bind to `0.0.0.0` or another network interface on an untrusted network.
- The current application should be treated as a single-user local tool. Do not assume that its HTTP API is protected by user authentication.
- Do not expose the Flask development server directly to the public internet.

## Secrets and local data

- Keep provider API keys, signing keystores and signing passwords out of Git.
- Local settings are stored below `data/`; protect this directory and your operating-system account.
- Do not share logs or project folders without checking them for API keys, personal information and proprietary application data.
- Rotate any credential that was accidentally committed or shared. Removing it from a later commit does not invalidate the exposed credential.

## Untrusted APKs

- Treat imported APKs, decoded resources and embedded files as untrusted.
- Prefer a dedicated, up-to-date machine or isolated environment for unknown samples.
- Keep Java and bundled tools current, and obtain tooling from trusted upstream sources.
- Do not install or execute an unknown APK merely because it decoded or rebuilt successfully.

## AI provider privacy

When the agent uses a configured remote provider, prompts and relevant project excerpts may be sent to that provider. Review its privacy, retention and training policies before using it with sensitive or third-party code.

## Responsible use

Only inspect, modify, sign, test or redistribute software when you have the legal right and appropriate authorization. Review generated changes and test outputs yourself; automated checks are not a security certification.

## Reporting a vulnerability

Do not publish API keys, signing material, personal data or a working exploit in an issue. Until a private security contact is configured for this repository, report only a high-level description and request a private channel before sharing sensitive details.
