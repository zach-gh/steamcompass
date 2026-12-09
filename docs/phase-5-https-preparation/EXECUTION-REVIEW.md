# Inert connected-preview execution proposal — NOT executable authority

December9,2026 Eastern. All placeholders are deliberately unresolved. These Markdown blocks are review artifacts, not live config/unit/firewall files. [Findings and blockers](../PHASE-5-HTTPS-PREPARATION-RESULTS.md) govern. No object below was created on the host. Five decoded IPv4 views remain missing; no endpoint bypass clearance, package installation or launch approval exists.

## Proposed native proxy configuration

No includes of vendor virtual hosts, dynamic modules or unrelated configuration. Private bindings must be filled from the reviewed manifest, never inferred. Proposed single-process foreground nginx needs no root master: the transient service supplies only bind-service capability to the desktop owner UID.

```nginx
# INERT: placeholders deliberately prevent use unchanged.
pid <TASK_DIRECTORY>/proxy.pid;
error_log <TASK_DIRECTORY>/proxy-error.log crit;
worker_processes 1;
events { worker_connections 64; }
http {
    access_log off;
    server_tokens off;
    client_max_body_size 16k;
    client_body_timeout 10s;
    client_header_timeout 10s;
    keepalive_timeout 10s;
    send_timeout 10s;
    ssl_handshake_timeout 5s;
    client_body_temp_path <TASK_DIRECTORY>/client-body;
    proxy_temp_path <TASK_DIRECTORY>/proxy-tmp;
    server {
        listen <PHYSICAL_IPV4>:443 ssl;
        server_name <DEDICATED_HOSTNAME>;
        ssl_certificate <TASK_LEAF_CHAIN>;
        ssl_certificate_key <TASK_LEAF_KEY>;
        ssl_protocols TLSv1.2 TLSv1.3;
        ssl_early_data off;
        ssl_session_tickets off;
        ssl_session_cache off;
        allow <LAPTOP_IPV4>/32;
        allow <PHONE_IPV4>/32;
        deny all;
        if ($http_host != <DEDICATED_HOSTNAME>) { return 400; }
        location / {
            proxy_pass http://127.0.0.1:<BACKEND_PORT>;
            proxy_http_version 1.1;
            proxy_connect_timeout 3s;
            proxy_read_timeout 30s;
            proxy_send_timeout 10s;
            proxy_pass_request_headers off;
            proxy_set_header Cookie $http_cookie;
            proxy_set_header Content-Type $content_type;
            proxy_set_header Origin $http_origin;
            proxy_set_header Sec-Fetch-Site $http_sec_fetch_site;
            proxy_set_header Sec-Fetch-Mode $http_sec_fetch_mode;
            proxy_set_header Sec-Fetch-Dest $http_sec_fetch_dest;
            proxy_set_header HX-Request $http_hx_request;
            proxy_set_header Host <DEDICATED_HOSTNAME>;
            proxy_set_header X-Forwarded-Host <DEDICATED_HOSTNAME>;
            proxy_set_header X-Forwarded-Proto https;
            proxy_set_header X-Forwarded-For $remote_addr;
            proxy_set_header Forwarded "";
            proxy_set_header X-Real-IP "";
            proxy_set_header Remote-User "";
            proxy_set_header X-Remote-User "";
            proxy_set_header X-Forwarded-User "";
            proxy_set_header X-Auth-Request-User "";
            proxy_set_header X-Authenticated-User "";
            proxy_set_header Connection "";
        }
    }
}
```

HTTP/1.1 only: no HTTP2 enablement, HTTP3/QUIC/UDP listener, resolver, mail/stream, early data or remote upstream. Invalid/duplicate Host behavior and SNI/certificate selection must be checked against the exact package before client use. ACL denies happen after TLS; they do **not** replace pre-exposure ingress controls. Keep the application's existing HSTS header; do not quietly strip/rewrite it. Request/response bodies, passwords and tokens must not be logged. Critical logs are private0600 and bounded; temp directories are new task-owned0700, not shared system paths.

Application configuration review values: normal app f28b1f9, separate HTTPS TOML, `runtime_mode="production"`, `backend_bind="127.0.0.1"`, exact prefilled backend port, `trusted_proxy="127.0.0.1"`, `canonical_origin="https://<DEDICATED_HOSTNAME>"`; explicit existing synthetic DB/empty credentials and disabled backup destination references from retained evidence, no provider keys. Providers/workers/sync/delivery/cache remain disabled. The configuration mode does not grant production acceptance or authorization to initialize a credential keyring. Preserve original configuration/state/receipts; no database initialization/copy/reset/reimport. Do not rebuild/reinstall the application merely because the documentation HEAD differs from implementing f28b1f9. Compare the implementing source/assets and relevant input changes separately.

## Exact proposed platform argv and FD protocol

[Closed renderer and owner protocol](../../tools/native_https_lifetime.py) supplies the exact argv/property bytes, not shell templates. `Bindings` requires a unique epoch, matching nonroot UID/GID, exact implementing commit and absolute nonexpanding paths. Private executable identities/ancestors/config/TLS paths must be rechecked and bound before future creation. Current private proposal resolves the existing interpreter and retained-instance references only; clients, trust and final activation bindings remain unset. No credential/key/database contents were inspected.

Three services only, `sc-preview-<EPOCH>-{lease,app,proxy}.service`. No stock vendor service, root master, custom privileged controller, persistent unit, enablement, daemon-reload or sudoers/polkit grant. Exact plan uses:

```text
/usr/bin/sudo -n -- /usr/bin/systemd-run --quiet --expand-environment=no
  --unit=<EXACT_ROLE_UNIT> --wait [--pipe ONLY FOR LEASE]
  --property=<EACH EXACT PROPERTY FROM plan()> -- <EXACT_ROLE_COMMAND>
lease: /usr/bin/cat
app: <EXISTING_PYTHON> -I -B -m steamcompass --config <NEW_HTTPS_CONFIG> serve
proxy: /usr/bin/nginx -p <TASK_DIRECTORY>/ -c <REVIEWED_PROXY_CONFIG>
       -g 'daemon off; master_process off;'
```

The pure renderer specifies Type=exec, current owner UID/GID, no supplementary groups, explicit environment/unset loader/Python/proxy injection variables, Restart=no, finite RuntimeMaxSec floored from remaining owner budget,10s start/stop bounds, KillMode=control-group, UMask0077, NoNewPrivileges, no capabilities except proxy CAP_NET_BIND_SERVICE. App/proxy accept only AF_UNIX/AF_INET. App BindsTo+After lease; proxy BindsTo+After lease and app. App SIGINT, proxy SIGQUIT. No root-owned application state or privileged runtime script. Exact per-role resource limits are in source.

Owner alone opens pipe2(O_CLOEXEC) and keeps the sole writer. Only the read FD is stdin of lease submission; `close_fds=True`, `pass_fds=()`, `shell=False`, null/private output sinks, private bounded stderr. App/proxy get no pipe stdin. Parent closes its read end immediately after one lease submission. The owner never writes heartbeat/data. Context exit, cancellation handler/EOF/disconnect, partial submission failure and the immutable monotonic45minute deadline close the sole writer and latch STOPPING. SIGKILL/owner exit closes the writer in the kernel. No stop password/cache is needed for this authority.

Shared owner serialization covers the stop latch and every nonblocking submission; no readiness wait is held under that gate. Each submission rechecks deadline, exact live lease, and app for proxy. A separate normal-owner deadline watcher closes the channel even without another submission. Adapter failure latches stop/closes descriptors and preserves the exception. No retry/resumption. Native dispatch/status entrypoints unconditionally raise HOLD; no CLI flag enables them. Future signal/terminal integration and bounded native status proof must still be reviewed, not inferred from a context-manager test.

**Dependency restart exclusion:** every unit has `ExecStartPre=/usr/bin/mkdir --mode=0700 -- <NEW_PRIVATE_ADMISSION>/<ROLE>.once`. Admission parent is new owner-only0700 with trusted ancestors; exact once directories are retained, never removed/reused by the handoff. If a later app/proxy dependency transaction tries to reactivate an expired lease, mkdir fails before cat can run. All roles have one-use admission. Rate-limit infinity/burst1 is additional, not proof after unit GC. No installation of mkdir or host marker was done; authored tests use scratch only. Marker retention is ordinary filesystem evidence, not a power-loss-qualified ledger or G1 authority.

[Systemd documents pipe relay](https://www.freedesktop.org/software/systemd/man/latest/systemd-run.html), [BindsTo with After](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html), and [ExecStartPre/RuntimeMaxSec](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html). Authored adapters model manager-observed lease inactivity and delayed jobs; they do not prove real manager ordering or instantaneous EOF-to-no-packets. A job submitted before channel loss may race manager recognition. Durable admission prevents lease restart; actual queued-job cancellation/containment remains native qualification. RuntimeMaxSec begins at service activation: finite independent ceilings plus start/stop grace do not independently prove the owner's absolute wall deadline. The owner deadline is immutable; exact native timing and residual-exposure window must be measured/accepted before launch. No timer/fourth service or claim of completed native proof is added.

Future startup ordering: confirm all private bindings/window; ensure names/targets absent; establish the lease and verify exact effective ownership/FD/status; then app loopback readiness/auth checks; then proxy only after ingress/CA/trust/normal-hook/package guards pass. Recheck the same session at each actual submission. Readiness is not authority for a delayed submission.

On cancellation/failure/deadline: close writer; platform EOF stops lease/dependents. Save exact unit identity/properties before GC. Strictly prove required status fields, inactive units, empty exact cgroups and closed owned IPv4/IPv6 listeners. Do not infer proof from empty output or successful stop. Manager timeout escalation remains within exact unit cgroups; no broad kill, reset-failed, stock nginx stop or recovery. If shutdown/proof fails, report residuals, retain endpoint guards, preserve all state/audits/markers and stop. No cleanup authority follows.

## Exact proposed owned ingress transaction

Private manifest must bind the physical interface, host IPv4, two authorized source /32s, backend port, absent table/name and unique comment. No client/address/interface is chosen automatically. Every placeholder below must cause preparation refusal until privately reviewed. No nft check/load, iptables call, rule/counter modification or configuration file creation was performed.

```nft
# INERT. Create-only table; never replace or flush an existing table.
add table inet <OWNED_TABLE>
add chain inet <OWNED_TABLE> pre { type filter hook prerouting priority -450; policy accept; }
add chain inet <OWNED_TABLE> input { type filter hook input priority -310; policy accept; }
# Duplicate these exact four expressions in BOTH chains:
add rule inet <OWNED_TABLE> <CHAIN> ip daddr <HOST_V4> tcp dport 443 iifname != "<PHYSICAL_IFACE>" counter drop comment "<OWNED_TAG>-iface"
add rule inet <OWNED_TABLE> <CHAIN> ip daddr <HOST_V4> tcp dport 443 ip saddr != { <LAPTOP_V4>, <PHONE_V4> } counter drop comment "<OWNED_TAG>-source"
add rule inet <OWNED_TABLE> <CHAIN> iifname != "lo" tcp dport <BACKEND_PORT> ip daddr 127.0.0.0/8 counter drop comment "<OWNED_TAG>-loopback"
add rule inet <OWNED_TABLE> <CHAIN> iifname != "lo" meta nfproto ipv4 tcp dport <BACKEND_PORT> fib daddr type local counter drop comment "<OWNED_TAG>-backend"
```

The two explicit chain instances must be rendered into a single atomic create transaction, four rules each, before any listener. PREROUTING−450 precedes captured raw−300/mangle−150/NAT−100. INPUT−310 protects the final local destination after PREROUTING translation and precedes saved filter accepts. These drop rules are independent of conntrack marks/state and apply even if VPN/established paths later accept. No mark, NAT, forwarding, unrelated filtering or runner isolation is changed. This is a candidate, not accepted completeness: earlier uninspected paths or a relevant alternate route can invalidate it, and the five opaque IPv4 bases need review. Later DNAT away from the endpoint cannot be declared irrelevant without those arguments. No claim that nft ACCEPT here bypasses another base chain's DROP.

Only after the early guard and reviewed path/collision checks, propose these two later, exact, source-limited permits in the observed user-filter path (one per approved client):

```text
/usr/bin/iptables-nft -w 2 -I ufw-user-input 1 -i <PHYSICAL_IFACE> -d <HOST_V4>/32 -s <CLIENT_V4>/32 -p tcp --dport 443 -m comment --comment <OWNED_ALLOW_TAG> -j ACCEPT
```

No UFW reload/persistence; comments and full rule identities/handles must be unique and saved. Prior counter values need not be reset. Detect preexisting table/rule/name/port/listener collisions; refuse adoption or replacement. Install and launch approvals must bind the exact rendered bytes and normal ruleset generation. Prior captures are point-in-time, not a promise of unchanged future input.

IPv6: neither app nor proxy may open AF_INET6; proxy listens only the selected IPv4; no [::]/wildcard listener or AAAA. AF restrictions must be verified as effective at activation and listener inventories checked. The loopback backend is only127.0.0.1. Native/compatibility IPv6 translation and listener facts remain relevant: an IPv6-to-IPv4 translation/proxy path can defeat a mere no-AAAA claim and must be resolved/blocked before exposure. Do not globally drop IPv6 or change unrelated services. Observed decoded paths showed no owned-port translation, but this is not all-path proof or production IPv6 acceptance.

Rollback: close owner channel and prove exact units/cgroups/listeners stopped first. Retain guards while any exposure is possible. Only separately authorized removal may delete the two ownership-verified exact permits and the exact owned table after closure; never flush/restore unrelated rules or reset counters. If an operation fails, keep real state and audit; no generic retry/cleanup. Package/config/TLS/trust/DNS/markers/retained preview state remain unless exact disposal is approved. Reverting packages or shared manager effects is not an automatic rollback action.

## CA, DNS and client trust choices

Propose one task-only private CA, one SAN leaf for the dedicated hostname, no public issuer/ACME/provider contact. Proposed lifetimes: CA30days, leaf48hours, session45minutes. Client OS/browser inputs must confirm support and clock/trust behavior; owner must verify the new CA fingerprint out of band before any trust installation. No certificate is generated now. The public root certificate goes only to the two approved clients' chosen trust scope. **Trusting a CA can authorize certificates for other names on those devices**; a single-host leaf does not constrain the CA. Do not claim name constraints/browser-only trust without testing the selected platforms. Owner must explicitly accept that trust scope.

Signing key: encrypted, owner-only0600 in0700 custody, kept offline/separate from desktop proxy after signing; passphrase only in a trusted hidden terminal prompt. No key read/upload or Tower decision follows. Leaf key: separate0600 in0700 task storage, readable only by the service owner/root; the proxy receives no CA signing key. Keep private metadata/fingerprints and receipts local. Retain encrypted CA/leaf material for review; deletion/destruction needs separate approval.

Owner-managed LAN DNS supplies one A record; no AAAA, public port forwarding, VPN publication or automatic DNS/trust edits. Phone stays on the approved Wi-Fi, not cellular. Keep the application's existing one-year HSTS with no preload or parent-domain/includeSubDomains expansion. After a valid response the dedicated origin may require trusted HTTPS for that period even after the short leaf expires. Removing the task CA trust after shutdown is allowed only on explicit disposal authority and will intentionally leave that URL unusable until a trusted certificate exists; it does not restore HTTP. Do not reuse the hostname for HTTP or require retaining the CA key online for a year. Record exact task-owned DNS record, certificate trust identity and per-client removal steps before adding them; remove only those objects on later authority. No trust-store/browser-profile sweep.

## Proposed minimum client checks — no probes executed or approved here

One future45minute window; two bound devices, <=20 deliberate UI actions each plus <=12 exact diagnostic requests total,3s each/no automatic retry. Normal assets are local; no provider/sync/delivery actions. Proposed cases:

1. Each approved device: dedicated HTTPS hostname with ordinary certificate trust/no warning, normal existing-account login, assigned synthetic library/read-only navigation and responsive layout. One explicit synthetic note change after fresh password confirmation, then cross-device readback, only if separately authorized. Do not repeat the full desktop walkthrough.
2. Allowed client: unauthenticated private-page request yields login rather than records; wrong Host/Origin/forwarding inputs and missing/invalid CSRF are rejected without a mutation. Same-origin normal form/HTMX path succeeds. No token/password in CLI/URL/logs.
3. One **explicitly approved disallowed source**: bounded attempt to the exact private HTTPS endpoint is rejected by the ingress guard; expected owned guard counter rises, no personal payload. No arbitrary public endpoint. If no such source is approved, retain this acceptance gap instead of silently omitting it.
4. Approved source: direct backend access fails; unintended IPv6 access cannot reach the preview, checked only against approved local address scope. Confirm listener families/effective restrictions, not merely absence of AAAA. No namespace or peer-route creation is implicit.
5. Close owner writer; prove both owned units/processes/cgroups inactive and selected listeners closed, preserve synthetic state/receipts and remaining guards until owned cleanup approval. Device checks/owner observations and automated transport/state proofs must be reported separately.
