# Checkpoint 1 evidence index

All fixtures, accounts, credentials and libraries in these reports/screenshots are authored synthetic data. No actual application-provider requests or host deployment. Measurements describe this local environment only. See [implementation](../PHASE-5-IMPLEMENTATION.md) for results, failures, limits and release HOLD.

| Files | Purpose |
|---|---|
|`quality-3.12.json`, `quality-3.13.json`, `quality-3.14.json`|Fresh locked noneditable equality, quality and 1,094-case installed suites per runtime|
|`preservation.json`|Exact merged-baseline preservation of tests, evidence, qualification harnesses, dependencies, migrations and accepted tables|
|`https-browser.json`, `https-*.png`|Disposable TLS/proxy and current protected Chromium JS/no-JS flows at three viewport sizes; 36 screenshots|
|`phase4-browser/`|Current normal/demo browser JSON and 54 screenshots, separate from immutable historical evidence|
|`phase3-browser/`|Retained prior feature flow verification|
|`semantic-browser/`|Current JS/no-JS semantic views and sandbox refusals|
|`demo-cli.json`|Installed hidden-input demo process lifecycle on all three runtimes|
|`performance.json`|68 prior HTTP/ranking/picker cases, 30 warm samples each; separate cold/concurrent/evaluation measurements|
|`resources-phase5.json`|20 affected HTTP cases, 30 warm samples each, concurrent backup browse, isolated restore time/storage and memory|
|`core-engine.json`, `v3-performance.json`|5k/10k import and full-population semantic ranking measurements|
|`container.json`|Exact local image, effective isolation, upgrade, restart, recovery/fault/rollback and process measurements|
|`image-audit.json`|Redacted aggregate image findings and package/CVE inventory; no secrets or actual provider data|

Application source tested is logical commit `7f5eb8c`. Final checkpoint additions contain documentation, preparation templates, evidence and narrow public-hash scanner handling. Hosted CI verifies the published final head separately. Screenshots are reviewed artifacts, not proof of physical-device, cross-engine or complete accessibility certification. Audit results are time-bound; 47 high OS findings remain a security release HOLD.
