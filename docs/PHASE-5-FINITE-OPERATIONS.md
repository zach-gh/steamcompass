# Finite qualification operator procedure — future execution only

**Latest checkpoint:** [actual S-1/infrastructure review](PHASE-5-S1-RESULTS.md): exact752fcd1 S-1 completed with two normalized complete responses, zero retries and protected owner comparison; authority permanently spent. Additional7+3 host reads complete, no changes. R-1 remains accepted limited/spent; recurring quota/cache/provider activation and all remaining gates persist. Earlier evidence below remains historical.

**R-1 authority status:** the maintainer separately authorized exact034e805 R-1, now [completed and permanently spent](PHASE-5-R1-RESULTS.md). Do not reuse its approval/ledger, create a replacement or infer S-1/A-1 authority. The generic future procedures below remain proposals for individually approved new purposes.

This guide prepares S-1/R-1/A-1; it does not authorize a request. [Current review checkpoint](PHASE-5-FINAL-DISPATCH-PREPARATION.md) governs. Execute only after explicit maintainer approval of the final implementation and a distinct purpose/scope/runtime-bound private record. Never copy a fixture identity or turn an example into approval without that decision.

## Prepare the exact executable identity

Use the original checkout at the reviewed commit, clean working tree, locked noneditable installation (`uv sync --locked --no-editable`) and the intended Linux execution interpreter. Do not run as root. Outside the public checkout, choose an owner-only 0700 directory; approval/output files must be owner-only 0600, regular single-link files with no symlinks. Use umask 077. The operator provisions private paths; no actual credential is needed to emit identity:

```sh
.venv/bin/python -I tools/qualification_entry.py identity
```

The actual no-network execution-machine preflight additionally validates an existing protected local approval/ledger root without creating an approval or reserving budget:

```sh
.venv/bin/python -I tools/qualification_entry.py preflight --ledger-root <existing-protected-private-parent>
```

Capture complete identity/preflight JSON privately; publish only the sanitized disposition. The final published commit must be tested again after documentation/evidence commits. No real credential or actual reservation is needed.

Capture the complete emitted JSON privately. It binds Git commit/tree, complete authored implementation/tools/wrapper and installed source equality, uv.lock/project/container lock, all locked distributions verified against RECORD, installed files, interpreter/stdlib/native modules/shared libraries, Python/OpenSSL/platform. It is intentionally machine/runtime specific. Python isolated mode and disabled bytecode persistence prevent stale source caches. Any installation/source/Git/runtime change needs new review and a new identity. Git must stay clean throughout; don't save approval or result inside the checkout. This is stronger than the historical mock subset hash.

## Separate private approval records

Copy only the appropriate unapproved [S-1](../examples/qualification/s-1.approval.json.template), [R-1](../examples/qualification/r-1.approval.json.template) or [A-1](../examples/qualification/a-1.approval.json.template) template into protected storage. Insert the complete exact emitted identity, a fresh 32-lowercase-hex authorization_id, explicit absolute approval_file and ledger_root equal to its parent. issued/expires are finite Unix UTC timestamps, issued <= now < expires <= issued+86400. Maintainer authorization sets approved=true only after exact review. Do not include the API key in JSON. S-1/A-1 private decimal Steam identity requires owner_confirmed consent; S-1 include_free is an exact approved boolean. A-1/R-1 appids must be exactly [620,440]. Templates with approved=false, placeholders and zero dates always refuse.

Private files contain identity/scope consent; never commit them. Original inode/bytes/permissions/path are checked repeatedly. Moving, replacing, editing, expiring or removing approval stops the run. Ledger is derived from purpose+authorization_id in the same bound parent; an alternate root/path does not renew it. Review and retain consumed ledgers permanently; no rerun/resume after failure, DNS failure, terminal EOF, cancellation or interruption. A copied approval with a different path is refused. The trusted operator must not delete ledgers or forge fresh authority; this is an operator-held approval protocol, not a signature service or defense against its own approving account.

Only after separate actual approval, the exact invocation form is:

```sh
.venv/bin/python -I tools/qualification_entry.py execute --approval <absolute-private-approval> --ledger-root <same-private-parent>
```

All execute cohorts, including anonymous R-1, require a TTY. For S-1/A-1 run in a trusted interactive terminal without recording/screen sharing. The key prompt is hidden; no argv/environment/key file or fallback echo is accepted. The whole budget is consumed and fsynced before the key prompt. Confirm private identity/coverage/counts only in the cleared alternate screen, with hidden CONFIRM; it is cleared/restored on exit. The requested identity is request-bound, not necessarily echoed by Valve, so the operator must verify the correct account/coverage. Missing or ambiguous responses are never proof of a private/empty library. Human input/comparison each has a separate 120-second bound outside the HTTP cohort deadline. Keep stdout only as sanitized public-result evidence; review before publication. No raw diagnostic/body/URL/key/identity hashes are emitted. Memory references are dropped/cleared best-effort; Python strings/TLS memory are not guaranteed forensic erasure.

## Exact separate cohorts

| Purpose | Requests and scope | Bounds | Result limits |
|---|---|---|---|
|S-1 / LIB-01|GetOwnedGames/v1 include_appinfo=true, exact privately approved include_played_free_games, then GetRecentlyPlayedGames/v1 count=100; one private identity/key|2 maximum, 16MiB/20,000 rows, 10s each, 30s HTTP total|Private operator comparison; public enums only, no identity/game AppIDs/names/counts/raw/response hashes. No reconciliation or retention by implication|
|R-1 / REV-01|Anonymous IUserReviewsService/GetAppReviews/v1, input_json with appid620 then440, languages=[all], review_type=0, purchase_type=0, num_per_page=1, filter_offtopic_activity=true, filter=0, display_language=english|2 maximum, 2MiB, 10s each, 30s total|Aggregate-only public allowlist; individual review records discarded, no cursor. Anonymous cache age600s/shared limits remain uncertain; 429 terminal|
|A-1 / LIB-03|GetSchemaForGame/v2 then GetPlayerAchievements/v1 for620, then440; one separately consented identity/key, English definitions|4 maximum, 2MiB, 10s each, 60s total|Public approved AppID and conservative outcome enum only; private definition/progress/coverage comparison. No fabricated pair or whole-library scan|

Every cohort uses fixed api.steampowered.com TLS origin/allowlisted paths, public DNS validation and first-address-only connection, certifi hostname/chain verification, zero proxies/redirects/retries. No fallback on another DNS peer. Five seconds minimum from completed response to next request; this spacing is included in total HTTP deadline. Independent process supervision enforces the minimum nested wall deadline through DNS/connect/TLS/headers/body/parsing even when Python cannot deliver signals. SIGALRM is only an earlier cooperative cleanup aid; it is not the native-operation guarantee. The monitor receives deadlines only and kills an expired runner; no child holds credentials or can dispatch later. Main-thread Linux execution is required. A fsynced request intent precedes DNS/TLS. Runtime/authority loss, unexpected schema/ambiguity, encoding/framing error, timeout, 429 or failure terminates the cohort; sanitized outcomes do not prove provider behavior beyond what was observed. SIGINT/TERM/HUP stop/cleanup and retain the spent ledger; A watchdog hard kill may leave only consumed/dispatch_intent without a final result, and remote receipt may be uncertain. External SIGKILL/power loss cannot run cleanup and may leave private files for controlled operator inspection, never resumption.

Review sanitized results independently and remove temporary private terminal inputs/results under approved retention. Never enable ordinary provider jobs, retain private responses, change privacy, acquire cookies, write Steam state or infer production quota from success. R-1 then S-1 then A-1 is a proposed order, with separate decisions and ledgers, not a blanket request.
