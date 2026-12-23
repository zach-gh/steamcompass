# Phase 5 · Offline daily use and recovery

This checkpoint extends `a804936` on the development branch. All libraries, credentials, devices and backup exercises were synthetic. No migration, application dependency, provider budget, release decision or retained deployment artifact changed.

- [Release-readiness matrix](readiness.md) covers remaining work, dependencies, completion criteria and decisions.
- [Journey comparisons](journeys.md) cover first use, profile creation, backlog, Discover, wishlist rules and return after absence.
- [Backup and restore exercises](recovery.md) describe storage failures, interruption, reconciliation and recovered UI behavior.
- [Future container builds](container.md) records the Debian dependency review and rotation tradeoffs.

## Import and reimport

[File import instructions](../MANUAL-IMPORT.md) cover the limits, comparison rules and retry procedure. Review the same 1,001-record change on [desktop](journeys/reimport-desktop.png), [handheld](journeys/reimport-handheld.png) and [mobile](journeys/reimport-mobile.png). One record is new, one changes normally, one has reduced cumulative playtime and 998 are unchanged. The default action imports two games.

The [browser regression](../../tools/check_browser.py) cancels a preview, commits a multi-request file, reviews the conflict, checks the selected counts, commits the update and verifies duplicate rejection. [Transaction regressions](../../tests/test_file_import.py) interrupt metadata, membership, finalization and bulk editing. Independent review identified two cases now covered by tests. Matching values can still need a local membership, and timestamps separated by less than one microsecond can collide in the writer. The preview now accounts for both. Unexpected partial file writes roll back.

### Synthetic scale results

Each [in-process exercise](../../tools/measure_offline.py) uses a fresh database with two users, two profiles and the same AppIDs with distinct names. The second profile starts empty. The first also retains its 12 initial demo titles. One user imports through the authenticated file protocol. An assigned user edits the backlog and exports the profile. An identical repeat makes no changes. A subsequent import updates every tenth game. The checks compare names, counts, scoped edits, SQLite integrity and foreign keys.

| Games in file set | Initial seconds | Repeat seconds | Changed seconds | Library / search / filter / detail warm p95 in ms | Core peak MiB |
| --- | ---: | ---: | ---: | --- | ---: |
| [1,000](scale-1000.json) | 0.100 | 0.039 | 0.046 | 7.12 / 6.11 / 5.37 / 5.36 | 99.56 |
| [5,000](scale-5000.json) | 0.353 | 0.126 | 0.178 | 8.78 / 7.38 / 6.94 / 5.85 | 111.56 |
| [10,000](scale-10000.json) | 0.668 | 0.248 | 0.305 | 10.61 / 10.27 / 9.93 / 5.93 | 125.19 |
| [50,000](scale-50000.json) | 3.399 | 1.343 | 1.675 | 24.30 / 28.63 / 26.87 / 5.76 | 129.20 |

Python 3.14.10, installed wheel, one initial request then 30 warm requests per route. The timing run preceded a final Library consent-link check and presentation refinements. The in-process client and server share the memory measurement. Run each size in a separate process with the installed package and `PYTHONPATH=tests/network_guard:. python -m tools.measure_offline 10000`, substituting the desired size. These runs cover core user interactions without network providers. Earlier [concurrent backup measurements](../phase-5-local-workflows/resources.json) remain historical evidence.

A separate [guarded Chromium exercise](browser-scale.json) loaded five batches of 10,000 through the file chooser on a populated synthetic profile. Each took 1.81–1.84 seconds from requesting preview to the confirmed result with automated review. Reimporting the first batch with 1,000 changed games took 1.06 seconds. The final count was 50,000 and the second profile remained empty. The comparison verified unchanged backlog, tags, saved searches, devices, device assessments, wishlist and alert rules. Notes were exercised in the two-user measurements and regression suite.

### Personal downloads and limits

The ordinary JSON download hit its existing budget at 50,000 games. Privacy now offers compressed JSON using the same authorized records and omissions. It serializes incrementally inside one read transaction and finishes the archive before sending any bytes. The download cap remains 32 MiB. The compressed option also stops at 500,000 records or 128 MiB expanded. [Regression checks](../../tests/test_compressed_export.py) compare formats, cross-profile isolation, reauthentication, revocation and exact limits. The stress run decompressed the archive and counted 50,000 games and 55,000 snapshot items. Longer histories or richer data can still exceed these bounds.

The 50,000-game exercise is exploratory. Discover still requires filters reducing the eligible population to 20,000 or fewer. Physical client, supported host, independent key recovery and production use remain separate gates.

## Local verification

All 1,483 tests passed on Python 3.14.10 in 150.58 seconds. Comparison with the baseline collection found all 1,433 original identities plus 16 file and interruption cases, 17 recovery cases, 11 export cases and six journey cases. One existing hidden-terminal test emitted a forkpty deprecation warning. Shutdown now discards remaining previews and joins expiry timers. Two additional fork warnings observed before that change cleared on the final run.

Ruff lint and formatting, mypy, offline wheel and source distribution builds, noneditable comparison of 104 files, configuration, guarded sync, CLI demo and seven guarded Chromium groups passed. The authentication and file workflow was rerun after the shutdown change. The secret scan returned no findings. The existing GitHub workflow supplies the separate hosted HTTPS, container and dependency checks. No local container construction, proxy execution, provider access or host qualification was attempted in this cycle.
