# Public provider validation evidence

Run: 2026-11-30T00:31:38.418777+00:00 (November 29 Eastern). Evidence source: maintainer-provided sanitized terminal output from an authorized run of the standalone standard-library Python validation harness. Not independently executed by the document author; no raw response or archive retained in this repository. No credentials, account access, retries, software installation or application changes. Network and host identity details deliberately excluded.

## Results and exact scope

| Test | HTTP | Disposition |
|---|---|---|
| Steam IUserReviewsService/GetAppReviews/v1 | 200 | PASS — anonymous aggregate query for AppID 620 |
| ITAD /service/shops/v1?country=US | 200 | PASS — public shop list limited shape check |
| ProtonDB pinned report archive | 200 | PASS_ARCHIVE_AND_PREFIX — not full record validation |

### Steam reviews

Request scope: AppID 620; filter=1, languages=["all"], review_type=0, purchase_type=0, num_per_page=1, filter_offtopic_activity=true; URL-encoded input_json; no key. Observed response wrapper response, query_summary fields num_reviews=1, review_score=9, total_negative=5012, total_positive=388355, total_reviews=393367. One review returned, not retained in evidence. Counts reconcile (388355 + 5012 = 393367). Confirms availability of new documented anonymous endpoint and basic aggregate shape for one title and one scope at run time. Does not establish all parameter semantics, storefront parity, rating-code meanings, rate limits, other app types, hardware filters or failure behavior.

### ITAD shops

Country US; 35 shops returned; each entry passed harness checks for integer id, string title and presence of deals/games/update. Steam matched uniquely with shop ID 61. Confirm dynamic discovery; no hardcoded global assumption. No complete schema validation, actual retailer offer/DRM/edition verification, auth, price history or mapping request performed. D-010 remains in force; validate current terms, registration and applicable permission before enabling.

### ProtonDB

Pinned commit beb766004cd58e386e59e85e86f5212728f86a63. Archive reports/reports_nov1_2026.tar.gz. SHA-256 computed from downloaded bytes: 1b32ce9a5a2a6568549109b11625fa27bab840060b1623a68c3ee6ab593f4101. This is a run observation, not verification against an upstream signed checksum.

- Compressed bytes: 72586929
- Expanded TAR bytes: 536883200
- Regular members: 1; total regular member bytes: 536876505
- JSON root: array; sampled records: 20 from bounded prefix; full_record_validation=false
- Top-level field types: app=dict, responses=dict, systemInfo=dict, timestamp=int.
- systemInfo observed fields (all strings): cpu, gpu, gpuDriver, kernel, os, ram.
- responses observed string fields: answerToWhatGame, appSelectionMethod, audioFaults, duration, extra, graphicalFaults, inputFaults, installs, isImpactedByAntiCheat, isMultiplayerImportant, launcher, localMultiplayerAttempted, onlineMultiplayerAppraisal, onlineMultiplayerAttempted, onlineMultiplayerPlayed, opens, performanceFaults, protonVersion, saveGameFaults, significantBugs, stabilityFaults, startsPlay, type, verdict, windowingFaults.
- responses observed object fields: customizationsUsed, followUp, launchFlagsUsed, notes.

Harness downloaded into a temporary directory with bounds, decompressed to a temporary TAR, enumerated members without extraction, and sampled up to 20 records from a 2 MiB prefix. No report values or reporter identifiers were emitted. Temporary files are cleaned on normal exit. Prefix sample contains legacy fields; cannot establish complete schema, timestamp units/range, newest record, count, overlap, representativeness, uniqueness, all member safety properties or actual hardware coverage. Do not infer the dataset is monthly incremental or fully current.

Design implication: roughly 512 MiB expanded JSON warrants bounded streaming parsing (evaluate maintained streaming parser dependency), schema-aware normalization, staging/atomic replacement and separate licensed-data cache. Do not json.load the full dataset. Full bounded scan of pinned and predecessor export is still necessary before final importer qualification; inspect counts/date ranges/overlap and app ID structure without publishing personal values. No data redistribution in source or image; comply with ODbL/DbCL obligations.

## Gate disposition

Residual public endpoint checks and archive-prefix inspection passed their limited scope. Phase 0B authenticated Steam and ITAD checks remain pending. No credentials in chat, prompts, arguments, logs, GitHub or test fixtures; use protected local inputs. Optional providers and conditional Steam endpoints remain independently gated. No implementation/deployment authorized by this report. Evidence does not establish provider consent, long-term availability or production performance.
