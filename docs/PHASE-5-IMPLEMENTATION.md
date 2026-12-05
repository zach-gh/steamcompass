# Phase 5 production engineering — work in progress

## Authority and verified baseline

Maintainer's attached Phase 5 request supersedes prior current-stage restrictions; D-037 records the exact authority. Existing checkout and branch `codex/phase-5-production-release`; merge baseline `9f3ec86a367e0d14f4cb00d73a04ad06ddfed402`, identical tree to reviewed `8cab98d`. No unrelated local changes at start. No final PR or actual operation is authorized at this checkpoint.

## Work packages and acceptance

| Package | IDs | Planned checkpoint evidence |
|---|---|---|
|5A Security|SEC-01/02/03/05/06|Explicit production HTTPS mode, exact proxy contract, protected setup/recovery and credential lifecycle, authored TLS and adversarial cases|
|5B Stewardship|SEC-04/08/09, OPS-02, NFR-07|Scoped export/purge, notice/consent, retention, consistent backup and offline fail-closed restore/reconciliation|
|5C Qualification|LIB-01/03/04, META-01, REV-01, COMP-01/03, PRICE-01, WISH-01, ALERT-01|Public source/terms review, finite proposals, unchanged actual gates and consumed ledgers|
|5D Operations|OPS-01, CLI-01|Durable maintenance/provider schedule orchestration, activation refusal, restart/quota/lease/revocation verification|
|5E Installation|SEC-07, OPS-02, CLI-01|Hardened container/Compose, install/upgrade/rollback, prepared Mojito/Unraid plan; executed versus unavailable runtime gates|
|5F Verification|UI-01, NFR-01–07, all SEC rows|Preserved 1,025 cases and v1–v19, full locked noneditable matrix, browser/resource/audit checks, release register|

## Implementation decisions under test

Production is explicit; changing a bind address never enables it. Dedicated canonical HTTPS origin uses the default TLS port, one exact immediate proxy address and one overwritten single-valued X-Forwarded-Host/Proto/For chain. Uvicorn proxy handling stays off. Duplicate/unknown/conflicting forwarding and identity headers are refused. Production cookies use Secure/HttpOnly/SameSite=Lax, __Host-, Path=/, no Domain. Existing narrow opaque-origin same-origin document-navigation proof and CSRF remain. Production demo is refused; protected data/key directories are validated before startup. Operator recovery advances identity fences as well as invalidating sessions and activation credentials.

## Verification status

In progress. No passing checkpoint or full v1 acceptance claimed. Actual providers, personal data, external delivery and deployment remain closed. Results will distinguish executed checks, failures, skips and unresolved gates.
