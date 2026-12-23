# Developer workflow — Phase 1C

Current bounded Phase 2B completion: [scope and final evidence](PHASE-2B-FINAL.md), [outstanding mandatory/conditional v1 requirements](OUTSTANDING-REQUIREMENTS.md). Context-only engineering acceptance is distinct from interpreted outcomes, operational activation, public-use licensing and production acceptance. Historical dispositions below remain evidence of their original checkpoints.

Use the existing local project folder for every phase. Switch focused branches in that checkout; do not create another worktree or relocate it. Linux CPython 3.12–3.14 is supported; 3.15 is intentionally excluded until verified. This is a development foundation, not a deployable personal-library service.

Install Python and uv 0.13.10 using the [official uv installation instructions](https://docs.astral.sh/uv/getting-started/installation/). From a clean checkout, no pre-existing virtual environment is needed:

```sh
uv sync --locked
uv run --no-sync steamcompass --help
uv run --no-sync steamcompass --version
uv run --no-sync steamcompass --config examples/config.toml config-check
uv run --no-sync steamcompass status
```

`uv.lock` pins runtime/development transitive dependencies and artifact hashes; `--locked` rejects stale resolution rather than updating it. Runtime-only install: `uv sync --locked --no-dev --no-editable`. Recreate `.venv` through sync to recover an environment; preserve any explicitly initialized database separately; recreating .venv does not migrate or remove it. Package build: `uv build`; generated `dist/` artifacts are ignored. Do not publish artifacts in this phase. Dependency changes require review: edit pyproject, resolve with `uv lock`, inspect changes, audit and run checks. No automatic upgrades. The Hatchling backend version is explicitly pinned in pyproject.

The `steamcompass` executable and `python -m steamcompass` share an entry point. Global `--config FILE` precedes the subcommand. Exit statuses: 0 success, 2 configuration/usage error; unexpected runtime failures remain nonzero. Help/version do not read configuration. `status` validates local config and reports foundation capability only, never a running-server assertion. Run as the local trusted operator; no elevated privileges needed. No provider API key arguments or credential handling exist.

## Configuration

`[server] port` is supported (integer 1024–65535, default 8000). The development host is fixed to `127.0.0.1`; changing host is unsupported. Files are at most 64 KiB, UTF-8 TOML; unknown fields, wrong types and malformed documents fail. Do not put provider secrets in TOML. Phase 1B also accepts optional `[database] path` as an absolute local file path; see [database design](DATABASE.md). Live provider contact remains disabled; non-secret synthetic cadence configuration is documented below.

Select the first source below, without merging:

1. Global CLI `--config FILE` (missing/unreadable is an error).
2. `STEAMCOMPASS_CONFIG` file path (empty/missing/unreadable is an error).
3. `$XDG_CONFIG_HOME/steamcompass/config.toml`, or `~/.config/steamcompass/config.toml` when XDG_CONFIG_HOME is unset. XDG_CONFIG_HOME must be absolute. A missing implicit file uses defaults; unreadable/invalid files fail.
4. Built-in defaults.

Relative explicitly selected paths are relative to the caller's current directory; use absolute paths when invoking outside that directory. No current-working-directory config auto-discovery, no hardcoded installation paths, no file writes or directory creation. Diagnostic output includes only source category, capability and version, never paths/settings/input values. TOML error details are deliberately replaced by safe messages. Provider credential files/encryption belong to a later work package.

## Local development health endpoint

```sh
uv run --no-sync steamcompass serve
```

This explicitly starts a foreground development process on IPv4 loopback only; stop with Ctrl-C. `GET /health` returns only `{"status":"ok"}`. It indicates process health, not provider/database readiness. No dashboard, auth, API schema/docs, database access or background tasks in the web process. Proxy headers are untrusted/disabled, access logging disabled, allowed Hosts limited to 127.0.0.1 and localhost. Do not expose it through a proxy, container, LAN or public listener. Authentication, full browser security and deployment acceptance remain future gates.

## Quality checks

```sh
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync pytest
uv run --no-sync python tools/check_secrets.py
uv export --locked --no-emit-project --format requirements-txt > /tmp/steamcompass-audit.txt
uv run --no-sync pip-audit --disable-pip --no-deps -r /tmp/steamcompass-audit.txt
```

Tests use synthetic TOML and in-process ASGI requests. An autouse guard blocks socket connections and DNS in every test, including startup. No live provider requests, credentials, personal records or external service writes. pip-audit accesses the vulnerability database; installation accesses package indexes. The secret scan disables online verification, reports filenames only, and scans tracked/unignored source files; it excludes public lockfile hashes. Neither scan proves absence of all vulnerabilities or sensitive information; manually review the diff too. Mypy strict checks application source; test code is linted and executed.

Hosted CI uses clean, noneditable installs on ubuntu-24.04 and all three Python versions, runs quality checks and offline secret scan, and audits the full locked runtime/dev dependency set on 3.14. Immutable official action pins were verified against release refs; see D-013. No secrets, personal runners, elevated PR events or deployment. CI results and local measurements are recorded separately in [Phase 1B evidence](PHASE-1B-IMPLEMENTATION.md), with historical [Phase 1A evidence](PHASE-1A-IMPLEMENTATION.md) retained.

Dependency behavior references: [uv locked syncing](https://docs.astral.sh/uv/concepts/projects/sync/) and [FastAPI manual server startup](https://fastapi.tiangolo.com/deployment/manually/). No external application implementation used.

## Database development

Read [database design](DATABASE.md) before creating persistent state. Database paths are never printed. Global --config precedes db; optional --path precedes its operation:

```sh
uv run --no-sync steamcompass db status
uv run --no-sync steamcompass db init
uv run --no-sync steamcompass db migrate
uv run --no-sync python -m tests.measure_database
```

Only init creates a file. Use --config with a protected non-secret TOML selecting a disposable local database during development; no credentials or real account data. Default data location uses XDG_DATA_HOME, independently of config location. CLI --path overrides TOML and must be absolute. Database status is read-only and prints the state with redacted next steps for failures. Exit 0: initialized/success; 2: configuration/usage failure; 3: absent/outdated/newer/invalid/constraint or any noninitialized status; 4: unavailable/busy mutation. Argument-parser errors deliberately omit unrecognized values, including credential-like input. No user/profile provisioning CLI or authentication bypass endpoint.

All original Phase 1A tests remain. New tests use real temporary SQLite files for locks/transactions and independently authored generated data for two users, overlapping profiles, independent metrics and annotations. Exception rollback and killed-process ordinary-write rollback are separate tests; no power-loss/disk-full/production-backup claim. The measurement command prints only synthetic sizes/timings/runtime versions, never a database path or record. No timing thresholds in CI. See [Phase 1B evidence](PHASE-1B-IMPLEMENTATION.md) for results and remaining acceptance gates. No dependency upgrades; uv.lock and the hosted Python matrix are preserved.

## Phase 1C synthetic engine

Phase 1B is accepted and Phase 1C synthetic implementation is authorized; live credentials/account imports/provider requests, deployment and Phase 2A remain gated. See [engine](STEAM-ENGINE.md) and [manual import v1](MANUAL-IMPORT.md). Run `steamcompass db migrate` explicitly on a disposable synthetic database before using new commands. Config/import/status/health never initialize or migrate automatically.

```sh
uv run --no-sync steamcompass sync exercise
uv run --no-sync python -m tests.measure_engine
```

Exercise creates and removes an isolated synthetic database and fake credential/transport, without reading a provider key or selecting the operator's database. Measurement covers fake transport, parsing/normalization, atomic snapshot/job commits, repeat sync, overlapping profiles, manual import, concurrent reads and memory. No fragile timing thresholds in CI. Subprocess tests inherit a sitecustomize socket/DNS guard before application imports; this guard is test infrastructure, not shipped in the application.

`sync status` and `sync inspect` require explicit --operator-user and --profile and print only safe health/job metadata after persisted access checks. `sync recover` is a trusted host maintenance command marking expired claims only; `sync tick` is a controlled scheduling tick with the default closed execution gate. Neither runs a provider request. Interrupted work requires deliberate resubmission after recovery/consent review. No service is installed or started. No key arguments/discovery or private routes.

Optional `[steam]` settings: enabled=false, owned_hours=12, recent_hours=12; hours must be integers 1–168. Changing enabled cannot satisfy live authorization. Synthetic callers explicitly inject their own configured gate/transport/credential source and pass Settings to Jobs for cadence selection. Normal startup never schedules work. HTTPX2's already locked version is now a direct runtime dependency; other versions/artifacts remain unchanged. CI additionally builds the package and runs the explicit isolated exercise under the subprocess network guard.

## Phase 2A intermediate authentication and isolated design review

Phase 1C is accepted / PR #14 merged. Only 2A.1 and limited 2A.2 are authorized until explicit visual approval. See [implementation record](PHASE-2A-IMPLEMENTATION.md). Normal instances show a minimal protected landing page pending approval. All providers remain disabled; do not use personal data or provider credentials.

Safely inspect the concept from the existing checkout:

```sh
./.venv/bin/steamcompass design-demo --port 8765
```

In a trusted interactive terminal, choose a synthetic passphrase of at least 15 characters; it is hidden, never a command argument or saved demo credential. Visit `http://127.0.0.1:8765/login`, username `explorer`, using the chosen passphrase. Profile `Explorer` has 12 invented local records; `Co-pilot` is empty. Use the profile selector, account controls and desktop collapse/mobile account menu. Future navigation labels are unavailable, not links. Ctrl-C stops the foreground process and removes the temporary database. No installed service, existing database or provider key is used. The demo defaults to port 8765 independently of ordinary server configuration; use --port to select another unprivileged port. It reserves the IPv4 loopback socket before prompting, reports conflicts without fallback, and prints the actual login URL. Do not proxy or expose this process.

For an ordinary **synthetic** installation, explicitly select a protected database through non-secret TOML, then:

```sh
uv run --no-sync steamcompass --config SETTINGS db init
uv run --no-sync steamcompass --config SETTINGS auth bootstrap
uv run --no-sync steamcompass --config SETTINGS serve
```

Use `db migrate` instead of init for an existing supported file; review backup/rollback requirements first. Bootstrap requires a TTY and intentional `DISPLAY` response; it displays a digest-only persisted token once for protected `/setup` submission (15-minute expiry). Never paste it into a URL or shell command. Recovery: `steamcompass --config SETTINGS auth recover`, with prompted username and hidden password confirmation; this explicitly activates the selected enabled legacy identity and revokes sessions. There is no network reset endpoint. Existing users without credentials cannot sign in automatically. Recovery of an enabled administrator also deliberately completes bootstrap. Do not run recovery or initialization against personal/production data during this phase.

Local JavaScript is required for unsafe form submission in this checkpoint: self-hosted HTMX uses same-origin XHR, avoiding Chromium's null Origin on native navigation under no-referrer. Canonical Origin and CSRF remain mandatory; scripting-disabled pages disclose the requirement. HTMX eval/script execution, inline indicator/settling styles and history cache are disabled under the strict CSP. Profile selection remains an ordinary GET form fallback. This is verified loopback HTTP development only; HTTPS Secure/__Host cookies, reverse proxy, HSTS and LAN operation remain unsupported/unqualified.

Actual browser evidence reproduction (development-only download; no host package installation needed on a compatible Linux host):

```sh
uv run --no-sync playwright install chromium
uv run --no-sync python tools/check_browser.py
```

The script binds a short-lived test process exclusively to `127.0.0.1:18181`, uses disposable synthetic databases, retains the server's socket/DNS provider guard and blocks nonlocal browser requests. It shuts the process down on success/failure. It saves only screenshots and aggregate verification JSON, never traces, tokens, cookies, databases or storage-state files. The explicit browser check is separate from pytest; its global no-network fixture is never disabled. Browser dependency installation may need platform-specific system libraries on supported environments; no host infrastructure changes are authorized here. Hosted browser check runs once on GitHub's Python 3.14 job; ordinary tests/quality checks retain all three versions.

To return to the Phase 1C application, use its matching v3 backup/application pair. Never downgrade a migrated v4 file in place. Production backup/restore service remains deferred; SQLite backups containing authentication state are sensitive and restoration/session sanitization is not qualified for release.


### Fish and toolchain discovery

`uv` must resolve (or be invoked by absolute path) for dependency-management commands; direct installed demo launch does not require it. Check `type -a uv`, then verify `uv --version` reports the pinned **0.13.10**. An existing executable outside PATH can be invoked by its absolute path; no shell activation, duplicate installation or system-wide change is needed. For this development session the existing pinned executable was verified from both Bash and fish, and the installed `.venv/bin/steamcompass design-demo --help` entry point was verified. Host-specific tool locations belong in the private handoff, not public project documentation. Temporary tool locations may disappear after cleanup/reboot; recheck them before reuse. If no existing executable survives, use the official pinned uv installer linked above and verify its version before syncing.

Commands are fish-compatible as individual complete lines, without trailing backslashes. When the environment needs synchronization, run `uv sync --locked` using the verified absolute uv path if PATH lookup fails. To launch, run either `uv run --no-sync steamcompass design-demo --port 8765` or the already-installed `.venv/bin/steamcompass design-demo --port 8765`. Do not replace the existing port 8000 listener or guess that it is this demo. A conflict returns exit 4 before a password prompt; choose another explicit --port and use the printed URL. Port validation rejects values outside 1024–65535. Invalid passwords/initialization return failure and close the reserved listener; normal Ctrl-C removes the isolated temporary database.

Explicit installed-entry-point smoke: `uv run --no-sync python tools/check_demo_cli.py`. It checks port 8765, launches the installed CLI in an isolated PTY with a synthetic hidden password and retained provider guard, verifies `/login` and `/health` over actual loopback HTTP, sends the foreground interrupt, and checks listener/database cleanup. It saves no password, terminal transcript, cookie or database. This separate smoke permits only its intended loopback test communication; pytest's global provider-network guard remains unchanged.


### Direct launch and intentional shutdown

With the existing project virtual environment, uv is **not required to launch** the installed CLI. From the checkout run this single complete fish-compatible line:

```fish
./.venv/bin/steamcompass design-demo --port 8765
```

Enter the hidden synthetic password at the prompt, then open the printed `http://127.0.0.1:8765/login` URL and sign in as `explorer`. Do not add a trailing backslash. Keep that terminal open during review. If the selected port is occupied, the command exits clearly before prompting; choose another explicit port. No listener is stopped or changed.

The existing pinned uv **0.13.10** used in this development session is `/tmp/steamcompass-tools/bin/uv`. It is executable from fish by absolute path but is not installed on the interactive PATH. No additional uv installation or PATH modification was performed. For future dependency management while that temporary tool environment exists:

```fish
/tmp/steamcompass-tools/bin/uv --version
/tmp/steamcompass-tools/bin/uv sync --locked
```

This path is temporary, not a portable installation guarantee; verify it exists after cleanup/reboot. The project `.venv/bin/steamcompass` entry point remains independently executable as long as its environment and Python interpreter remain intact. Use the pinned uv tool to recreate/synchronize that environment when dependencies change, not for every demo launch.

A single intentional Ctrl+C stops Uvicorn and returns success (exit 0) with `Demo stopped; reserved socket closed and temporary data removed.` Python 3.14 may otherwise re-raise KeyboardInterrupt after its asyncio shutdown; only that intentional interrupt is handled at the demo-command boundary, after reserved-socket and temporary-directory contexts unwind. No blanket cancellation/error suppression is used. Unexpected exceptions, including standalone asyncio.CancelledError, still propagate after cleanup. Interruption at the hidden prompt, during synthetic initialization and while serving is covered; shutdown removes the entire temporary directory, including SQLite/sidecar artifacts. Forced process killing, host crashes and repeated interrupts during cleanup cannot guarantee orderly removal and are not represented as graceful shutdown.


## Phase 2A completion

Visual direction approved and Phase 2A.3 authorized; older intermediate HOLD text above is historical. Ordinary `serve` now exposes the authenticated local Overview, Profiles, Settings / health and Account/Admin foundation after explicit database initialization/bootstrap/onboarding. All providers remain disabled. All data used in verification is synthetic. Existing v4 databases require explicit `db migrate` to v5; review the corrective migration/backup limits in DATABASE.md. Pending invitations are withdrawn on upgrade/identity changes and require explicit recent-authenticated administrator reissue.

The verified direct fish demo command remains `./.venv/bin/steamcompass design-demo --port 8765`. It preserves normal authentication, temporary isolation and clean Ctrl+C. Demo cookies use a port-specific name; **all cookies remain hostname scoped across ports**. Do not use real data on shared loopback HTTP origins; dedicated trusted hostname/origin and qualified HTTPS/ingress isolation remain future real-data prerequisites. No host services or network settings are changed.

Final browser screenshots/aggregate checks: docs/phase-2a-evidence. `uv run --no-sync python tools/check_browser.py` checks normal and demo flows under the provider guard, retaining earlier screenshot artifacts separately. Installed CLI smoke: `uv run --no-sync python tools/check_demo_cli.py`. Optional full HTTP measurement: `uv run --no-sync python tools/measure_overview.py` (short-lived loopback 18182, 5k/10k synthetic libraries, 30 requests/profile/case, no provider calls). It records complete HTTP/render/auth timing and Linux server RSS/high-water memory, not just repository query time; no timing assertion is added to CI. Scripts stop their own foreground test processes on success/failure.

Reproducible tool setup when the temporary development uv path no longer exists: use the official versioned installer for uv **0.13.10** from `https://astral.sh/uv/0.13.10/install.sh`, choose a user-local install location, verify `uv --version`, then `uv sync --locked`. Existing project environments need no duplicate uv merely for runtime. Do not automatically modify system-wide PATH or recreate databases. Dependency additions for the phase remain exactly those in ASSET-PROVENANCE.md; 2A.3 changes no locked versions.

## Phase 2B synthetic Library checkpoint

Phase 2A accepted / PR #15 merged. Phase 2B implementation and synthetic verification are authorized; qualification remains HOLD. Normal synthetic instances require explicit v6 migration. Live providers, actual archives, personal data/credentials, activation, deployment and Phase 3 remain excluded. See [implementation](PHASE-2B-IMPLEMENTATION.md) and the separately scoped [qualification proposal](PHASE-2B-PROVIDER-QUALIFICATION.md).

The existing virtual environment still launches without uv on PATH:

```fish
./.venv/bin/steamcompass design-demo --port 8765
```

Choose a hidden synthetic password, sign in as `explorer` at the printed `http://127.0.0.1:8765/login`, then select Library. The isolated demo now adds invented public metadata and a tiny separately staged synthetic report cache; some fields intentionally remain unknown. No actual ProtonDB report or commercial artwork is used. Ctrl+C returns success and removes the entire directory, including cache/lock/staging and SQLite artifacts. Port conflicts fail clearly; no existing listener is changed. If dependencies need syncing, use the existing pinned uv 0.13.10 by its verified absolute path, as described above; do not install another copy or alter the system PATH just to launch.

Additional synthetic checks (individual complete fish-compatible commands):

```fish
uv run --no-sync python -m tools.check_phase2b_browser
uv run --no-sync python -m tools.measure_phase2b
uv run --no-sync python -m tests.measure_engine
```

Replace `uv` with the verified existing executable's absolute path if absent from PATH. Browser check reuses the documented Playwright installation (set its process-specific PLAYWRIGHT_BROWSERS_PATH to an existing download when needed), normal/demo server at IPv4 loopback 18181, provider socket/DNS guard retained, external browser routing blocked. HTTP measurements use loopback 18182, two users and overlapping profiles with 5k/10k varied synthetic records, 30 warm requests per case, concurrent separate-cache imports and a generated 200,000-record streaming archive. No brittle performance assertion in CI. Keep these ports free; these scripts terminate only their own processes. Evidence is screenshots and aggregate JSON, never trace/cookies/credentials/database/raw reports. Full archive resource qualification remains separate.

ijson 3.6.0 is the only new dependency; review its BSD-3-Clause AND ISC provenance and the lockfile. The parser accepts only explicitly invented generation identity today. There is no CLI accepting arbitrary real report archives and no provider-enablement browser setting. Future live qualification requires its own approved harness/permission boundaries; do not call synthetic-only code a live integration.

## 2026-12-01 bounded qualification outcome

See [qualification results](PHASE-2B-QUALIFICATION-RESULTS.md). The maintainer's A+B authorization produced eight completed anonymous review probes and one verified October export download, followed by a parse ValidationError and full private temporary cleanup. November was not acquired. **Do not rerun either qualification script or reset/delete its durable evidence ledger to evade the request budget.** Their explicit authorization argument is not future permission; the closed application transport remains unchanged. Qualification scripts are not CI steps and contain no credential discovery.

Subsequent synthetic-only regression: `uv run --no-sync python -m tools.check_qualification_browser` checks Steam-only/incompatible scope labels at the three sizes, retaining normal auth/provider guards. All original397 cases remain. Exact v1–v6 checksum fixtures prevent accidental migration edits. No additional dependency. Current scope id's purchase_type0 already identifies Steam purchases; updated human labels and exact-scope read/cache predicates require no migration or evidence relabeling. Public and partner achievement host rules were researched through documentation only.

The first B harness omitted the exact guard label/partial count/resource observations on failure. The repaired source retains these safely, returns nonzero for stop, disables core dumps, and keeps a memory rollback journal under the existing1GiB address-space/RSS cap; it has not been retried on actual data. Report both original failure and synthetic-only repair. For unavoidable kill/host-loss leftovers, verify no qualifier is running and remove only the specific protected `steamcompass-qualified-private-*` directory owned by that run; never scan/import it into application state or commit its contents. No automatic broad `/tmp` deletion.


## Normalization and licensed-cache development

See [normalization checkpoint](PHASE-2B-NORMALIZATION.md) and [licensed-cache contracts/method](PROTONDB-LICENSED-CACHE.md). Personal migrations v1–v6 are unchanged. Shared strict typed streaming validation and context-only questionnaire field evidence are implemented; ordinary real-cache reads and provider transports stay closed. All screenshots/tests use authored synthetic data. Preserve final Phase2B HOLD and require separate schema/outcome/license/activation review.

## Phase 3 synthetic continuation

Current authority is Phase3 after accepted bounded Phase2B/merged PR#16; older stage limits above are historical. Continue in the same checkout on `codex/phase-3-wishlist-pricing-alerts`; no providers, real credentials, personal imports, delivery or activation follow from this authority. See [implementation/resumption record](PHASE-3-IMPLEMENTATION.md).

TOML optionally accepts `[credentials] directory`, `steam_key_file`, `itad_key_file`, `ntfy_token_file` as absolute protected-file references only; no raw values or environment secret injection. These references do not enable a provider. Administrator status reports configuration/source/check classification and times, never values. Real entry remains closed in ordinary instances. Disposable design-demo offers invented-only initialize/replace/rotate/revoke controls, recent authentication/CSRF and protected temporary storage; Ctrl-C removes its database/keys. Lost-key/file precedence/atomic replacement/rotation protocol and limitations are in the implementation record.

Additional explicit checks (all synthetic):

```sh
uv run --no-sync python -m tools.check_phase3_browser
uv run --no-sync python -m tools.measure_phase3
```

Browser verification uses temporary loopback18181, the existing provider socket/DNS guard, authored data, normal/demo instances and all three viewport sizes. Evidence is PNG/aggregate JSON only, no trace/storage state/credentials/database. Measurement uses loopback18182,100/1,000 Wishlist entries,5k/10k libraries,two users/overlapping profiles,30 warm samples per case and concurrent synthetic health writes; full batch-sync timing is separate. Respect occupied ports and stop only processes started by the checker. Existing temporary tool/browser paths may disappear; rediscover the pinned executables or restore only the approved pinned tool into temporary storage, without changing shell configuration or installing system packages.

Phase3 post-qualification source changes require explicitly rebuilding the local project in noneditable matrix environments: a plain locked sync may retain an earlier same-version wheel. Run locked `uv sync --no-editable --reinstall-package steamcompass`, then compare every installed source/asset byte before attributing tests/browser results to the current code. Do not infer freshness from an unchanged version string. Current browser/HTTP/full mocked-sync artifacts go to `docs/phase-3-completion-evidence`; preserve the earlier `docs/phase-3-evidence` checkpoint artifacts. `python -m tools.measure_price_sync` measures full protected synthetic job submission, mock dispatch, normalization, commits and evaluation with concurrent local reads; it constructs no actual transport. Neither qualification harness's actual prepare/run may be repeated: the sole approved Category A run is consumed, C deferred, D closed.

Final Phase3 SC-3-01/02 artifacts go to `docs/phase-3-final-evidence`, preserving both earlier Phase3 evidence directories. The two HTTP/full-sync benchmark drivers share fixed port18182 and must run sequentially; Chromium uses its separate guarded loopback server. Warm HTTP p95 is nearest-rank `ceil(0.95*n)`. Benchmark fixtures explicitly start tracking before their authored price observations, preserving representative persistent alerts under the corrected interval model. Current-head noneditable installs must explicitly rebuild the project and compare all70 source/assets before attributing results. Hosted final-head checks are inspected on the final PR/handoff, not inferred from local or prior-head passes.

## Phase4 synthetic continuation

Current authority is Phase4 after accepted bounded Phase3/merged PR#17. Use the same checkout and `codex/phase-4-personalized-gaming-intelligence`. [Current implementation/resumption record](PHASE-4-IMPLEMENTATION.md) and [consolidated provider HOLD](PHASE-4-PROVIDER-QUALIFICATION.md) govern. No actual provider/archive/credential/personal/contact/delivery/activation/deployment authority is implied.

The existing `./.venv/bin/steamcompass design-demo --port 8765` now includes invented devices/backlog/preferences/estimates; normal authentication and temporary cleanup remain. New checks are `python -m tools.check_phase4_browser`, `python -m tools.measure_phase4` and, from a current clean noneditable environment, `python -m tools.check_phase4_quality`. Use the approved locked uv0.13.10 and existing approved Chromium path; no system/PATH changes. Browser uses guarded loopback18181, HTTP uses18182; do not run competing drivers on a shared port. New artifacts go to `docs/phase-4-evidence`, never overwrite historical evidence directories. Rebuild the same-version local package explicitly and verify every source/asset byte before attributing results to this tree. Synthetic tests reject wrapper-remapped protected path ancestors; use normal host filesystem semantics for that suite, never weaken credential checks.

Existing installations need explicit reviewed synthetic migration to v19, never request-time migration. See DATABASE.md for rollback limitations. Full production recovery remains separately gated.
