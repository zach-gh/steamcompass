# Security policy

SteamCompass has a Phase 1A development foundation and no supported releases or production deployment. Only a local health endpoint and non-secret CLI/configuration are implemented; full security acceptance is outstanding.

## Reporting

If GitHub private vulnerability reporting is available, use the repository Security tab to report a suspected vulnerability privately. If unavailable, do not publish exploit details, credentials or personal information in a public issue; request a private reporting channel from the maintainer using a non-sensitive issue.

## Intended security posture

Read-only interaction with Steam, local data by default, least-privilege deployment, protected credentials, redacted logs, no mandatory external AI service and no automatic purchases. Bind to loopback by default; explicitly configured LAN access requires appropriate authentication and transport security. Public exposure is not supported by default.

Use hosted CI only, synthetic test data, restricted workflow permissions and reviewed dependencies. Never commit real credentials or personal gaming data. See the accepted [Security, Authentication and Privacy Specification](docs/SECURITY-PRIVACY.md) for the detailed threat model, controls and acceptance tests. Supported versions and disclosure procedures will be finalized before release. See the Phase 1A implementation record for the limited controls actually tested; no full SEC acceptance row is claimed complete.
