# Official Docker Python 3.14.10 slim-trixie, reviewed linux/amd64 manifest.
FROM python:3.14.10-slim-trixie@sha256:080b4f1282edb604b21e61dfca35d1d215ed6cd1c17de27ccfc34e6fadc4ee49 AS builder
WORKDIR /build
COPY container/requirements.txt requirements.txt
RUN python -m pip install --no-cache-dir --disable-pip-version-check --require-hashes --prefix=/opt/runtime -r requirements.txt
COPY dist/*.whl /build/
RUN python -m pip install --no-cache-dir --disable-pip-version-check --no-deps --prefix=/opt/runtime /build/steamcompass-*.whl

FROM python:3.14.10-slim-trixie@sha256:080b4f1282edb604b21e61dfca35d1d215ed6cd1c17de27ccfc34e6fadc4ee49
# Review the trixie-security pins together with the base (docs/phase-5-offline/container.md).
RUN set -eu; \
    set -- \
       libc6=2.41-12+deb13u6 \
       libc-bin=2.41-12+deb13u6 \
       libssl3t64=3.5.10-1~deb13u1 \
       openssl=3.5.10-1~deb13u1 \
       openssl-provider-legacy=3.5.10-1~deb13u1 \
       libzstd1=1.5.7+dfsg-1+deb13u1 \
       login.defs=1:4.17.5-0+deb13u1 \
       passwd=1:4.17.5-0+deb13u1; \
    apt-get update --error-on=any; \
    apt-get install -y --no-install-recommends --only-upgrade --no-remove "$@"; \
    for pin in "$@"; do \
        actual="$(dpkg-query -W -f='${db:Status-Status} ${Package}=${Version}' "${pin%%=*}")"; \
        test "$actual" = "installed $pin"; \
    done; \
    rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/runtime/lib/python3.14/site-packages
COPY --from=builder /opt/runtime /opt/runtime
RUN rm -rf /usr/local/lib/python3.14/site-packages/pip* /usr/local/bin/pip* /root/.cache \
    && rm -f /usr/bin/mount /usr/bin/umount /usr/bin/nsenter /usr/bin/infocmp \
    && find /usr -xdev -type f -perm /6000 -exec chmod a-s {} + \
    && mkdir -p /app /data /keys /backups /cache \
    && chown 10001:10001 /app /data /keys /backups /cache \
    && chmod 700 /data /keys /backups /cache
USER 10001:10001
WORKDIR /app
EXPOSE 8000
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2).read(32)"]
ENTRYPOINT ["python", "-m", "steamcompass"]
CMD ["--config", "/app/config.toml", "serve"]
