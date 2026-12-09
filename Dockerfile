# syntax=docker/dockerfile:1.7
# Optional slim multi-arch container image for postscanmail-mcp (linux/amd64, linux/arm64).
# Zero bundled LLM/VLM/embedding/CRF/libpostal weights.
# System packages (Debian): poppler-utils (GPL-2.0-or-later) and tesseract-ocr (Apache-2.0);
# Python application package (postscanmail-mcp): MIT. See docs/DOCKER.md for details.

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS builder
COPY --from=uv /uv /uvx /usr/local/bin/

ENV UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

ARG INSTALL_EXTRAS=""

WORKDIR /build
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src/ ./src/
COPY schemas/ ./schemas/
COPY tools/vision_ocr.swift ./tools/vision_ocr.swift

RUN set -eu; \
    extra_args=""; \
    if [ -n "${INSTALL_EXTRAS}" ]; then \
      old_ifs="${IFS}"; \
      IFS=","; \
      for extra in ${INSTALL_EXTRAS}; do \
        extra_trimmed=$(printf '%s' "${extra}" | tr -d '[:space:]'); \
        if [ -n "${extra_trimmed}" ]; then \
          extra_args="${extra_args} --extra ${extra_trimmed}"; \
        fi; \
      done; \
      IFS="${old_ifs}"; \
    fi; \
    # shellcheck disable=SC2086
    uv sync --frozen --no-dev --no-editable ${extra_args}

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS runtime

LABEL org.opencontainers.image.title="postscanmail-mcp" \
      org.opencontainers.image.description="Unofficial CLI, local OCR archive, and MCP server for PostScan Mail" \
      org.opencontainers.image.url="https://github.com/thoughtpunch/postscanmail-mcp" \
      org.opencontainers.image.source="https://github.com/thoughtpunch/postscanmail-mcp" \
      org.opencontainers.image.documentation="https://github.com/thoughtpunch/postscanmail-mcp/blob/main/docs/DOCKER.md" \
      org.opencontainers.image.licenses="MIT AND GPL-2.0-or-later AND Apache-2.0" \
      io.modelcontextprotocol.server.name="io.github.thoughtpunch/postscanmail-mcp"

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        poppler-utils \
        tesseract-ocr \
        tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Create unprivileged psm user with image-owned read-only HOME=/home/psm (never inside /data or /tmp).
RUN groupadd --gid 1000 psm \
    && useradd --uid 1000 --gid 1000 --home-dir /home/psm --create-home --shell /usr/sbin/nologin psm \
    && chmod 0555 /home/psm \
    && mkdir -p /data /var/lib/psm \
    && chown 1000:1000 /data /var/lib/psm

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /build/schemas /usr/local/share/postscanmail/schemas

# Signal-forwarding non-root sync loop for the optional Compose `sync` profile.
RUN cat <<'EOF' > /usr/local/bin/psm-sync-loop
#!/bin/sh
set -eu

interval="${PSM_SYNC_INTERVAL_SECONDS:-21600}"
jobs="${PSM_SYNC_JOBS:-4}"

case "${interval}" in
  ''|*[!0-9]*)
    echo "ERROR: PSM_SYNC_INTERVAL_SECONDS must be an integer >= 60 (got '${interval}')" >&2
    exit 2
    ;;
esac
if [ "${interval}" -lt 60 ]; then
  echo "ERROR: PSM_SYNC_INTERVAL_SECONDS must be >= 60 (got '${interval}')" >&2
  exit 2
fi

case "${jobs}" in
  ''|*[!0-9]*)
    echo "ERROR: PSM_SYNC_JOBS must be an integer >= 1 (got '${jobs}')" >&2
    exit 2
    ;;
esac
if [ "${jobs}" -lt 1 ]; then
  echo "ERROR: PSM_SYNC_JOBS must be >= 1 (got '${jobs}')" >&2
  exit 2
fi

child=""
stopping=0

stop_handler() {
  stopping=1
  if [ -n "${child}" ]; then
    kill -TERM "${child}" 2>/dev/null || true
    wait "${child}" 2>/dev/null || true
  fi
  exit 0
}

trap stop_handler TERM INT

while [ "${stopping}" -eq 0 ]; do
  psm sync -j "${jobs}" &
  child=$!
  set +e
  wait "${child}"
  rc=$?
  set -e
  child=""
  if [ "${stopping}" -ne 0 ]; then
    exit 0
  fi
  if [ "${rc}" -ne 0 ]; then
    echo "psm sync exited with code ${rc}; will retry in ${interval}s" >&2
  fi
  sleep "${interval}" &
  child=$!
  wait "${child}" || true
  child=""
done
EOF
RUN chmod 0755 /usr/local/bin/psm-sync-loop

ENV PATH="/opt/venv/bin:${PATH}" \
    HOME="/home/psm" \
    PSM_DATA_DIR="/data" \
    XDG_CACHE_HOME="/tmp/psm-cache" \
    PYTHONDONTWRITEBYTECODE="1" \
    PYTHONUNBUFFERED="1"

USER 1000:1000
WORKDIR /data

ENTRYPOINT ["postscanmail-mcp"]
