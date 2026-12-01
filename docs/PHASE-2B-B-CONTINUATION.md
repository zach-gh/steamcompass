# Category B diagnostic continuation — 2026-12-01

**Result: diagnostic obtained; Category B / final Phase2B HOLD.** One additional October request; no November request, no retry, no CategoryA call, no application cache/import/activation, credentials, personal data, deployment, PR, merge or Phase3.

## Authorization and baseline

Maintainer reviewed `35d6a7bea2da001f6db3af505d55684e1d1cd184`, accepted limited CategoryA, and authorized exactly one additional pinned October acquisition, followed by exactly one pinned November acquisition **only if October fully characterizes without a stop**. No automatic retries, including transient acquisition failures, and no ceiling increases. Continue same checkout and branch. All412 existing cases and immutable v1–v6 remain required.

Verified local/published baseline and both original ledgers before dispatch. Original `protondb.json` and `reviews.json` were independently compared byte-for-byte with the accepted Git objects before and after execution. They remain unchanged; the original failing guard is still unknown. The new result does not retrospectively amend that original failure.

## Required pre-execution corrections and evidence

[continuation-preflight.json](phase-2b-qualification/continuation-preflight.json) records **423 passing cases** (all412 retained plus11 new) and passing Ruff/format/strict mypy before any additional request.

- **SC-2B-Q01:** October now requires the already-established SHA256, Git object, exact compressed size, regular member name and exact member size, not rediscovery with an unspecified digest. November immutable commit/blob/size/digest and historical member size remain pinned.
- **SC-2B-Q02:** distinct authorization argument and `continuation.json`; exclusive durable initial creation prevents concurrent/repeated invocation. Intent is fsynced before dispatch and consumes authority even if acquisition fails. Exactly one request per archive, zero retries. November requires a complete October result. Tests cover repeated/exhausted authority, network/digest/member/parse failure, ordinary interruption, conditional dispatch and preserved completed October evidence on a later November failure. Neither the original ledger nor its execution guard is bypassed.
- **SC-2B-Q03:** fixed redacted failure labels, separate acquisition/parse timing, stage, compressed/expanded/member positions, nesting/record counters, emitted-record lower bound, current/peak RSS and observed logical/file SQLite size are retained before stream/DB cleanup. SIGINT/ordinary interruption unwinds temporary storage; SIGTERM is translated to a safe stop. Parser read-ahead is explicit. No raw snippet, field value or exact failing-record index is emitted.
- **SC-2B-Q04:** exact-content HMAC digest stored once, with separate per-export total and eligible counters; coarse keys remain separate. Synthetic comparison against legacy three-category storage produces identical duplicates/intersections for repeated content, distinct content sharing a coarse key, cross-export matches and asymmetric eligibility. The fixture requires3 exact entries instead of6 duplicated exact/eligible entries. This proves statistic equivalence/storage reduction for the fixture, not actual report identity or a measured production speedup.
- **SC-2B-Q05:** explicit finite allowlists for root/app/responses/systemInfo structural field names. Every unknown name is a generic `other_field`; types remain bounded. Synthetic personal-looking keys are absent from both the helper and full analyzer public output. This safeguard also applies to the legacy structural analyzer.

No application code, dependencies, database migrations, provider activation gates or UI behavior changed. Only qualification tooling, tests, authority/evidence records and precise public-hash scan exceptions changed.

## Final synthetic verification

All **423 tests passed** on Python **3.12.16, 3.13.18 and 3.14.10**, retaining all412 existing cases. Each environment also passed Ruff, formatting, strict mypy, installed CLI/version, configuration validation and network-guarded synthetic synchronization. All48 installed application source files match this checkout. Machine-readable results: [3.12](phase-2b-qualification/continuation-quality-3.12.json), [3.13](phase-2b-qualification/continuation-quality-3.13.json), [3.14](phase-2b-qualification/continuation-quality-3.14.json). The application source/dependencies/UI are unchanged; existing browser/build evidence is not represented as newly executed. Public-source secret scan and whitespace checks passed before publication. Hosted CI status is checked after publication; no final PR is opened to trigger it.

## Actual acquisition and identity verification

Exactly **one additional archive request** was made. This brings CategoryB history to two October requests total (one original, one authorized continuation). CategoryA remains eight accepted requests total, zero additional. The conditional November authority was not exercised because October stopped; it cannot be repurposed for another October request.

Source: `bdefore/protondb-data@beb766004cd58e386e59e85e86f5212728f86a63`, `reports/reports_oct1_2026.tar.gz`.

| Fact | Verified continuation result |
|---|---|
| Compressed bytes | 71,531,147 |
| Git blob | `7464b5d6d382ca525b80bcbd20cefc16bb35f4ba` |
| SHA256 | `6f08003de88ede39f30c5040849072f59cb723ef9768851645edb34e4e45dbd6` |
| Regular JSON member | `reports_piiremoved.json` |
| Member bytes | 529,417,993 |
| Acquisition duration | 1.503s |

Git identity uses SHA1 of `blob <decimal byte length>\0` plus all compressed bytes, not raw-file SHA1. Both known digests and size were required before member verification; exact member facts were required before characterization. TLS verified, fixed immutable HTTPS origin, no redirects/proxy environment/credentials/cookies, no extra endpoint or dataset. The raw archive was never extracted.

## Precise stop and measured partial diagnostics

The recorded stop is **`report size exceeded`**. The encoded-record byte counter reached **131,073**, exceeding the unchanged **131,072-byte /128KiB** bound by one. This is the first byte beyond the guard, **not the full encoded length of that report**. The field/value causing the size was not inspected or logged.

[continuation.json](phase-2b-qualification/continuation.json) preserves the original measured continuation output:

| Diagnostic | Observed at stop |
|---|---:|
| Processing stage | records |
| Parse elapsed | 13.809s |
| Fully emitted record lower bound | 69,041 |
| Base structural predicates satisfied | 69,041 |
| Invalid among fully emitted prefix | 0 |
| Semantically normalized | 0 |
| Semantically unqualified | 69,041 |
| Compressed cursor | 11,534,346 bytes |
| Expanded cursor | 85,066,240 bytes |
| JSON member cursor | 85,065,728 bytes |
| Current nesting depth | 3 |
| Record counter | 131,073 bytes |
| Largest reported RSS/HWM snapshot | 48,590,848 bytes (~46.34MiB) |
| Observed SQLite logical/file high-water | 6,275,072 bytes (~5.98MiB) |
| Observed on-disk journal | 0 bytes (memory rollback journal) |

Compressed/gzip/JSON parser buffers read ahead. The lower bound counts objects fully yielded before the guard, not every object touched in a prefetched block. **Do not label the offending report as exactly number69,042**, infer its AppID/author/field, or present cursors as exact offending byte offsets. Linux `/proc` memory snapshots are preserved as reported; use the maximum observed snapshot rather than treating the smaller post-cleanup reading as the run's maximum.

The whole archive did not finish. Prefix counts are **not** full-export totals. Timestamp-unit/date, field/type/context/generation, AppID coverage and duplicate summaries are not exported as complete results after this abort. Actual duplicate/overlap findings remain unavailable; no November bytes were requested. The transient prefix digest database was destroyed, not retained for later unauthorized analysis. No conclusions about cumulative exports, report independence, supported tiers or compatibility probability follow from this prefix.

## Limits, fail-stop and cleanup

All approved ceilings remained:96MiB compressed,600MiB expanded,550MiB JSON member,128KiB encoded record,depth16,5million records,256MiB SQLite staging, existing memory rollback journal under the same1GiB address-space/RSS ceiling,2GiB free-disk preflight,600s download and900s complete-characterization deadlines. The ledger records actual kernel resource limits (address space/file size/core dumps), not only requested settings. SQLite page count and bounded readers actively enforce storage/stream ceilings; no disk temp spill is introduced. The outer characterization timer covers parsing and statistical queries. No guard, record validation or limit was skipped or raised.

On the stop, the process returned **exit2**, did not dispatch November, closed SQLite/streams, removed the protected directory and all raw/digest/analysis artifacts, and persisted redacted diagnostics. Independent checks found no continuation directories remaining and verified original ledgers unchanged. Tests verify cleanup on failure and ordinary interruption. SIGKILL, host loss and hardware/filesystem failure cannot guarantee immediate cleanup; after confirming no qualifier is running, remove only the specific protected `steamcompass-b-continuation-*` directory owned by that run. Never import leftovers into application state, reset/delete a request ledger to renew authority or use broad `/tmp` deletion.

## Normalization/counting/licensing decisions still required

The continuation confirms an encoded report crosses128KiB in the pinned October export. Its full size is unknown. **Do not raise a cap blindly** or silently discard the report. The existing whole-archive fail-stop policy correctly prevents full qualification at this bound. No further acquisitions are authorized under this stopped continuation.

Next decision options for separate review:

1. Retain the current whole-archive fail-stop and keep actual report integration HOLD.
2. Explicitly authorize a separately designed bounded oversized-record quarantine policy: retain all global memory/byte/depth/time limits, validate syntax while streaming/discarding rejected content, count exclusions and uncertainty, never silently drop them. This changes the stop policy and requires approval and synthetic fault/resource tests **before** any new acquisition.
3. Propose a specifically justified larger record ceiling only after explicit ceiling-review authorization; the current observations do not establish what full size would suffice.

Any subsequent diagnostic/data run needs a fresh explicit acquisition budget for the same immutable archives; the unused conditional November request is not authority to retry October. CategoryA remains closed, C/D remain unauthorized.

Actual semantic schema normalization is still unqualified. Keep unknown generations distinct; the prefix satisfied only basic AppID/time/container predicates, not full semantic contracts or full2019/2022 coverage. Until both full exports and overlap are characterized, propose whole-generation replacement rather than adding monthly counts, keep exact-content equality separate from persistent report identity, and do not merge coarse-equivalent reports as if they were one. No actual counting/dedup policy is activated.

Maintain [source attribution](https://github.com/bdefore/protondb-data/blob/beb766004cd58e386e59e85e86f5212728f86a63/README.md) and ODbL database/DbCL contents provenance, separately from MIT code. This authorized private analysis and public redacted diagnostic handoff do not authorize dataset/derivative redistribution, real licensed-cache activation or public use. A compliant derivative-access/alteration/provenance approach and separation from all personal SteamCompass records still need review. No actual provider reports, record-level HMACs, hardware strings, notes or identities enter fixtures/source/images.

Final Phase2B remains **HOLD** pending the record-policy decision, complete allowed characterization and all outstanding provider/license/activation gates. No premature final PR, merge, deployment or Phase3. Stop at this diagnostic handoff.
