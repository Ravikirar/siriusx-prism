FROM python:3.12-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e AS install
ENV PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements/runtime-linux.lock /build/runtime.lock
COPY dist/*.whl /build/wheel/
RUN python -m venv --without-pip /opt/runtime \
 && python -m pip --python /opt/runtime install --no-cache-dir --no-compile --require-hashes -r /build/runtime.lock \
 && python -m pip --python /opt/runtime install --no-cache-dir --no-compile --no-deps /build/wheel/*.whl

FROM python:3.12-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e AS minimize
ARG RELEASE_VERSION
ARG BUILD_ID
ARG SOURCE_COMMIT
ARG BUILD_TIMESTAMP
LABEL org.opencontainers.image.title="SiriusX Context Optimizer" \
      org.opencontainers.image.version="$RELEASE_VERSION" \
      org.opencontainers.image.revision="$SOURCE_COMMIT" \
      org.opencontainers.image.created="$BUILD_TIMESTAMP" \
      io.siriusx.build-id="$BUILD_ID"
# Retain the pinned interpreter's standard-library bytecode: removing it breaks
# the frozen startup/resource deadlines at 0.5 CPU. No app/dependency bytecode,
# developer caches or request data are generated or copied into the image.
RUN python -m pip uninstall -y pip setuptools wheel \
 && groupadd --gid 10001 siriusx \
 && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin siriusx \
 && mkdir -p /opt/siriusx /var/lib/siriusx \
 && chown 10001:10001 /var/lib/siriusx
COPY --from=install /opt/runtime /opt/runtime
COPY scripts/healthcheck.py /opt/siriusx/healthcheck.py
COPY scripts/minimize_runtime.py /opt/siriusx/minimize_runtime.py
# The service is an immutable Python runtime, not a general-purpose Debian host.
# Remove complete unused OS package payloads; preserve every Python component.
RUN python /opt/siriusx/minimize_runtime.py
# Materialize the same Debian/Python filesystem without deleted package bytes
# in ancestor layers. This changes no OS family, interpreter or native version.
FROM scratch AS runtime
ARG RELEASE_VERSION
ARG BUILD_ID
ARG SOURCE_COMMIT
ARG BUILD_TIMESTAMP
LABEL org.opencontainers.image.title="SiriusX Context Optimizer" \
      org.opencontainers.image.version="$RELEASE_VERSION" \
      org.opencontainers.image.revision="$SOURCE_COMMIT" \
      org.opencontainers.image.created="$BUILD_TIMESTAMP" \
      io.siriusx.build-id="$BUILD_ID" \
      org.opencontainers.image.base.name="python:3.12-slim-bookworm" \
      org.opencontainers.image.base.digest="sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e"
COPY --from=minimize / /
ENV LANG=C.UTF-8 GPG_KEY=7169605F62C751356D054A26A821E680E5FA6305 \
    PYTHON_VERSION=3.12.14 PYTHON_SHA256=5c8462af5790baf43a321a1559dbe0db06d1be4300fb85fb53c40060668e548a
ENV PATH="/opt/runtime/bin:/usr/local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    SIRIUSX_BIND_HOST=0.0.0.0 SIRIUSX_BIND_PORT=8080 SIRIUSX_TELEMETRY_ENABLED=false
USER 10001:10001
WORKDIR /opt/siriusx
EXPOSE 8080
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 CMD ["python", "/opt/siriusx/healthcheck.py"]
CMD ["siriusx-serve"]
