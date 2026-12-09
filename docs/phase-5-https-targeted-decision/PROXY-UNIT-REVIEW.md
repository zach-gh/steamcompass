# Native connected-preview design — inert review text, not installed configuration

December 9, 2026 Eastern. **All blocks below are proposals with unresolved private placeholders.** No proxy configuration, application configuration, unit, pipe lease, certificate, firewall transaction or listener was created. No unit verification/rehearsal/activation is authorized by these bytes. Use only after independent review and separate exact preparation/execution authority. [Decision report](../PHASE-5-HTTPS-TARGETED-DECISION.md) records unresolved ingress/package evidence.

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

## Standard platform lifetime and noninteractive owned stop

Use **three unique, create-only transient system services**, all under the same unprivileged desktop UID/GID. No persistent unit/drop-in, enablement, daemon-reload, sudoers/polkit change, binary file capability or sysctl change. Exact unit names, executable identities, empty-name collisions, private paths and properties must be bound before future preparation. No unit is created now.

| Property | Lease unit | App unit | Proxy unit |
| --- | --- | --- | --- |
| Type / command | `exec`; pinned `/usr/bin/cat`, consuming only a dedicated pipe read end | `exec`; existing pinned interpreter `-I -B -m steamcompass --config <HTTPS_CONFIG> serve` | `exec`; pinned native nginx `-p <TASK_DIRECTORY>/ -c <REVIEWED_PROXY_CONFIG> -g 'daemon off; master_process off;'` |
| User / privilege | Desktop owner; no capabilities | Same owner; no capabilities | Same owner; only `CAP_NET_BIND_SERVICE` in ambient/bounding sets |
| Dependence | No dependent start command in its body | `BindsTo=<LEASE>.service`, `After=<LEASE>.service` | `BindsTo=<LEASE>.service <APP>.service`, `After=<LEASE>.service <APP>.service` |
| Runtime | `RuntimeMaxSec=2700`, no extension/watchdog protocol | `RuntimeMaxSec=2700` | `RuntimeMaxSec=2700` |
| Stop/restart | `Restart=no`, `KillMode=control-group`, `TimeoutStopSec=10s` | Same; `KillSignal=SIGINT` for graceful app exit | Same; `KillSignal=SIGQUIT` for nginx graceful shutdown |
| Inheritance | `RemainAfterExit=no`, `UMask=0077`, `NoNewPrivileges=yes` | Same; explicit minimal environment/path settings | Same; no group expansion or root master |
| Address families | None needed | `AF_UNIX AF_INET` only | `AF_UNIX AF_INET` only |
| Resource caps | `TasksMax=8`, `MemoryMax=32M` | `TasksMax=64`, `MemoryMax=512M` | `TasksMax=16`, `MemoryMax=128M` |

**Owner channel:** the ordinary unprivileged handoff opens one anonymous pipe with close-on-exec descriptors. It retains the **only writer**. A one-time trusted-terminal `sudo -v` authenticates bootstrap; each exact unit submission then uses `sudo -n -- systemd-run ...`. The lease submission uses `--pipe --wait`, `stdin=<read end>`, `stdout/stderr=<private/null sinks>` and `close_fds=True`; only the read end passes through to `cat`, never the writer. The ordinary handoff closes its read copy. No lease data/heartbeat is sent, no custom root daemon/script is installed. Systemd's documented [pipe FD relay](https://www.freedesktop.org/software/systemd/man/latest/systemd-run.html) supplies EOF semantics; [BindsTo with After](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html) stops dependent units when the lease/app goes inactive.

**Exact noninteractive owned-stop authority:** the ordinary owner closes its retained writer FD. Kernel EOF terminates the otherwise-blocked `cat`; the existing system manager stops the dependent units/cgroups. No privileged command, credential cache or password prompt is needed at shutdown. Cancellation/HUP/TERM handlers close that FD in `finally`; owner-process death closes it in the kernel. All spawned processes must lack duplicate writers. A bare PTY, `--wait`, or terminal-window close is not used as proof of lifetime binding. The lease's independent manager-enforced deadline covers an owner that stays alive but ceases making progress. Its [RuntimeMaxSec](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html) uses Type=exec, not oneshot/notify; no deadline-extension protocol is exposed.

Startup sequence: establish fresh connected-window/manifest confirmation; reserve unused names and paths; create pipe; submit lease and verify exact UID/MainPID/active state; submit app, verify intended owned loopback listener/auth health; submit proxy only after exact ingress controls, key/trust/config/package guards pass. Recheck that the **same** live lease/writer and session bound still hold before every submission. Never resubmit/restart an expired/failed unit or resume a stopped record. Unit start success is not HTTP/TLS readiness. Use `StartLimitIntervalSec=infinity`, `StartLimitBurst=1` as an additional no-restart guard; do not treat rate limits or unit GC as a durable spent-authority ledger.

On partial start or any failure: close writer, await only the exact created units/cgroups; preserve failure results. Manager unit stop policy may escalate to SIGKILL **inside those exact cgroups** after10s, not a generic host kill/recovery. Save unit identity/effective properties before GC; no `reset-failed` or cleanup sweep. Verify required status fields strictly (no missing/duplicate/malformed defaults), exact cgroups empty/units inactive and both IPv4/IPv6 listeners absent. Reuse the accepted strict proof contract; do not infer closure from one successful command. If proof fails, report residual exposure and keep ingress protection; no automatic restart/removal.

This resolves the proposed stop *authority* using kernel pipe ownership and the platform manager. The private handoff still needs exact FD/argument/property binding and a reviewed nonroot FD-ownership check; native service FD relay, dependency stop behavior, effective capabilities and privileged teardown have **not** been executed or qualified. A separate bounded execution approval is required; no new custom privileged controller framework is proposed. No broad `systemctl stop nginx`, system user/group change or persistent admin grant is needed.

## Proposed ingress changes and rollback constraints

Saved IPv4 INPUT reaches a VPN accept path before UFW and a conntrack-established accept before user rules. A late UFW allow/deny alone cannot enforce two-client-only exposure. After missing IPv6/NAT/mark/routing/runner evidence is reviewed, propose an **owned, nonpersistent inet INPUT guard** before observed priority0 filters. Proposed INPUT priority is `-310`, before the captured priority0 filters and usual compatibility mangle priority; this is a proposed value requiring collision/effective-path review. At that priority, for the exact private destination/TCP443 require both the chosen physical ingress interface and one of the two client /32s; drop everything else to this owned endpoint. Protect the owned loopback backend against non-loopback arrival, including translated paths. Do not match unrelated destination addresses, ports, forwarding, marks or services.

The guard is drop-only for nonapproved ingress; its allowed fallthrough is not a permit through the later default-drop policy. Two separately owned source/interface/destination-specific allows would be needed in the actual relevant IPv4 user-filter path. No UFW reload/persistent change is proposed. Preserve rule handles, full exact rule identity and comments; fail on collisions or unexpected duplicates. Existing NAT/mark order and effective IPv6/compatibility paths are incomplete, so **no final kernel batch or priority clearance is claimed**. No firewall check/load was run. Do not reuse Mojito bridge/gateway guards or change its state.

Rollback order: stop/verify app+proxy first; while any owned exposure remains, retain guards. Remove only approved exact allow rules and the ownership-verified guard after closure is proved and deletion is separately authorized. No flush/reset or unrelated counter/rule changes. Failed removal is a retained-state finding, not permission for generic recovery. Package files/account effects, original preview data, TLS material and audits are retained unless separately approved for disposal.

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
