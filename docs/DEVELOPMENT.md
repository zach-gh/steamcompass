# Phase 1A developer workflow

Use the existing local project folder for every phase. Switch focused branches in that checkout; do not create another worktree or relocate it. Linux CPython 3.12–3.14 is supported; 3.15 is intentionally excluded until verified. This is a development foundation, not a deployable personal-library service.

Install Python and uv 0.13.10 using the [official uv installation instructions](https://docs.astral.sh/uv/getting-started/installation/). From a clean checkout, no pre-existing virtual environment is needed:

```sh
uv sync --locked
uv run --no-sync steamcompass --help
uv run --no-sync steamcompass --version
uv run --no-sync steamcompass --config examples/config.toml config-check
uv run --no-sync steamcompass status
```

`uv.lock` pins runtime/development transitive dependencies and artifact hashes; `--locked` rejects stale resolution rather than updating it. Runtime-only install: `uv sync --locked --no-dev --no-editable`. Recreate `.venv` through sync to recover an environment; no database or persisted application state exists yet. Package build: `uv build`; generated `dist/` artifacts are ignored. Do not publish artifacts in this phase. Dependency changes require review: edit pyproject, resolve with `uv lock`, inspect changes, audit and run checks. No automatic upgrades. The Hatchling backend version is explicitly pinned in pyproject.

The `steamcompass` executable and `python -m steamcompass` share an entry point. Global `--config FILE` precedes the subcommand. Exit statuses: 0 success, 2 configuration/usage error; unexpected runtime failures remain nonzero. Help/version do not read configuration. `status` validates local config and reports foundation capability only, never a running-server assertion. Run as the local trusted operator; no elevated privileges needed. No provider API key arguments or credential handling exist.

## Configuration

Only `[server] port` is supported (integer 1024–65535, default 8000). The development host is fixed to `127.0.0.1`; changing host is unsupported. Files are at most 64 KiB, UTF-8 TOML; unknown fields, wrong types and malformed documents fail. Do not put provider secrets in TOML. This phase cannot configure or contact providers.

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

This explicitly starts a foreground development process on IPv4 loopback only; stop with Ctrl-C. `GET /health` returns only `{"status":"ok"}`. It indicates process health, not provider/database readiness. No dashboard, auth, API schema/docs, persistence or background tasks. Proxy headers are untrusted/disabled, access logging disabled, allowed Hosts limited to 127.0.0.1 and localhost. Do not expose it through a proxy, container, LAN or public listener. Authentication, full browser security and deployment acceptance remain future gates.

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

Hosted CI uses clean, noneditable installs on ubuntu-24.04 and all three Python versions, runs quality checks and offline secret scan, and audits the full locked runtime/dev dependency set on 3.14. Immutable official action pins were verified against release refs; see D-013. No secrets, personal runners, elevated PR events or deployment. CI results and local measurements are recorded separately in [Phase 1A evidence](PHASE-1A-IMPLEMENTATION.md).

Dependency behavior references: [uv locked syncing](https://docs.astral.sh/uv/concepts/projects/sync/) and [FastAPI manual server startup](https://fastapi.tiangolo.com/deployment/manually/). No external application implementation used.
