# Docker & Compose Deployment

> **Unofficial open-source project.** `postscanmail-mcp` is not affiliated with or endorsed by PostScan Mail.

Docker is an **optional secondary distribution** for Linux servers, NAS/homelab hosts (Synology, Unraid, TrueNAS), CI pipelines, and Windows/WSL.

- **macOS desktop users:** prefer native [Homebrew](https://github.com/thoughtpunch/homebrew-tap) or `uvx --from postscanmail-mcp ...` so you keep macOS Apple Vision OCR, iCloud Drive integration, and native `launchd` scheduling.
- **Single-writer rule:** never run two active writers (for example, macOS `launchd` and a Docker Compose `sync` container) against the same archive directory at the same time. Pick one writer per archive.

## Image Properties

- **Registry:** `ghcr.io/thoughtpunch/postscanmail-mcp` (`linux/amd64`, `linux/arm64`)
- **Base:** pinned `python:3.12-slim` multi-stage build with `poppler-utils` and `tesseract-ocr` (`tesseract-ocr-eng`)
- **Zero bundled ML/LLM weights:** contains no LLM, VLM, embedding, CRF, or `libpostal` models (Debian `tesseract-ocr-eng` language data is included for offline Linux OCR)
- **Hardened runtime:** non-root user `psm` (`1000:1000`), image-owned read-only `HOME=/home/psm`, `--read-only` rootfs compatible with `--tmpfs /tmp`, no bundled `.env`

## Quick Start

### 1. Create a host archive directory and secrets file

Pre-create your bind-mounted archive directory with ownership matching `PUID:PGID` (defaults to `1000:1000`):

```bash
mkdir -p ./data
cat <<'EOF' > ./postscanmail.env
POSTSCANMAIL_API_KEY=your-postscanmail-api-key
EOF
chmod 600 ./postscanmail.env
```

> Never store `.env` inside `/data`. `postscanmail-mcp` refuses to load any dotenv file located inside the archive directory.

### 2. Run a one-off sync with `docker run`

```bash
docker run --rm \
  --read-only --init \
  --cap-drop ALL --security-opt no-new-privileges:true \
  --tmpfs /tmp:size=256m,mode=1777 \
  --user "$(id -u):$(id -g)" \
  --entrypoint psm \
  -e PSM_ENV_FILE=/run/secrets/postscanmail_env \
  -v "$(pwd)/postscanmail.env:/run/secrets/postscanmail_env:ro" \
  -v "$(pwd)/data:/data" \
  ghcr.io/thoughtpunch/postscanmail-mcp:0.3.0 sync
```

### 3. Run scheduled background sync with Docker Compose

`compose.yaml` mounts your `.env` file as a read-only Docker secret at `/run/secrets/postscanmail_env` (instead of Compose `env_file`, preserving the allowlisted dotenv boundary) and runs a signal-forwarding non-root sync loop (`PSM_SYNC_INTERVAL_SECONDS` must be an integer `>= 60`, default `21600` = 6 hours):

```bash
export PUID=$(id -u) PGID=$(id -g)
export PSM_SECRET_FILE="$(pwd)/postscanmail.env"
export PSM_HOST_DATA_DIR="$(pwd)/data"

# One-off CLI command:
docker compose --profile cli run --rm cli sync
docker compose --profile cli run --rm cli audit

# Background scheduled sync:
docker compose --profile sync up -d
```

### 4. Register Docker as a stdio MCP server

See [examples/mcp/docker-mcp.json](../examples/mcp/docker-mcp.json) for a drop-in MCP client config. With Claude Code:

```bash
claude mcp add --scope user postscanmail -- \
  docker run -i --rm --read-only --init \
  --cap-drop ALL --security-opt no-new-privileges:true \
  --tmpfs /tmp:size=256m,mode=1777 \
  --user 1000:1000 \
  -e PSM_ENV_FILE=/run/secrets/postscanmail_env \
  -v /absolute/path/to/postscanmail.env:/run/secrets/postscanmail_env:ro \
  -v /absolute/path/to/data:/data \
  ghcr.io/thoughtpunch/postscanmail-mcp:0.3.0
```

## NAS / SMB / NFS Volumes (`mnt://`)

Inside a container, `os.path.ismount("/data")` alone cannot tell whether a host NAS share was detached before Docker bind-mounted an empty local folder. To prevent silently writing to the host boot disk and to avoid SQLite locking corruption over SMB/NFS:

1. Mount your NAS share on the host and initialize the volume sentinel once:
   ```bash
   docker run --rm --entrypoint psm \
     --user "$(id -u):$(id -g)" \
     -e MAIL_STORAGE_PATH=mnt:///data \
     -v /mnt/nas/postscanmail:/data \
     ghcr.io/thoughtpunch/postscanmail-mcp:0.3.0 storage init-mount
   ```
   This writes `.psm-volume-id` inside the live mounted share. Future runs refuse to create directories or open SQLite if `.psm-volume-id` is missing or unwritable.
2. Set `PSM_LOCAL_STATE_DIR=/var/lib/psm` and mount a **local** Docker volume (not the network share) at `/var/lib/psm` so `index.db` and `.sync.lock` stay on local POSIX storage while `mail/` and `extractions/` live on the NAS.

## Building with Optional Extras (`extract`, `s3`)

The published image ships the lean core package (zero optional extras). To build locally with fuzzy sender/date matching (`extract`) or S3/R2/MinIO (`s3`):

```bash
docker build --build-arg INSTALL_EXTRAS=extract,s3 -t postscanmail-mcp:local .
```

## Opt-in Local BYOM Extraction (Ollama on the Host)

The image never bundles an LLM. To call an OpenAI-compatible server running on the Docker host (e.g. Ollama):

```bash
docker run --rm --entrypoint psm \
  --add-host host.docker.internal:host-gateway \
  -e PSM_ENV_FILE=/run/secrets/postscanmail_env \
  -e PSM_LLM_BASE_URL=http://host.docker.internal:11434/v1 \
  -e PSM_LLM_INSECURE_HOSTS=host.docker.internal \
  -e PSM_LLM_MODEL=qwen2.5:14b \
  -v "$(pwd)/postscanmail.env:/run/secrets/postscanmail_env:ro" \
  -v "$(pwd)/data:/data" \
  ghcr.io/thoughtpunch/postscanmail-mcp:0.3.0 extract --all-missing --mode llm
```

`PSM_LLM_BASE_URL` and `PSM_LLM_INSECURE_HOSTS` are intentionally read from process environment variables rather than `.env` files.

## Licenses & Debian System Packages

- `postscanmail-mcp` (Python source code in this repository) is licensed under the **MIT License** ([LICENSE](../LICENSE)).
- The container runtime image installs upstream Debian packages including **`poppler-utils`** (GPL-2.0-or-later) and **`tesseract-ocr`** (Apache-2.0). Corresponding Debian source packages are available from Debian's official archive mirrors for the pinned `python:3.12-slim` base image, and published GHCR releases attach SPDX SBOM and SLSA provenance attestations.
