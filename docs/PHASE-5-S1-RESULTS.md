# Phase 5 actual S-1 qualification and infrastructure review

Maintainer accepts [752fcd1](https://github.com/zach-gh/steamcompass/commit/752fcd1cb872a33a737112302b3847dccbc2fa04) and R-1 PASS_FINITE_AGGREGATE, without recurring review quota/cache/activation acceptance. This checkpoint records the separately authorized S-1 and seven nonprivileged plus three operator-admin firewall reads. **Full production/security and public v1 remain HOLD.** No implementation change was required.

## S-1 outcome — PASS_FINITE_OWNER_COMPARISON

The unchanged approved752fcd1 implementation completed one owner-confirmed private library exercise: GetOwnedGames/v1 with include_appinfo=true, include_played_free_games=false and no AppID filter, then GetRecentlyPlayedGames/v1 count100. **Two durable dispatch intents, two confirmed normalized HTTP200 responses, zero retries/resumption.**

| Operation | Normalization outcome | Disposition |
|---|---|---|
|Owned library, exact approved scope|complete|Declared population reconciled under the reviewed bounded normalizer; private comparison accepted|
|Recently played, count100 bound|complete|Reviewed normalizer accepted supported population; private comparison accepted|

The maintainer privately entered the SteamID64 twice, confirmed ownership/scope before approval and entered the existing key only in the reviewed hidden-input prompt. After responses, the maintainer confirmed requested identity, coverage and counts in the private terminal comparison. No key was supplied to the agent conversation, preparation helper, arguments, environment or approval JSON. Actual key input remained entirely inside the unchanged runner.

The identity is **request-bound and owner-confirmed, not provider-echo verified**. A complete normalization and owner comparison do not independently prove every upstream ownership category or every metric's real-world accuracy. Explicit valid-empty, missing/ambiguous, partial/inconsistent and private/unavailable outcomes were not induced in this actual cohort; no zero ownership/playtime conclusion follows for those cases. Missing nullable metrics remain unknown under the accepted contract. No further request was made to test an edge case.

[Permitted outcome result](phase-5-s1-results/normalization-result.json), [execution/contract/timing](phase-5-s1-results/execution.json), [durable ledger disposition](phase-5-s1-results/ledger-disposition.json), [preflight/privacy disposition](phase-5-s1-results/preflight-privacy.json). No private identity, game counts/AppIDs/titles/playtime, raw personal responses or response hashes appear in public evidence.

## Preflight, timing and permanent consumption

Fresh no-network preflight and actual execution both bound exact752fcd1, clean Git tree, complete executable/lock/installed-source equality, distribution RECORD integrity, interpreter/stdlib/native-library identity and protected local approval/ledger storage. The operator repeated preflight immediately before creating the single private S-1 approval, after protected owner confirmation/readiness. The record bound the exact emitted identity, fresh authorization ID, private file/root, owner-confirmed identity, include_free=false and a one-hour expiry. Full runtime/approval identifiers remain private.

The owner used their own trusted interactive terminal. The agent never read that terminal's private input/comparison. The operator preparation helper only created the authorized private record and launched the original entry; no transport/normalizer/deadline code or installed dependency changed. Whole-cohort consumption was exclusive/fsynced before hidden key entry; intents were fsynced before DNS/TLS. Six ledger states: consumed, owned intent, owned complete, recent intent, recent complete, final complete. The original persistent0700/0600 single-link private approval and ledger are **permanently spent**, never replaced/deleted/resumed. R-1 and the prior November qualification ledgers remain spent and untouched.

Invocation window:2026-12-05T22:12:35.799840–22:13:01.082737UTC (17:12–17:13 Eastern);25.282887s monotonic wall time, including hidden human input, full runtime attestation, HTTP cohort, enforced spacing and final human comparison. Separate wire/request timings were not recorded and are not invented. The reviewed limits remained16MiB/20,000 rows,10s request/30s complete HTTP cohort, five-second minimum completed-response spacing, separate120s key/comparison periods, fixed verified TLS/public peer, no proxy/keylogging/redirect/retry/alternate-peer fallback and independent native watchdog.

No failure, material execution defect or unexpected schema/population behavior was observed in this finite run. S-1 does not authorize personal-library synchronization, recurring access, reconciliation/removal, provider schedules or application activation. The private comparison was transient terminal output, not an operational database. Raw personal bodies/game records were never retained or imported. Only private consent/control records and allowlisted public outcomes/timing remain; process completion is not a forensic memory-erasure claim. Temporary preparation scripts outside the protected operation archive were removed; operator-only helper source remains0600 for audit and refuses duplicate operation. Original private authority/ledger and firewall captures remain protected for review.

## Mojito prerequisite and firewall findings

[Seven-read results](phase-5-s1-results/mojito-nonprivileged.json) and [redacted firewall assessment](phase-5-s1-results/mojito-firewall-assessment.json) supplement the accepted prior inspection. Existing strict SSH/authentication was used; the seven exact nonprivileged reads returned1,1,1,1,0,0,0. No queried runtime command name returned; proposed source/key/manual-plugin files were absent. UFW service active, firewalld inactive, iptables1.8.11 nf_tables compatibility, nftables1.1.6.

The maintainer ran exactly sudo iptables-save, sudo ip6tables-save and sudo nft list ruleset from their secure terminal; all three returned0. No other privileged operation ran. Password input stayed in SSH sudo prompts, never in the agent conversation or a credential file. Raw rules/routes/interfaces/addresses and unrelated product details stay private.

Both compatibility filter tables have INPUT/FORWARD/OUTPUT ACCEPT. Existing non-Docker forwarding/NAT/marking/raw filtering and an early native inet restriction at input/forward priority-110 must be preserved. That policy intentionally restricts one existing network's host access, egress, IPv6 and private/special-use destinations. It is not a blank host firewall; ACCEPT policies coexist with explicit drops. UFW unit activity alone does not establish ownership/enforcement of the inspected rules; no UFW-named rule structure was identified. No complete VPN/virtual-machine/policy-routing/workload inventory is inferred.

[Concrete firewall-compatible proposal](PHASE-5-MOJITO-NETWORK-REVIEW.md) retains the iptables backend on existing nf_tables tools, preserves current forwarding values/policies and all unrelated restrictions, proposes explicit nonoverlapping candidate pools, and separates repository preparation from installation/controlled first start and later deployment. Proposed ranges do not overlap inspected main routes or current NAT source prefixes, but are neither globally proven free nor allocated. Broad private-destination policy matches are isolation constraints, not proof of allocated-network collision. No early guard or UFW rule is to be disabled to accommodate Docker.

## Exact next decisions and remaining gates

Repository-preparation RP-1 needs separate authority for exact source/key bytes/fingerprint, collision handling, index refresh and policy/simulated transaction output only. The signed five-package candidates remain Docker/CLI29.10.1, containerd2.4.2-4, Buildx0.39.1 and APT Compose5.8.1 with full resolute versions in the [package proposal](PHASE-5-MOJITO-DOCKER-PROPOSAL.md). No package installation/startup follows from architecture acceptance or a successful preview.

Installation/first start additionally needs the accepted dependency transaction, current advisories, safe autostart inhibition, validated daemon/network/root-only-socket configuration, explicit ownership/storage/backup and preserved unrelated routing. Actual startup/ingress/client/reload/rollback acceptance remains unexecuted. No repository creation, apt update, package/group/service/directory change, firewall/sysctl edit or deployment occurred on Mojito.

Recommend **separate A-1 authorization** after independent review of this published tree and fresh runtime: independently owner-confirmed identity/existing key, four calls max/zero retries for schema/progress on the pre-reviewed public example AppIDs620/440, not selected from personal library results. Preserve supported/unsupported/private/unavailable distinctions; do not manufacture a supported/unsupported pair. No A-1 record or request exists now. C-1 November operational acquisition/build and ordinary selection remain separately gated, with licensing/recipient requirements and no renewal of the old qualification budget.

Mandatory PRICE-01 remains HOLD; no ITAD request/inquiry sending, CheapShark substitution or correspondence. E-3/E-6 narrow exceptions remain accepted; E-1/2/4/5 outstanding and N-1 deferred. Exact-image eleven-CVE applicability remains bounded to the accepted candidate through December12,2026 Eastern or earlier before deployment/material change; recheck the actual candidate before production. No full SEC-07/production/security/v1 acceptance.

## Acceptance traceability

| IDs | Measured scope and remaining gate |
|---|---|
|LIB-01, CLI-01, SEC-05/08, NFR-04/06|Finite owner-confirmed S-1 completed with privacy/authority controls; ongoing sync, private retention, activation and unobserved failure/coverage cases remain gated|
|REV-01|Accepted R-1 finite evidence/spent ledger preserved; recurring quota/cache permission and activation outstanding|
|OPS-01, NFR-07, SEC-01/06/07/09|Read-only infrastructure/network assessment and proposed repository/install/rollback; actual host changes, ingress, candidate audit, operator recovery and production acceptance unexecuted|
|LIB-03 / E-4|A-1 recommendation only, no actual consent record/key reuse or dispatch|
|COMP-01/03 / C-1|Preferred November source/tools/interpretation retained; no acquisition/build/selection authority or budget renewal|

## Evidence-only verification

[Preservation](phase-5-s1-results/preservation.json) compares all1179 prior test identities' source files, migrationsv1–v21/application/assets, complete reviewed tools, locks/container/workflow inputs and historical artifacts byte-for-byte. Source implementation, dependencies and workflows did not change. Scoped checks validate allowed public fields, ledger/outcome/owner-comparison consistency, timing, read counts/exit classification, redaction, documentation links and secret scan. The full local synthetic cycle was not repeated; normal branch-push CI remains unchanged, with no further live authority implied. Stop for independent review.
