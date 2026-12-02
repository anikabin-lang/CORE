#!/bin/sh
# Check the CORE local infrastructure: PostgreSQL 18, S3 compatibility, image
# architectures. Portable POSIX sh: macOS, Linux and Windows (Git Bash).
#
# Usage (from anywhere):  sh infrastructure/scripts/check-local-env.sh
# Requires: Docker with Compose v2, uv, and infrastructure/.env.
set -eu

# Git Bash on Windows rewrites arguments that look like paths; turn that off.
MSYS_NO_PATHCONV=1
export MSYS_NO_PATHCONV

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
INFRA_DIR=$(cd "$SCRIPT_DIR/.." && pwd)
COMPOSE="docker compose --project-directory $INFRA_DIR -f $INFRA_DIR/docker-compose.yml"
FAILED=0

section() { printf '\n== %s\n' "$1"; }
pass() { printf '[PASS] %s\n' "$1"; }
warn() { printf '[WARN] %s\n' "$1"; }
fail() { printf '[FAIL] %s\n' "$1"; FAILED=1; }

if [ ! -f "$INFRA_DIR/.env" ]; then
  echo "infrastructure/.env not found. Copy infrastructure/.env.example and fill in the blank values." >&2
  exit 2
fi
command -v docker >/dev/null 2>&1 || { echo "docker not found" >&2; exit 2; }
command -v uv >/dev/null 2>&1 || { echo "uv not found (https://docs.astral.sh/uv/)" >&2; exit 2; }

section "Environment"
HOST_ARCH=$(docker version --format '{{.Server.Arch}}')
echo "docker engine: $(docker version --format '{{.Server.Version}}') ($(docker version --format '{{.Server.Os}}')/$HOST_ARCH)"
echo "compose: $(docker compose version --short)"
echo "uv: $(uv --version)"

section "Start stack (postgres, s3) and initialise the bucket"
$COMPOSE up -d --wait --quiet-pull postgres s3
if $COMPOSE run --rm s3-init; then pass "bucket and CORS initialised"; else fail "s3-init failed"; fi

section "PostgreSQL"
PG_VERSION=$($COMPOSE exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "show server_version_num"' | tr -d '[:space:]')
case "$PG_VERSION" in
  18*) pass "PostgreSQL server_version_num=$PG_VERSION (major 18)" ;;
  *) fail "expected PostgreSQL 18, got server_version_num=$PG_VERSION" ;;
esac

section "Image architectures"
# The CPU architecture the container actually runs on (not the image tag's default).
for svc in postgres s3; do
  machine=$($COMPOSE exec -T "$svc" uname -m | tr -d '[:space:]')
  case "$machine" in
    x86_64) arch=amd64 ;;
    aarch64|arm64) arch=arm64 ;;
    *) arch=$machine ;;
  esac
  if [ "$arch" = "$HOST_ARCH" ]; then
    pass "$svc container runs natively on $arch"
  else
    warn "$svc container runs on $arch under emulation on a $HOST_ARCH engine (not a native result)"
  fi
done
for img in $($COMPOSE config --images | sort -u); do
  if platforms=$(docker buildx imagetools inspect "$img" 2>/dev/null | grep 'Platform:' | awk '{print $2}' | tr '\n' ' '); then
    has_amd=no; has_arm=no
    case " $platforms" in *" linux/amd64 "*) has_amd=yes ;; esac
    case " $platforms" in *" linux/arm64"*) has_arm=yes ;; esac
    if [ "$has_amd" = yes ] && [ "$has_arm" = yes ]; then
      pass "$img publishes linux/amd64 and linux/arm64"
    else
      fail "$img manifest lacks amd64 or arm64 ($platforms)"
    fi
  else
    warn "could not read the manifest of $img (docker buildx unavailable?)"
  fi
done

section "S3 compatibility: host (browser and API role)"
RUN_ID=$(uv run --no-project python -c "import uuid; print(uuid.uuid4().hex[:12])")
if uv run --script "$INFRA_DIR/s3/compat_check.py" --role host --run-id "$RUN_ID"; then :; else FAILED=1; fi

section "S3 compatibility: second container (inference-service role)"
if $COMPOSE --profile tools run --rm s3-tools uv run --script compat_check.py --role container --run-id "$RUN_ID"; then :; else FAILED=1; fi

section "Cleanup"
uv run --script "$INFRA_DIR/s3/compat_check.py" --role cleanup --run-id "$RUN_ID" || true

section "Result"
if [ "$FAILED" -eq 0 ]; then
  echo "All essential checks passed on $HOST_ARCH."
else
  echo "One or more essential checks FAILED on $HOST_ARCH. See [FAIL] lines above."
fi
exit "$FAILED"
