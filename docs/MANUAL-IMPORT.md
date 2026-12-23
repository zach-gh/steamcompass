# Manual library import v1

CSV and JSON are local, non-executable inputs, never verified Steam API observations. [CSV example](../examples/library-v1.csv), [JSON example](../examples/library-v1.json) and [JSON Schema](../examples/library-v1.schema.json) contain invented data only. Do not use a private library in this work package. No archives, spreadsheets/macros, remote URLs or provider fetches are supported.

JSON root must contain exactly schema_version=1 (integer) and games (array). Each row requires appid and allows only name, icon_reference and the numeric fields below. No identity/profile/user/source/scope in the file is trusted or accepted. Duplicate AppIDs, even identical duplicates, reject the entire import. Unknown fields or schema versions reject the import.

CSV requires unique header columns schema_version and appid, optional supported fields in any order, and schema_version=1 on every record. A header-only file represents an empty local import. All rows must match the header width. Numeric cells are ASCII decimal digits only, no signs/floats/booleans; blank optional cells mean omitted. JSON absent/null optional fields mean unknown/no new evidence. Known zero remains zero; neither format deletes prior known values through omission.

| Field | Validation |
|---|---|
| appid | integer 1–4294967295, unique per import |
| name | nullable text 1–256 characters |
| icon_reference | nullable opaque text <=512 characters; never fetched |
| total_minutes, recent_minutes | nullable integer 0–2^63−1 |
| windows_minutes, linux_minutes, macos_minutes, deck_minutes | independent nullable integers 0–2^63−1 |
| disconnected_minutes, last_played_raw | nullable integer 0–2^63−1; raw last-played has no date inference |

Implementation additionally rejects NUL text, limits encoded files to 16 MiB and rows to 20,000, JSON nesting to 8 and structural token count to 500,000. File review identifies problems by record number and duplicate AppID. The browser displays data as text. Local CLI diagnostics omit imported values and paths. The JSON Schema describes record shape; encoded size, duplicate identity, parser complexity and NUL rules are enforced by code.

### Browser preview

In Library, select the consenting profile and choose **Import library**. Browser import requires a recently authenticated administrator and is unavailable in the design demo. Nothing is sent to Steam.

**For collections**, choose a version 1 CSV or JSON file and select **Preview file**. Each file can contain up to 20,000 games and 4 MiB. Larger collections need separate files with their own headers or JSON wrappers. Each file commits independently. Files are read in the browser and sent only to this installation in authenticated chunks within the existing 16 KiB form limit. The app accepts no remote file URL or filesystem path.

1. Check the profile and the counts. Select a count or search to review names, AppIDs and changes. Correct rejected records and duplicate AppIDs in the source file. The entire batch stays unapplied until it validates.
2. A missing local membership counts as an update. Omitted values, games and personal organization stay in place. Identical rows are skipped. A lower cumulative counter or earlier last-played observation skips the whole game by default. Choose to replace those games only after checking all flagged values. Recent minutes describe a rolling window and can decrease normally. Games protected by same-time or newer evidence are always skipped.
3. Confirm the changes or cancel. File drafts live only in the app process, with a maximum of four drafts and one per session and profile binding. A fresh preview for the same binding supersedes the old one. Review expires ten minutes from starting or on restart. A password check may be due sooner. The server rechecks access, consent and affected records inside the transaction.
4. If interrupted, sign in again if needed and preview the same file. A lost response can follow a successful write. Check the updated counts before confirming any remaining changes. A change to affected library records after preview stops the import. Edits to personal organization are preserved.

**For small batches**, the original paste form works without JavaScript. It accepts up to 100 games and 15,000 form-encoded bytes. Check the validated rows and raw input before confirming. The existing snapshot conflict rules apply to that path, including partial results for equal-time conflicts. The CLI also remains available for files within its size limit.

### Operator CLI

Use a previously provisioned synthetic local application user and profile with explicit assignment. The trusted host operator selects the execution identity with `--operator-user`. Browser imports always use the authenticated session. Choose the database with the global `--config` option before the command.

```sh
steamcompass --config SETTINGS import --operator-user USER_ID --profile PROFILE_ID --file INPUT.json
steamcompass --config SETTINGS import --operator-user USER_ID --profile PROFILE_ID --file INPUT.json --commit
```

The first command previews only, printing the number of validated records after access checks. Only --commit writes, rechecking persisted profile permission transactionally. The target profile always comes from the trusted invocation. A preview result is not a reusable authorization grant. Parse fully before acquiring the write lock; malformed/oversized files cannot partially update metadata or ownership. Commit uses the same atomic field-aware snapshot engine, preserving annotations and other profiles. Repeated equivalent observations have no duplicate data effects; repeating a later local observation may legitimately record a new observation time.

Snapshots label source=manual and local membership, never provider-confirmed ownership. They do not require Steam credentials or trigger synchronization, and do not reconcile absence or delete any ownership. Unknown/retained values keep their original provenance. Review source and uncertainty before interpreting data.

Names/icons and their provenance are profile-local overrides; only independently established public facts are shared. Authorized metadata reads retain useful imported names for later UI work. Imports cannot alter another profile's display metadata or evidence. Equal-time incompatible observations retain the first field value, mark conflict, and commit a partial snapshot; CLI explicitly prints committed with conflicts (partial), asks for evidence review, and returns 5. This means some observations were retained with uncertainty, not a rollback.

Exit codes: 0 validated/committed without conflicts, 5 committed partial/conflicted observations, 2 rejected input/identity/access or usage/config failure, 3 database absent/outdated/newer/invalid/constraint, 4 unavailable/busy database mutation. General diagnostics contain no imported record contents. Safe CLI parser errors also omit unrecognized argument values.

## Phase 3 Wishlist import v1

Wishlist input is independent of ownership. JSON requires exactly integer `schema_version:1` and `wishlist` array. Rows require strict uint32 AppID; optional `name`, `note`, integer `target_minor` (USD cents), `currency` (`USD` only), and boolean `tracking`/`alerts`. JSON omission preserves existing values; explicit empty note/null target can clear those fields. CSV requires schema_version/appid columns, optional same fields; blank optional cells are omitted, booleans are literal true/false. Duplicate identities (including identical rows), conflicts, unknown fields/types and malformed files reject the entire input before writes. Limits:1MiB/10,000 rows and existing bounded JSON complexity limits. No remote URL fetch, ownership dependency, replacement/delete intent or partial destructive import.

Trusted **synthetic** operator workflow, same non-secret configuration/identity conventions as library import:

```sh
steamcompass --config SETTINGS wishlist import --operator-user USER_ID --profile PROFILE_ID --file INPUT.json
steamcompass --config SETTINGS wishlist import --operator-user USER_ID --profile PROFILE_ID --file INPUT.json --commit
```

Preview is read-only and prints validated row count only. Explicit commit rechecks persisted profile authority in the write transaction, preserves omitted notes/targets and unrelated rows, and is idempotent. Source must be a bounded regular nonsymlink local CSV/JSON file; no secret arguments, path/value diagnostics or provider operation. CLI identity selection is trusted host authority, never a network login bypass. Browser preview/commit supports smaller pasted input under the unchanged16KiB protected form perimeter. Actual personal-data import remains separately authorized. Exit0 validated/committed;2 input/access rejection;3 database state failure;4 unavailable/busy database mutation.
