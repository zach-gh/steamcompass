# C-1 operational licensed-cache preparation

No archive acquisition, actual derivative, background refresh or ordinary selection is authorized. Accepted November technical/substantive qualification and its permanently consumed ledger remain unchanged. This document supplies an operational build/retention/recipient architecture, tested with authored fixtures, for separate future approval.

## Current preferred operational source

The maintainer prefers the already-qualified immutable November archive. [Final preparation](PHASE-5-FINAL-DISPATCH-PREPARATION.md) now supplies executable standalone acquisition and separate unapproved acquisition/build objects; neither operation is authorized. A genuine future source remains a later option, not a reason to delay November operational-purpose preparation.

## Exact source decision

A bounded public metadata check still finds upstream [commit beb7660](https://github.com/bdefore/protondb-data/commit/beb766004cd58e386e59e85e86f5212728f86a63), tree d7a10de028c855550f08c6c59140b40fbd468847 and latest file reports/reports_nov1_2026.tar.gz, blob f7cc83789b70458f5bae84fbce59fa14099db918. No newer archive is available in that reviewed tree. No archive HEAD/GET/content listing occurred. The immutable November source constants remain in [the original qualifier](../tools/qualify_restricted.py), which must not be rerun or consume its old ledger again.

Choose one of two separately reviewed alternatives:

1. **Genuine future source:** once actually published, pin commit/tree/blob, immutable archive/member, byte length/digest and source/questionnaire contract. Qualify applicability, canonical accounting and reconciliation against the accepted method before using it. Future-source authority explicitly rejects relabeling November. No guessed future digest, synthetic replacement or silent interval extension.
2. **November operational new purpose:** propose exactly one immutable November acquisition, zero retries/redirects, protected staging and a fresh acquisition authorization/ledger, then a distinct C-1-build authorization. This is a new operational build purpose from already-qualified evidence, not another qualification retry. Existing exact digest, 72,586,929 archive bytes and 536,876,505 member bytes must match; the importer enforces those constants. Acquisition now has a standalone fixed-origin transport and separate C-1-acquire authority, prepared but unapproved; never run the original spent qualifier.

For either alternative the semantic interval stays **2022-03-01 <= timestamp < 2026-11-01**. A later archive does not automatically expand it. Changed source/branch/wire semantics stop applicability. Existing support thresholds, subjective interpretation, source-canonical accounting, independent reconciliation and schema5 remain exact. No invented freshness from rebuilding November.

## Executable offline build and retention

[operational_cache.py](../tools/operational_cache.py) accepts an already separately acquired protected local archive. Use the complete runtime identity procedure in [finite operations](PHASE-5-FINITE-OPERATIONS.md). The unapproved [C-1-build object](../examples/qualification/c-1-build.approval.json.template) names exact source_file/store/approval_file/ledger_root, Source manifest, archive byte length, source_choice, unchanged semantic_interval, source contract and recipient review. It binds final commit/tree/full runtime identity and finite <=24h authority with a fresh nonce. Recipient/source_cleanup booleans represent explicit reviewed facts, never substitute for establishing them. Templates are not approval.

Only after separate build authority, the invocation form is:

```sh
.venv/bin/python -I tools/qualification_entry.py cache-build --approval <private-approval> --ledger-root <same-private-parent> --source <protected-local-archive> --store <protected-local-store>
```

The operator provisions a dedicated owner-only 0700 local store, outside personal SQLite/backups and outside the checkout; source/approval files are 0600 regular single-link, no symlinks. The stable operation lock serializes writers. Existing current/rollback are validated before work. Build consumption and intent are fsynced; source digest/length, approved source contract, protected local filesystem and >=6GiB available space are required. Existing limits stay 96MiB compressed/600MiB expanded/550MiB member/128KiB row, 1GiB RSS and 256MiB derivative/ephemeral work; an absolute 1,800s outer deadline bounds offline work. There is no network operation in this importer.

Build uses the existing schema5 restricted transformation in a disposable protected area, then independently validates exact catalog, manifest/canonical/reconciliation, checksums/integrity/domain rules before publication. Verification disables extensions and trusted schema. Copy to protected .pending staging, fsync database/receipt/directory, verify again, atomically publish an immutable generation, then atomically publish state.json current/rollback with selection_enabled=false. Read back and validate; publication/readback failure restores the previous pointer. Keep current plus one prior current for rollback; prune only the superseded rollback after verified publication. An existing read-only reader remains valid while a newer generation publishes. No caller-supplied generation deletion or unbounded history.

Receipt includes exact source, schema5, licensing/recipient commitments, immutable reproduction commit and selection=false. Source archive is deleted after a consumed attempt, success or failure, only if its recorded identity remains unchanged; changed/replaced input is retained for private operator reconciliation. Disposable staging is cleaned on ordinary failure/SIGINT/TERM/HUP. SIGKILL/power loss may leave protected .pending/unreferenced generations; inspect under a separate maintenance decision, never resume a consumed build or delete arbitrary paths. Approval/source change fails closed. No ordinary application selection import or activation is added.

## Practical ODbL/DbCL recipient process

Keep the independent licensed database separate from MIT application artifacts and private backups/exports. For each actual derivative, a public-use/distribution review must publish an attribution/recipient notice alongside every displayed qualitative result and distribution, for example: “Contains information from ProtonDB community reports, source bdefore/protondb-data, database under ODbL 1.0, individual contents under DbCL 1.0; independently transformed by SteamCompass, not an official ProtonDB tier.” Link the exact source version, both full license texts and transformation method. No endorsement claim or additional contractual/technical restriction on the licensed database.

The free recipient access route is the complete method-and-source route: the immutable upstream source URL plus exact archive/member/digest in the receipt; immutable public implementing commit with all src/tools, uv.lock, project/container requirements; [accepted interpretation](PROTONDB-RESTRICTED-INTERPRETATION.md), [licensed-cache construction](PROTONDB-LICENSED-CACHE.md) and this operational procedure. Obtain the reviewed application commit, perform a locked noneditable installation and use the offline cache-build entry on the exact archive, with a fresh recipient-owned protected build record/identity. That private record contains only execution consent/paths and does not grant data rights or restrict recipients. No original maintainer approval file or private key is needed to reproduce the transformation. The public transformation/build source and dependency lock are freely available; no proprietary step, private database or licensed API key is required. Receipts bind implementation and source for independent reproduction; generation names/timestamps/runtime identity need not be byte-identical for data reconciliation.

Before public use/distribution, verify the actual free source and method URLs remain available to recipients. If upstream disappears, provide a reviewed free copy of the source or the derivative under its applicable licenses through a concrete recipient download route, with notices and no extra restrictions, before public use continues. Do not merely promise a future email response, assume retained November aggregates reconstruct removed data, bundle it with private exports, or claim the method alone suffices without source access. No source/derivative is copied or published now. Recipient URL availability, attribution placement, license notices and reproduction must be checked for the actual candidate before recipient_process_reviewed can be true. This preparation establishes the practical plan, not actual-dataset licensing acceptance.

## Future selection gate

Build publication is deliberately different from application selection. A later finite selection decision must bind immutable generation/manifest/digest, exact implementation/image, accepted technical/substantive scope, actual source provenance/licensing and recipient availability, source age/interval disclosure, protected read-only mount, no personal DB mixing, full readback and matching-current rollback. Ordinary real-cache refusal stays unchanged; no selection implementation is activated here. Background refresh additionally needs a separate acquisition/retention/quota/stale/failure plan and new purpose-specific authorities. No provider access follows from E-3/E-6 exceptions or from green synthetic builds.


## Prepared November acquisition procedure — separate future authority

Use the corrected final entry/preflight and review [C-1-acquire](../examples/qualification/c-1-acquire.approval.json.template) independently of [C-1-build](../examples/qualification/c-1-build.approval.json.template). Acquisition binds exact source constants, reviewed full runtime, new archive destination in the same protected parent, fresh nonce/<=24h expiry,600s request/900s operation and cleanup/retention obligations. It creates a separate durable C-1-acquire ledger before the single request intent. No real approval exists here. Future invocation form, only after explicit authorization:

```sh
.venv/bin/python -I tools/qualification_entry.py cache-acquire --approval <private-acquisition-approval> --ledger-root <same-private-parent> --source <new-private-archive-destination>
```

No arbitrary URL/path/pin/CA/timeout option; production origin raw.githubusercontent.com and November path are fixed. Stream under exact compressed SHA256/Git-blob limits, verify strict regular member/padding/trailer and fsync create-only publication/readback. Normal failure removes owned staging; hard kill/power loss can leave `.acquire-<authorization_id>` and/or linked output, which must be reconciled and cleaned under the original cleanup obligations. Never infer successful acquisition from an output file alone or reset a spent ledger. A subsequent independently approved offline build uses the completed verified source, original source timestamps and exact November interval/policy; current retrieval/build time creates no newer reports. Recipient license/method/source availability and ordinary selection gates remain separate.
