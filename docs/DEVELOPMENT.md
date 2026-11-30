# Developer workflow — Phase 1C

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

Only init creates a file. Use --config with a protected non-secret TOML selecting a disposable local database during development; no credentials or real account data. Default data location uses XDG_DATA_HOME, independently of config location. CLI --path overrides TOML and must be absolute. Status is read-only and prints only a state. Exit 0: initialized/success; 2: configuration/usage failure; 3: absent/outdated/newer/invalid/constraint or any noninitialized status; 4: unavailable/busy mutation. Argument-parser errors deliberately omit unrecognized values, including credential-like input. No user/profile provisioning CLI or authentication bypass endpoint.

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
