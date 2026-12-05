# Phase 5 actual A-1 and Mojito RP-1 results

The maintainer independently accepted [845e536](https://github.com/zach-gh/steamcompass/commit/845e53696ba2cd8207e708b7ed87f14e4cc87115), hosted CI47578003522 and S-1 PASS_FINITE_OWNER_COMPARISON. This evidence-only continuation used that unchanged implementation for the separately authorized A-1. It also completed seven bounded prerequisite reads and the operator-run RP-1 repository preparation. **Full production/security and public v1 remain HOLD.** No source, migration, dependency or workflow changed.

## A-1 — PASS_FINITE_OWNER_COMPARISON, supported cases only

| Intent | Approved operation | AppID | Confirmed normalization |
|---|---|---|---|
|1|GetSchemaForGame/v2|620|complete|
|2|GetPlayerAchievements/v1|620|supported, complete|
|3|GetSchemaForGame/v2|440|complete|
|4|GetPlayerAchievements/v1|440|supported, complete|

Exactly four fsynced intents, four confirmed normalized HTTP200 responses, zero retries, redirects, replacement calls or resumptions. Both games supported achievements; no unsupported counterpart was manufactured. Explicit no-achievement, unsupported-or-unavailable, private-or-unavailable, malformed and interrupted cases were not induced. Their reviewed conservative distinctions remain required. Private coverage/count comparison was accepted by the owner. Identity is request-bound and owner-confirmed, not independently provider-echo verified. No material execution defect or unexpected provider behavior was observed in this finite run.

[Allowlisted result](phase-5-a1-rp1-results/normalization-result.json), [execution/timing/contract](phase-5-a1-rp1-results/execution.json), [permanent consumption](phase-5-a1-rp1-results/ledger-disposition.json), [preflight/privacy](phase-5-a1-rp1-results/preflight-privacy.json).

Fresh clean-tree preflight at exact845e536 regenerated full executable/locked runtime identity, installed source equality, distribution RECORD integrity and interpreter/stdlib/native-library identity, with core dumps disabled and protected local storage. The operator repeated it immediately before creating one separate private A-1 approval with fresh authorization ID, exact runtime, separately double-entered/owner-confirmed identity, AppIDs620/440 and one-hour expiry. S-1 identity/approval/key were not discovered or reused by the helper. The maintainer supplied the existing key only to the original runner's hidden terminal prompt. The preparation helper never reads it; it did not enter arguments, environment, approval JSON or agent conversation.

Whole-cohort authority was exclusively durably consumed before key entry, each request intent fsynced before DNS/TLS. The ten ledger states are consumed, four intent/complete pairs and final complete. Original owner-only0700 root/0600 single-link approval and ledger remain **permanently spent and retained**. R-1, S-1 and old November ledgers remain spent and untouched. No new actual authority is implied by publication.

Invocation:2026-12-05T23:13:46.828989–23:14:21.506454UTC (18:13–18:14 Eastern),34.677463s monotonic wall time. This includes attestation, hidden human input, HTTP cohort, enforced spacing and private comparison; separate wire timings were not captured. Reviewed fixed API TLS origin/path/English parameters, hostname/certificate verification/public-peer policy, no proxy or TLS session-key logging, independent native-operation watchdog,2MiB response bound,10s request/60s HTTP cohort, five-second minimum spacing and separate120s human periods remained unchanged.

Raw personal bodies, achievement names/unlocked counts/progress and response hashes were not retained or imported. The private comparison stayed in the operator's terminal; only allowlisted outcomes and control/timing evidence were captured. No application database, recurring achievement sync or activation followed. Protected consent/runtime/helper/ledger records remain private for audit; process exit does not claim forensic memory erasure. Public evidence omits identity, private runtime/authorization identifiers, paths and personal metrics. E-4 gains actual supported-case evidence but remains an independent acceptance/exception decision; this checkpoint does not waive it.

## Seven additional prerequisite reads

[Redacted results](phase-5-a1-rp1-results/mojito-additional-reads.json): exact authorized reads returned1,1,0,0,0,0,0. policy-rc.d and daemon.json were absent. None of the four public planning pools overlaps any returned IPv4/IPv6 route-table prefix. A nonstandard policy-routing rule is present, and the proposed docker0 link was not observed. Raw routes, addresses, rules, interfaces, table IDs and unrelated product details remain private. This is not an allocation, all-namespace/VPN inventory or proof that a pool is globally free.

Accepted existing IPv4 forwarding1/IPv6 forwarding0, compatibility filter policiesACCEPT, non-Docker forwarding/NAT/marking and early native restrictions remain preservation obligations. UFW unit activity is not ownership/enforcement evidence. The [prior network review](PHASE-5-MOJITO-NETWORK-REVIEW.md) remains applicable; policy routing and wildcard-bound host access must be resolved before first startup. These seven reads changed nothing.

## RP-1 — successful repository preparation only

The maintainer reviewed the exact prepared commands/explanation, ran the protected launcher in their trusted terminal and confirmed both RP1 and CONTINUE_RP1. Sudo input went only to SSH's interactive sudo prompt, never the conversation or captured input. Existing SSH agent and strict host-key checking were used; no credentials or host keys were changed.

[Signature/source/candidate/complete transaction and receipt](phase-5-a1-rp1-results/rp1-repository-transaction.json). Root script exit0; signing key had exactly the approved primary fingerprint `9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88`. Key retrieval used verified HTTPS; scoped Signed-By and signed APT metadata succeeded without insecure/unauthenticated mode. Collision/parent/symlink checks preceded atomic create-only publication. Both new files are root:root0644:

- `/etc/apt/keyrings/docker.asc`
- `/etc/apt/sources.list.d/docker.sources`

The keyring parent already existed and was not created or chmodded. The retained source is exactly:

```text
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: resolute
Components: stable
Architectures: amd64
Signed-By: /etc/apt/keyrings/docker.asc
```

APT hook/proxy-autodetect commands were reviewed privately by the operator. Temporary per-invocation configuration cleared/verified hook lists and autodetection, leaving global configuration unchanged. One source-scoped Docker-only refresh ran with zero retries,180s timeout, strict error handling, verified TLS, no redirects or other-index cleanup and no binary package caches. The temporary command/staging directories were cleaned by task identity. Docker metadata indexes and APT locking state are expected additional host effects; this was not a read-only operation. No global cache/index cleanup occurred. [APT configuration semantics](https://manpages.debian.org/testing/apt/apt.conf.5.en.html), [Ubuntu apt-get options](https://manpages.ubuntu.com/manpages/resolute/man8/apt-get.8.html).

The complete proposed install transaction consists of exactly these five **new** amd64 packages from the approved Docker resolute/stable origin:

| Package | Exact version |
|---|---|
|containerd.io|2.4.2-4~ubuntu.26.04~resolute|
|docker-ce-cli|5:29.10.1-1~ubuntu.26.04~resolute|
|docker-ce|5:29.10.1-1~ubuntu.26.04~resolute|
|docker-buildx-plugin|0.39.1-1~ubuntu.26.04~resolute|
|docker-compose-plugin|5.8.1-1~ubuntu.26.04~resolute|

`apt-get --simulate install --no-install-recommends` produced five Inst and five Conf lines, no extra dependencies, removals, upgrades or downgrades. Package relationship fields and all five public package SHA256 values from signed metadata are in the evidence (hex groups separated by spaces; concatenate to verify). Existing dependencies satisfied the simulation; this does not freeze their future state. No package binaries were downloaded or hash-verified as files. containerd.io provides/conflicts/replaces containerd/runc; docker-ce conflicts docker.io, CLI conflicts docker-cli/docker.io, but none caused a removal in this preview. Recommends, including rootless extras, were not added.

Actual dpkg status metadata and unrelated APT-index metadata were unchanged. This is the script's bounded metadata comparison, not an independent full-host forensic audit. Receipt reports **zero installations, service changes and firewall changes**. Success retains the two approved repository files for a separately authorized installation; no rollback was needed. Failed-operation rollback was limited to unchanged task-owned source/key files and optional newly owned empty directory, never global cache cleanup.

Installing/configuring these packages later could enable/start containerd/Engine/socket units and create the docker system group. Simulation does not execute maintainer scripts or prove their behavior. [Controlled installation and startup-inhibition proposal](PHASE-5-MOJITO-CONTROLLED-INSTALL.md) separates that decision from first daemon startup; neither is authorized here.

## Candidate advisory refresh — December5,2026

Official current advisory indexes and exact release pages were reviewed, not an installed-binary vulnerability audit. Engine29.10.1 fixes CVE-2026-135844 (unbounded identity-file reads) and CVE-2026-135124 (docker-cp read-only-bind race); the latter advisory identifies29.10.1 as patched. The firewalld encrypted-overlay rule-reload issue is patched from29.9.3. These fixes support retaining the exact proposed version; they do not justify firewall changes or copying into untrusted running containers. [Engine release notes](https://docs.docker.com/engine/release-notes/29/), [bind-race advisory](https://github.com/moby/moby/security/advisories/GHSA-vfmq-r373-x89f), [overlay advisory](https://github.com/moby/moby/security/advisories/GHSA-6jhp-7446-hf7f).

containerd2.4.2 is a patched version for the crafted Content-Length and malformed-manifest-digest crashes. These depend on particular fetch/transfer paths; no actual pull was tested. [Content-Length advisory](https://github.com/containerd/containerd/security/advisories/GHSA-8647-2jxj-p2rc), [digest advisory](https://github.com/containerd/containerd/security/advisories/GHSA-vwhp-8p66-mq4f), [2.4.2 release](https://github.com/containerd/containerd/releases/tag/v2.4.2).

Buildx0.39.1 is newer than the0.38.1 fixes for two Bake filesystem-entitlement bypasses; trusted local definitions remain required. Compose5.8.1 is later than the2.40.2 fix identified for OCI-layer annotation traversal; do not resolve untrusted remote Compose artifacts. Version ordering is contextual evidence, not proof of every bundled component or successor regression. [Bake prefix advisory](https://github.com/docker/buildx/security/advisories/GHSA-rghq-x9hf-hc3r), [multi-target advisory](https://github.com/docker/buildx/security/advisories/GHSA-xg6v-cv2h-2w5h), [Compose traversal advisory](https://github.com/docker/compose/security/advisories/GHSA-gv8h-7v7w-r22q), [Buildx release](https://github.com/docker/buildx/releases/tag/v0.39.1), [Compose release](https://github.com/docker/compose/releases/tag/v5.8.1).

No later blocking candidate advisory was identified in this bounded review. It is not an exhaustive CVE/SBOM clearance: exact bundled runc/BuildKit/Go and package bytes/maintainer scripts still require the later pre-install review, with no substitution if the pinned transaction becomes unsuitable. Existing eleven-CVE application-image applicability acceptance is unchanged, limited to its accepted exact image through December12,2026 Eastern or earlier deployment/material change. Host package research does not extend it or clear SEC-07; recheck the actual production candidate.

## Acceptance, next decisions and verification

| Requirement/gate | Evidence and remaining decision |
|---|---|
|LIB-03 / E-4, SEC-05/08, NFR-04/06|Actual bounded supported A-1/owner comparison; unobserved outcomes, recurring rights/cache/sync/activation and independent E-4 disposition remain open|
|LIB-01 / S-1, REV-01 / R-1|Accepted finite results and permanently spent ledgers preserved; ongoing activation not authorized|
|OPS-01, NFR-07, SEC-01/06/07/09|Repository/source/signature/exact preview succeeded; no install/start, network allocation, ingress, operational recovery or production acceptance|
|COMP-01/03 / C-1|[Precise separate acquisition/build decision](PHASE-5-C1-NEXT-AUTHORIZATION.md) prepared; no archive request, approval, reservation, build or selection|
|PRICE-01 and conditional providers|Mandatory pricing HOLD; no ITAD request/inquiry delivery, CheapShark substitution or correspondence; E-3/E-6 exceptions accepted, E-1/2/4/5 otherwise outstanding; N-1 deferred|

[Byte preservation](phase-5-a1-rp1-results/preservation.json):66 prior test-source files/all1179 identities,95 application/assets/migrationsv1–v21 files,52 tools, eight dependency/container/workflow inputs and738 historical machine-readable/image artifacts unchanged against845e536. Scoped verification checks JSON contracts, intent/result/owner/timing agreement, receipt/transaction consistency, private-value exclusion, local links, secret scan and diff. No general local synthetic cycle was repeated for this evidence-only change. Normal hosted branch-push CI remains unchanged; final exact head/run status is supplied in the handoff. Stop for independent review: no further provider/archive/host operations, package installation, daemon startup, activation, deployment, final PR, merge or release.
