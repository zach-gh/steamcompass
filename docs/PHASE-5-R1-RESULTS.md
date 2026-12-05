# Phase 5 actual R-1 results and Mojito prerequisites

**Latest checkpoint:** [actual S-1/infrastructure review](PHASE-5-S1-RESULTS.md): exact752fcd1 S-1 completed with two normalized complete responses, zero retries and protected owner comparison; authority permanently spent. Additional7+3 host reads complete, no changes. R-1 remains accepted limited/spent; recurring quota/cache/provider activation and all remaining gates persist. Earlier evidence below remains historical.

The maintainer independently accepts [034e805](https://github.com/zach-gh/steamcompass/commit/034e805d20769a822126cebc2f9b525837fe149d) and [hosted47561258787](https://github.com/zach-gh/steamcompass/actions/runs/47561258787),1179 tests per supported Python. SC-5-04/05 are accepted within reviewed finite-execution scope, including corrected TLS, independent watchdog, runtime preflight and approval architecture. This checkpoint contains actual R-1 evidence and the separately authorized fourteen additional read-only Mojito commands. **Full production/security and public v1 remain HOLD.**

## Actual R-1 outcome — PASS_FINITE_AGGREGATE

The unchanged approved implementation completed exactly two anonymous first-page GETs, public AppIDs620 then440, to `https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/`. Both responses reached validated aggregate normalization. Zero HTTP retries, redirects, alternative-peer fallback, replacement requests or resumption. No key, private Steam identity, account consent, cursor, alternate endpoint, individual-review retention or application/schedule activation.

| Request-bound public AppID | Positive | Negative | Total | Normalized observation UTC |
|---|---:|---:|---:|---|
|620|388,543|5,012|393,555|2026-12-05T20:43:30.389773Z|
|440|39,915|8,973|48,888|2026-12-05T20:43:35.705896Z|

Counts are nonnegative integers; positive+negative=total for each. Denominator is query_summary.total_reviews, never first-page num_reviews. Scope is the accepted Steam-purchase aggregate request: languages=[all], review_type=0, purchase_type=0, num_per_page=1, filter_offtopic_activity=true, filter=0, display_language=english. Normalization labels the exact reviewed requested scope; this finite observation does not independently establish every upstream population rule. No unexpected response shape, rate limit or implementing defect was observed during the reviewed runner execution.

[Aggregate result](phase-5-r1-results/aggregate-result.json), [execution/timing/contract](phase-5-r1-results/execution.json), [sanitized ledger disposition](phase-5-r1-results/ledger-disposition.json), [preflight and cleanup](phase-5-r1-results/preflight-cleanup.json).

Invocation ran20:43:28.809062–20:43:35.764261UTC (15:43 Eastern),6.955205s monotonic wall time including full runtime attestation and enforced spacing. Normalized observations are5.316123s apart. Wire-start/per-request network durations were not recorded and are not invented. The unchanged runner enforces five seconds from completed response to the next request,10s hard per request/30s complete HTTP cohort,2MiB per response, verified certifi TLS/fixed origin/public peer, no inherited proxy/session-key logging, independent native deadline monitoring and durable request intent before DNS/TLS.

Anonymous responses may reflect up to600s cache age; actual upstream generation age was not proven. Shared anonymous rate limits/recurring quota remain unknown. Two successful responses do not establish operational caching/retention permission, recurring refresh readiness or provider activation authority. REV-01 has this finite actual evidence, with recurring operation and acceptance gates still open.

## Exact preflight, permanent ledger and cleanup

A new actual no-network preflight ran at **034e805**, not merely historical87df1ba. It verified clean exact Git tree, complete executable/lock/installed-source equality, distribution RECORD integrity, interpreter/stdlib/native-library identity and protected local approval/ledger storage with core dumps disabled. Full machine-specific identity and operator paths remain private. One fresh private R-1 approval used that exact identity, purpose R-1, [620,440], exact protected file/root, approved=true and a one-hour expiry. No credential or personal account object was created.

The original private persistent ledger remains **permanently consumed and complete** outside the checkout, protected0700 parent/0600 single-link approval and ledger. Its six durable records are consumed, intent620, normalized complete620, intent440, normalized complete440, final complete. Two intents and two confirmed normalized HTTP200 responses; one reviewed-runner invocation. Never delete, replace, renew or resume this authority. Public ledger evidence omits full runtime identity, nonce, actual filename and private paths; no response/reviewer hashes exist.

An initial external heredoc launcher refused its own non-TTY stdin before launching the reviewed runner. It consumed no reservation and made no request. A file-based launcher then supplied the trusted local TTY using the same single unchanged approval. This was local launch setup, not an HTTP retry, provider failure or change to the approved implementation. Auxiliary timing metadata permissions were tightened within the already protected0700 root before handoff; approval/ledger were untouched. All retained private artifacts are now0600/single-link. Temporary launch/preparation scripts were removed after evidence extraction.

Only the allowed public aggregate fields and sanitized control/timing evidence are retained publicly. Individual reviews/reviewer identities/raw responses were discarded by the reviewed in-memory path and never saved. Generic diagnostics contained no credentials or personal identity; no real credential entry occurred. Original approval/identity/ledger and raw Mojito outputs remain protected privately; temporary private evidence is not an application data store or activation input. Python process completion/cleanup is not a claim of forensic memory erasure.

## Additional Mojito inspection —14 authorized reads complete

[Redacted findings](phase-5-r1-results/mojito-prerequisites.json) retain only approved nonidentifying facts. Existing IPv4 strict host-key alias/authentication was used, with BatchMode, no forwarding/sudo/key/configuration change. Exact commands and expected nonzero classifications are recorded in the [updated installation proposal](PHASE-5-MOJITO-DOCKER-PROPOSAL.md). No extra remote command followed.

- Ubuntu26.04/resolute, amd64. The eleven named Docker/containerd/runc/Podman/Compose/Buildx packages were not returned by dpkg-query; this does not prove absence of manually installed software. Installed prerequisites returned: ca-certificates20261130ubuntu0.26.04.1, curl8.18.0-1ubuntu2.8, gnupg2.4.8-4ubuntu3.1.
- docker.service/docker.socket/containerd.service were inactive and enabled-state not-found. Query exit4 is expected here, not an inspection transport failure.
- Candidate Engine storage: ext4/rw, about205GiB available at inspection. cgroup2fs confirms v2, not tested controller enforcement or backup failure-domain independence.
- IPv4 forwarding1, IPv6 forwarding0; both families have default routes. No inspected nondefault IPv4 route overlapped the standard172.17/16 bridge range. No final container pools/subnet were selected; policy routing, VPNs, other namespaces and effective firewall rules remain unqualified.
- No TCP listeners returned on443/2375/2376 at the snapshot. This is not reachability/firewall/TLS or future port availability proof.
- Candidate numeric UID/GID10001 lookups returned no entry (exit2), without reserving identity, creating accounts or proving existing file/process collision freedom.

Overall exit codes0,0,1,4,4,0,0,0,0,0,0,0,2,2. Raw addresses, routes/interfaces/gateways, host/account identities, storage devices and paths are not committed. Existing IPv4 forwarding is a specific reason to review Docker FORWARD/NAT effects and unrelated routing before startup. These limited reads do not establish full firewall or unrelated-service compatibility.

## Accepted infrastructure decision — not installation authority

Conventional Docker Engine, operator-only sudo administration and nonroot application containers are accepted as the proposed architecture. No interactive-account docker-group membership, exposed Engine TCP API or container-mounted Docker socket. Supported functionally compatible Compose successors are now permitted; the selected proposal is official **signed APT-managed Compose5.8.1**, not manualv2. Preserve every effective isolation/resource/ownership/network/HTTPS requirement and Unraid portability.

The exact candidate transaction remains Docker Engine/CLI5:29.10.1, containerd2.4.2-4, Buildx0.39.1 and Compose5.8.1, with the full Ubuntu26.04/resolute package versions and Signed-By/fingerprint chain in the [proposal](PHASE-5-MOJITO-DOCKER-PROPOSAL.md). It still requires host source/key/plugin collision checks, approved repository/index preparation, supported-candidate/advisory refresh, dependency/removal/service transaction preview, explicit firewall/routing/address-plan compatibility, protected destination/UID/GID/backup decisions and a finite privileged change/rollback approval. Proposed further bounded/privileged read forms are not executed. No apt update, install, sudo, group/service/firewall/directory change or deployment occurred on Mojito.

## Verification and next separate decision

This is an **evidence/documentation-only continuation** after the unchanged approved implementing tree. All1179 prior regression identities, application/assets/migrationsv1–v21, dependencies/container inputs, finite S/R/A and separate November acquisition/build tools, historical evidence and consumed ledgers remain exact. [Preservation](phase-5-r1-results/preservation.json) compares baseline bytes. Local verification checks evidence count sums/schema/allowlists/ledger consistency, redaction, secret scan, diff and documentation links; the full local synthetic/browser/container cycle was not repeated. Accepted implementing-head CI remains engineering evidence; normal branch-push CI is left unchanged rather than bypassed. No new live qualification follows from CI.

Recommend **S-1 as the next separately approved finite operation**, after independent review of this result and final published tree/runtime: one owner-confirmed private identity/key, exact include-free scope, owned+recent(count100), two calls max/zero retries, protected hidden input/private coverage comparison,16MiB/20k rows,10s request/30s HTTP cohort and fresh independent authority/ledger. No S-1 approval, personal identity or key has been created/entered. A-1 remains separate; C-1 November is accepted preferred operational source but acquisition/build and ordinary selection remain unapproved, with licensing/recipient gates and old Phase4 ledger permanently spent.

Mandatory PRICE-01 remains HOLD; no ITAD request/inquiry sending, CheapShark substitution or correspondence. Accepted narrow E-3/E-6 exceptions remain; E-1/2/4/5 outstanding and N-1 deferred. Exact-image eleven-CVE applicability remains limited to accepted8b26 candidate, expiring December12,2026 Eastern or earlier before deployment/material change; refresh advisories/audit for the exact eventual deployment candidate. No full SEC-07/production/security/v1 acceptance. No S-1/A-1 dispatch, C-1 acquisition/build, application/provider schedule activation, host modification/deployment, final PR, merge or release.

Stop for independent review of actual R-1 results and the host prerequisite findings.
