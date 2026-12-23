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

Implementation additionally rejects NUL text, limits encoded files to 16 MiB and rows to 20,000, JSON nesting to 8 and structural token count to 500,000. Values/filenames/paths never appear in validation diagnostics. Hostile formula/HTML/SQL-looking text remains inert data; no evaluation or rendering. CSV export formula protection belongs to a later export implementation. The JSON Schema describes record shape; encoded size, duplicate identity, parser complexity and NUL rules are enforced by code.

### Browser preview

In Library, choose the intended consenting profile and open the import page. A recently authenticated administrator can paste version 1 CSV or JSON, review the validated rows and original input, then explicitly confirm the profile and import. The page accepts up to 100 games and 15,000 encoded bytes within the existing 16 KiB form limit. Special characters and line breaks can take several bytes. For larger batches use the CLI.

The preview expires in ten minutes or when the app restarts. Start again if the content, session, access or consent changes. The app rechecks authority inside the write transaction. The preview validates input, and the stored observations at commit time determine any conflicts. A partial result retains existing values for conflicting fields. Importing is unavailable in the design demo.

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
