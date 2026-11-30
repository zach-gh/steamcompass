# Phase 1A implementation record

## Authorization and baseline

Maintainer approved/merged PR #11 and explicitly authorized Phase 1 implementation restricted to 1A via the task instructions (2026-11-29 US Eastern). Baseline: `fe3fd82a9389666e0f241874a14923742bafa432`, verified local main/origin/main and GitHub PR metadata. Repository: zach-gh/steamcompass. Initially clean working tree. Branch: `codex/phase-1a-foundation`, same existing project folder throughout all phases. No worktree/relocation. Do not merge or begin 1B/1C automatically.

## Review and plan

Read AGENTS, README, acceptance specification, requirements, architecture, roadmap, decisions, security/privacy, UI brief, provider technical validation and public/Steam/ITAD evidence, CONTRIBUTING and SECURITY in full. The old Phase 0 prohibition is superseded only for authorized 1A; historical provider evidence remains immutable and limited. No material architecture conflict. Main risks: safe configuration errors, accidental exposure/outbound traffic, reproducible Python compatibility and supply-chain verification. Full auth, credentials, database, large-library performance and provider gates remain outside this package.

Sequence: record authorization and decisions; package/lock + config/CLI + minimal ASGI; synthetic tests and hosted CI; clean install and local checks; review all changes for scope/private artifacts; logical commit, push and reviewable PR; inspect hosted checks. No deployment, provider requests or account data.

## Completed foundation and acceptance mapping

| Requirement | Phase 1A evidence / limit |
|---|---|
| CLI-01 (partial) | Real help, version, config-check, local redacted status and loopback development serve; meaningful usage/config error codes. No fake sync/bootstrap/migrate commands. |
| OPS-01 (foundation only) | Typed non-secret config, factory and minimal process health; no scheduler, jobs, provider health or readiness claim. |
| SEC-01/05 (partial) | Fixed loopback serve, no private routes, no secret settings/arguments; safe diagnostics and rejected unknown fields. Full auth and credential lifecycle deferred. |
| SEC-06 (partial) | Host allowlist, disabled proxy trust and access logs; no UI or unsafe mutation routes. Browser/network security suite deferred. |
| SEC-07 (partial) | Locked dependencies, immutable action pins, read-only hosted CI, audit and offline source secret scan. Container work deferred. |
| NFR-06 (partial) | Synthetic fixtures; socket/DNS guard during startup/tests; no provider functionality/traffic; no personal fixture/artifact use. Full SEC suite remains outstanding. |
| Phase 1A exit | Clean install, imports/version, CLI, config, ASGI, loopback defaults, quality and security checks; hosted green required before PASS. |

Implemented files: pyproject.toml/uv.lock; src/steamcompass package (version, config, CLI, ASGI factory/module entry); examples/config.toml; tests; tools/check_secrets.py; .github/workflows/ci.yml; .gitignore and development/authority docs. Branding, MIT license and historical provider reports preserved. Decisions and alternatives: D-013. Python support 3.12–3.14; 3.15 deferred until verification. Direct runtime dependencies FastAPI/Uvicorn only; argparse/tomllib/dataclasses avoid unnecessary CLI/config dependencies. Jinja2/HTMX/SQLite deferred to actual use. No deviation from approved architecture or scope.

## Verification checkpoint

Dependency resolution and initial editable installation succeeded with uv 0.13.10 on CPython 3.14.10. Initial Ruff found formatting issues; corrected. Ruff check and strict mypy passed. Initial sandboxed pytest stalled at threaded in-process TestClient; not counted as passed. The same health test outside the sandbox passed (1 test), with Starlette warning that httpx TestClient support is deprecated. Full final results and clean-install matrix are pending. Initial full-lock pip-audit: no known vulnerabilities found. Action pins verified via official git release refs and action.yml inspection (D-013).

The supported Starlette TestClient dependency is now httpx2 (development only); refreshed the lock and removed deprecated httpx. Three clean temporary virtual environments installed the package noneditably with `UV_PROJECT_ENVIRONMENT=<temporary environment> uv sync --locked --no-editable --python <version>`; all 32 tests then passed on CPython 3.12.16, 3.13.18 and 3.14.10 without warnings. CLI version, explicit example config-check and default status passed on each. `uv build` built sdist and wheel successfully. Added home-discovery and port-boundary checks afterward; final suite result recorded below. No application checkout copied or relocated.

Final local checks: **35/35 tests passed on each of CPython 3.12.16, 3.13.18 and 3.14.10**; Ruff check and format check passed on all three; strict mypy passed on all three (5 application source files). `uv lock --check` and module-entry version smoke passed. `git diff --check` passed. Initial scan flagged the deliberately synthetic rejected API-key fixture; reviewed and narrowly allowlisted that single fixture line, not a real credential. Offline scan then passed across all 34 source files. Full final lock audit passed with no known vulnerabilities (no suppressions). Lockfile hashes excluded from secret detector; lock manually reviewed for public index URLs and relative project reference.

Final diff review against baseline: changes limited to foundation, checks and authority/developer docs; MIT license, branding and historical live evidence unchanged. No private/runtime files added; ignore rules verified for virtualenv/config/secrets/database/build/export examples. Parsed all 57 lock entries: only public PyPI HTTPS artifacts and relative project source. No credentials or account data used; no provider calls or listener deployment.

Foundation committed and published as `3025411ca4e3726e1b8321298896028fe0b781c6`; [PR #12](https://github.com/zach-gh/steamcompass/pull/12) is open and unmerged. Local branch fast-forwarded to the same commit; published tree `680a32917f44e365e4ff455755af539bad4e16a2` exactly matched the reviewed local index. Working tree clean after synchronization. Installed package import, CLI help and factory initialization also passed from outside the checkout.

Publishing checkpoint: direct Git push could not authenticate. The connected GitHub app reports push permission; use its Git object/ref and pull-request APIs as the publishing fallback, then verify the remote tree matches the local index. The sandbox requires elevated local Git metadata writes. No secret was displayed or acquired.

## Hosted acceptance and handoff

[Foundation checks run 46336871728](https://github.com/zach-gh/steamcompass/actions/runs/46336871728) on foundation commit `3025411` completed **success**. Inspected all three job step summaries: Python 3.12, 3.13 and 3.14 each passed clean noneditable install, Ruff lint/format, mypy, pytest, CLI version/config-check and offline secret scan. Full-lock pip-audit passed on 3.14; audit steps intentionally skipped on 3.12/3.13 to avoid redundant database traffic. No test skips in the final local suite. Initial failed/stalled checks and their corrections are documented above; not represented as passes.

**Recommendation: PASS for Phase 1A foundation**, subject to maintainer review. No known remaining Phase 1A implementation blocker or scope deviation. Full CLI-01/OPS-01/security/NFR requirements remain partial, and all historical provider enablement gates remain unresolved to their documented extent. Database/migrations, large-library performance, auth, UI, credential lifecycle, provider tests and deployment are intentionally deferred, not failed or counted as delivered. Python 3.15 is not supported. The current commit adds this evidence only; inspect its hosted rerun before accepting the final PR head.

Exact next action: maintainer reviews PR #12 and its latest hosted checks, then decides whether to merge. Do not merge automatically. Stop after 1A; request separate explicit authorization before 1B/1C or any real account/provider/deployment work. Keep the same local project folder.
