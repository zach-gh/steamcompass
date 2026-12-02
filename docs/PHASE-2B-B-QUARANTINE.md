# Category B bounded oversized-record qualification — 2026-12-01

## Authority and scope

The maintainer reviewed `ccf60011fc63f7e1b52a378d302322cd1a91a3e3` and approved Option 2 for **private qualification only**: one fresh acquisition of the same pinned October archive, then one pinned November acquisition only after complete October characterization passes both exclusion thresholds. Maximum two requests, no retries, no other archives or Category A requests. All original resource ceilings remain. Final Phase 2B HOLD, C/D, activation, personal data/credentials, licensed-cache publication/redistribution, deployment, PR, merge and Phase 3 remain closed. This does not authorize adopting quarantine in the application's importer.

Verified published/local baseline and clean existing checkout before changes. Stay on `codex/phase-2b-library-compatibility`. All 423 previous cases retained; v1–v6, application source and dependency lock unchanged. The review, original ProtonDB and diagnostic continuation ledgers remain byte-identical. The new exclusive, durable `quarantine.json` ledger consumes intent before dispatch and refuses all repeat invocations; prior execution guards remain intact.

## Acceptance mapping and mandatory synthetic preflight

Qualification work supports **COMP-01, COMP-03, OPS-01/02 and SEC-06/07/08**; it does not establish final acceptance of these application features.

- **SC-2B-QR01 — bounded validation/discard:** authored recursive JSON grammar, 8 KiB input windows, byte-counted 128 KiB record capture; stops capture immediately on crossing the limit. Large values are consumed in bounded spans; no oversized token/record reaches `json.loads`, ijson, canonical serialization, HMAC or disk spill. Only completely validated ordinary records are materialized. Existing application importer remains untouched.
- **SC-2B-QR02 — syntax and duplicate protection:** validate top-level report-object array, delimiters, strings/control characters/escapes, incremental strict UTF-8 including split multibyte sequences, JSON numbers/literals and all nested object/array grammar. Max nesting 16 includes root array. Exact decoded-key equality catches equivalent escaped keys, including Unicode. Active keys across all frames have a fixed conservative 128 KiB accounting budget (`80 + 4 × decoded length` each); a single encoded key is also bounded by 128 KiB. Any key-budget ambiguity/exhaustion is fatal, not a dropped duplicate check. No unbounded key hash set or probabilistic digest equality. RFC JSON escape grammar permits escaped lone surrogate code units as Python's decoder does; raw invalid UTF-8 is always fatal. No repair/restart of a failed parser or brace/comma search.
- **SC-2B-QR03 — thresholds/accounting:** max 1,000 oversized exclusions enforced during processing, including immediately when a further record crosses the cap; max 0.1% evaluated only after complete JSON and archive integrity validation with integer comparison `oversized × 1000 <= total`. Small prefixes are not prematurely rejected. A completed percentage-policy failure retains sanitized aggregates with HOLD and prevents November. Total includes quarantined reports; exclusions are never passed as ordinary empty objects.
- **SC-2B-QR04 — eligible populations:** canonical-content HMAC only for fully materialized records; structural-eligible canonical and coarse-equivalence populations remain separate. No raw-byte digest method is introduced. Oversized records have no inferred AppID, timestamp, verdict, context, schema or identity and are excluded from these coverage and duplicate/overlap populations. All semantic normalization remains intentionally unqualified; JSON validity and base structural predicates are separate from semantic normalization.
- **SC-2B-QR05 — authorization/resources/cleanup:** independent ledger, original hashes, single request per archive including failed attempts, no retry, conditional November dispatch. Private temporary directory, SQLite MEMORY journal/temp storage within 1 GiB address space, page-count/file cap, bounded readers and wall timers retained. RSS/storage checks at least every MiB consumed through the validator and batch/acquisition checks; OS address-space cap is continuous. Outer 900-second timer includes statistics/overlap. Failure and SIGINT/SIGTERM unwind storage and persist fixed redacted diagnostics, never upstream error text.

**491 tests passed on Python 3.12.16, 3.13.18 and 3.14.10** (423 retained + 68 new). Each environment passed Ruff, formatting, strict mypy over the existing 27 application modules, installed CLI/version, configuration and network-guarded synthetic synchronization; 48 installed application source files match checkout. New developer tools are linted and tested; they are outside the project's existing mypy scope. See [preflight](phase-2b-qualification/quarantine-preflight.json) and [3.12](phase-2b-qualification/quarantine-quality-3.12.json), [3.13](phase-2b-qualification/quarantine-quality-3.13.json), [3.14](phase-2b-qualification/quarantine-quality-3.14.json).

Fixtures cover below/exact/one-byte-over 128 KiB, multi-megabyte single tokens, numbers/arrays, first/last/consecutive oversize, valid next record, nested structures, escaped delimiters/quotes/backslashes, split UTF-8, malformed UTF-8/escapes/numbers/delimiters, exact duplicate decoded keys inside oversized records, truncation/depth/key budget, corrupt/truncated gzip/TAR, count/byte/time/RSS/SQLite exhaustion, 1,000/1,001 and 999/1,000/1,001 denominator boundaries, accounting/overlap, interruption/cleanup, durable exhausted requests, conditional November and retained October after November failure. Actual SQLite-full and enforced RSS failures complement injected runner failures. Global caps remain independently active; not every OS/filesystem failure is reproducible.

Generated 2 MiB vs 32 MiB single-string values used **157,892 vs 157,852 bytes** peak traced Python allocations respectively, without proportional accumulation. Backend spy rejects any `json.loads` argument above 128 KiB; discarded values never reach it. These are Python-allocation measurements, not whole-process RSS. Representative generated pair: **12,001 reports / 4,797,154 member bytes each**, 12,000 distinct ordinary observations plus one 2 MiB oversized object; two complete streams/queries/overlap took **2.121s**, staging **1,081,344 bytes**, process HWM **54,968,320 bytes**. Both eligible populations intersect at 12,000. Synthetic private storage was removed. This demonstrates bounded behavior on authored input, not a worst-case runtime guarantee.

## Unchanged ceilings and validation limits

96 MiB compressed; 600 MiB expanded; 550 MiB JSON member; 128 KiB materialized encoded record; nesting 16; five million total records including exclusions; 256 MiB SQLite; existing memory rollback journal under the same 1 GiB RSS/address-space caps; 2 GiB free disk; 600s acquisition and 900s complete characterization per archive. Discarded content counts toward member/expanded/time/record budgets. TLS/fixed immutable origin, no redirects/proxy credentials, exact compressed length, Git object SHA1 and SHA256; exact regular member name/size; no extraction/PAX/GNU member processing; gzip checksum/EOF and TAR padding/trailer checks remain mandatory.

A quarantined record has a complete validated JSON boundary and measured encoded length, not merely a boundary scan. Its schema/semantics and nonidentifying attribute coverage are unassessed. If syntax, exact duplicate checking, boundary, depth or resource safety cannot be established, the entire archive stops. Read-ahead diagnostics remain lower bounds/cursors, not exact failure indexes. Structural rejection means an ordinary materialized object fails basic AppID/time/container predicates; it is distinct from a fatal JSON syntax failure or an oversized unassessed record. Semantic-unqualified counts apply to materialized reports; excluded reports are separately unassessed. No double-counting these categories as disjoint population totals.

## Actual results

**Complete bounded stream characterization; both exclusion thresholds passed; semantic normalization and final Phase 2B remain HOLD.** Exactly **two new acquisition requests**, one October and one conditional November, zero retries. Historical total: three October acquisitions across the three independent authorizations, one November; Category A remains eight total and zero new. All new authority is consumed; no further acquisitions.

The immutable repository commit for both archives is `beb766004cd58e386e59e85e86f5212728f86a63`. Both contain exactly the pinned regular `reports_piiremoved.json` member. Compressed size, Git-blob identity and SHA256 were all verified before characterization:

| Identity | October | November |
|---|---|---|
| Archive | `reports/reports_oct1_2026.tar.gz` | `reports/reports_nov1_2026.tar.gz` |
| Compressed bytes | 71,531,147 | 72,586,929 |
| Member bytes | 529,417,993 | 536,876,505 |
| Git blob | `7464b5d6d382ca525b80bcbd20cefc16bb35f4ba` | `f7cc83789b70458f5bae84fbce59fa14099db918` |
| SHA256 | `6f08003de88ede39f30c5040849072f59cb723ef9768851645edb34e4e45dbd6` | `1b32ce9a5a2a6568549109b11625fa27bab840060b1623a68c3ee6ab593f4101` |

[quarantine.json](phase-2b-qualification/quarantine.json) is the original sanitized measured ledger, not a replacement for any old evidence.

| Reconciled population / size | October | November |
|---|---:|---:|
| Total encountered | 395,467 | 400,906 |
| Fully materialized | 395,464 | 400,903 |
| Complete oversized quarantines | 3 | 3 |
| Oversized exclusion percent | 0.000758597% | 0.000748305% |
| Fatal JSON structural failures | 0 | 0 |
| Materialized base-structure accepted | 395,464 | 400,903 |
| Materialized base-structure rejected | 0 | 0 |
| Oversized base structure unassessed | 3 | 3 |
| Semantically normalized | 0 | 0 |
| Materialized semantically unqualified | 395,464 | 400,903 |
| Oversized semantically unassessed | 3 | 3 |
| Largest ordinary encoded record | 80,962 bytes | 80,962 bytes |
| Complete oversized size min–max | 283,423–1,054,087 bytes | 283,423–1,054,087 bytes |

Total = materialized + oversized; materialized = base accepted + base rejected = semantically normalized + semantically unqualified. Syntax-valid oversized objects are neither semantically qualified nor base-structure rejected. These overlapping structural/semantic views must not be summed together. There were no malformed/truncated/duplicate-key/resource failure stops. The three exclusions in each archive lack safely established semantic attributes; no verdict/AppID/hardware/date/schema or cross-export identity is inferred. Equal count/size ranges do not prove they are the same reports.

| Content statistics (ordinary eligible population only) | October | November |
|---|---:|---:|
| Canonical-content distinct | 395,297 | 400,736 |
| Canonical repeated occurrences | 167 | 167 |
| Coarse-equivalent distinct | 395,295 | 400,734 |
| Coarse repeated occurrences | 169 | 169 |

All ordinary records happened to satisfy base eligibility, so canonical and structural-eligible canonical counts coincide in this run. This is not a general equivalence of those categories. No digest or canonical calculation was applied to oversized reports.

| Eligible cross-export overlap (distinct keys) | Both | October only | November only |
|---|---:|---:|---:|
| Canonical-content equality | 395,297 | 0 | 5,439 |
| Structural-eligible canonical equality | 395,297 | 0 | 5,439 |
| Coarse equivalence | 395,295 | 0 | 5,439 |
| AppID coverage | 34,293 | 0 | 476 |

Ordinary AppID coverage: October34,293; November34,769. Observed overlap strongly supports replacement rather than adding monthly totals for this eligible population. It does not qualify persistent report identity, independent sample count or excluded-report overlap.

All ordinary timestamp values were integers interpreted as plausible Unix seconds: October395,464; November400,903. Their observed range was **2019-10-28T21:47:07Z–2026-10-01T15:31:17Z** and **2019-10-28T21:47:07Z–2026-11-02T03:17:27Z** respectively. Thus the archive's filename is not an exact month-boundary cutoff. Candidate 2019 structures103,116 each; candidate 2022 variant structures292,234/297,673; unresolved114 each. These are structural classifiers, not qualified generation semantics. No prefix assumption is used for the full eligible population.

Safe field/type coverage confirms ordinary root app/responses/systemInfo objects and timestamp integers throughout, with `app.steam` objects throughout. Responses show mixed string/structured fields (e.g. notes/follow-up/customizations), so do not flatten the actual generations into the invented synthetic schema. Unknown names remain generic field-occurrence counts, **not record-presence counts**: an `other_field` count can exceed population size because multiple unknown keys share that bucket. All permitted coverage rows and transition cross-tabs are in the ledger; no arbitrary names/values are published.

Ordinary compatibility-context coverage remains heuristic and coarse: Linux-family OS341,188/344,407, other54,272/56,492, missing4/4; unqualified Proton major372,979/378,294. Safe variant counts and vendor buckets are available in the ledger. Such high version uncertainty and unresolved shapes require separate normalization work; no FPS, exact ProtonDB tier, Steam Deck status, device guarantee or compatibility probability is inferred. All coverage/date/context findings exclude the oversized population.

| Measured resource / timing | October | November |
|---|---:|---:|
| Acquisition | 1.220s | 1.545s |
| Recorded parse/summary elapsed | 93.240s | 94.556s |
| Expanded bytes consumed | 529,428,480 | 536,883,200 |
| Staging SQLite bytes | 35,782,656 | 36,360,192 |
| On-disk journal observed | 0 | 0 |
| Reported process HWM at archive summary | 54,349,824 bytes | 55,029,760 bytes |

Final process HWM was **55,037,952 bytes (~52.49 MiB)**; SQLite observed high-water **36,360,192 bytes (~34.68 MiB)**. The final HWM includes overlap queries and cleanup. Recorded parse/summary values are captured before duplicate/overlap SQL completes; the outer 900-second timer includes those queries as required. Whole first-intent-to-finished ledger interval was **195.851s**, including both downloads, the5s inter-archive spacing, parsing, queries and cleanup. Kernel caps recorded: address space1,073,741,824 bytes, file size268,435,456 bytes, core0. No ceiling increase, disk spill, application-cache publication or provider activation occurred.

Both raw archives were removed after characterization; all transient digest/analysis data was removed with the private directory. Process exit0, both archives complete, `normalizer_called=false`, `cache_activated=false`, `temporary_directory_removed=true`, `original_ledgers_unchanged=true`. Independent post-run checks confirmed no qualifier directory remains and byte equality of all three original ledgers against the accepted checkpoint. No artifact retention or additional data request is needed for this handoff.

## Remaining normalization, counting and integration decisions

Treat source timestamps, snapshot generation and retrieval time as distinct. Establish typed contracts separately for the 2019 questionnaire candidates, 2022 variant candidates and unresolved structures. Current structural checks only establish a unique usable AppID, a plausible seconds/milliseconds timestamp and response/system containers. The safe field/type and transition cross-tabs are evidence for designing those contracts, not authorization to infer their meaning from field presence. Native, official/experimental/GE/older/not-listed variants require explicit interpretation, and unqualified Proton-version/hardware/OS buckets must remain unknown rather than guessed. Do not treat generic vendor buckets as exact hardware benchmarks or device identity. Free-text notes, custom commands and arbitrary names are not needed for proposed normalization.

Propose **whole-generation replacement**, not addition of monthly totals: retain one explicitly identified qualified generation, build a separate licensed staging boundary and atomically replace only after its accepted policy/validation gates pass. Cross-export content equality demonstrates reappearance of equal content in the eligible population; it cannot identify persistent reports, changed/deleted reports, independent reporters or all excluded content. Canonical equality can establish identical content; coarse equality can unite distinct observations and undercount. Neither is a verified real-report identity or permission to deduplicate reports automatically. Present total/eligible/excluded denominators separately; do not claim full-population overlap completeness or statistical representativeness from a small exclusion percentage.

The application's importer still has its existing strict whole-archive fail-stop behavior and synthetic-only generation acceptance. A separate reviewed proposal must address whether/how to adopt this quarantine mechanism, acceptable coverage/exclusion display and counting semantics, generation contracts, continued bounds/fault verification, source/freshness/uncertainty UI and rollback before real-data import is enabled. Success here grants none of those activation rights.

Keep ODbL database and DbCL contents provenance/attribution separate from MIT code and all personal/authentication records. [Pinned upstream attribution/license source](https://github.com/bdefore/protondb-data/blob/beb766004cd58e386e59e85e86f5212728f86a63/README.md) remains the established source. Decide derived-cache modification/provenance, derivative-access and distribution/public-use obligations explicitly before activation. This private analysis publishes only redacted aggregates; no archive, raw record, record digest, transient analysis database or licensed derivative bundle accompanies this checkpoint. Category A remains accepted with no further requests; C/D and other provider/license/access gates remain open decisions.

## Cleanup and interruption limits

SQLite and stream handles close before the protected temporary directory is removed on success, failure or ordinary SIGINT/SIGTERM. Request intent remains consumed after interruption; no invocation can renew it. Independent post-run checks compare all three prior ledgers with the accepted Git objects and check that no `steamcompass-b-quarantine-*` directory remains. No application-cache publication function is called. Linux resource snapshots are retained as measured, including whole-process HWM; do not substitute a smaller post-cleanup RSS for peak.

SIGKILL, host loss, storage or permission failure cannot guarantee immediate artifact deletion. After confirming no qualifier remains active, remove only the particular protected directory owned by the interrupted run; never bulk-delete `/tmp`, import leftover data, delete/reset a ledger or rerun to renew authority. Preserve the sanitized consumed-intent ledger and report cleanup uncertainty for review.

Final Phase 2B remains **HOLD** pending independent review and separate schema/counting/licensing/integration/activation decisions. No final PR, merge, live provider activation, personal data, deployment or Phase 3. Stop after this handoff.
