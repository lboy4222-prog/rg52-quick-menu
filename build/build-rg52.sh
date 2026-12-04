#!/usr/bin/env bash
set -euo pipefail
if [ "$#" -ne 2 ] || [ ! -f "$1" ]; then
  echo "Usage: bash build/build-rg52.sh /path/to/mali.tar.gz NEW_OUTPUT_DIRECTORY" >&2
  exit 2
fi
if [ "$(uname -m)" != aarch64 ]; then
  echo "Run this build on an ARM64 Linux host with Docker." >&2
  exit 2
fi
command -v docker >/dev/null
base=$(cd "$(dirname "$0")/.." && pwd -P)
bsp=$(realpath "$1")
# A new output directory prevents overwriting a previous build or the source tree.
mkdir -- "$2"
out=$(realpath "$2")
docker run --rm --platform linux/arm64 \
  --mount "type=bind,source=$base,target=/work,readonly" \
  --mount "type=bind,source=$bsp,target=/rg52-bsp/mali.tar.gz,readonly" \
  --mount "type=bind,source=$out,target=/out" \
  --mount type=bind,source=/etc/ssl/certs/ca-certificates.crt,target=/host-ca.crt,readonly \
  --env PYTHONDONTWRITEBYTECODE=1 \
  debian:trixie-20260610-slim@sha256:d7e12182ce18b85b93007c1dedf31f2d29e01ccf3182cc4017c709b6259bc132 \
  bash /work/build/container-build.sh
