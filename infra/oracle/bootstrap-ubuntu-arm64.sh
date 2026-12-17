#!/usr/bin/env bash
# First-time setup for an Oracle Cloud Always Free Ampere A1 Ubuntu VM.
# Keeps the FireMind API bound to loopback; it does not publish an internet endpoint.
set -Eeuo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run with sudo: sudo bash infra/oracle/bootstrap-ubuntu-arm64.sh" >&2
  exit 1
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
APP_DIR="$(cd -- "${SCRIPT_DIR}/../.." && pwd -P)"

if [[ ! -d "${APP_DIR}/.git" ]]; then
  echo "Run this script from a checked-out FireMind repository." >&2
  exit 1
fi

if [[ "$(git -C "${APP_DIR}" branch --show-current)" != "feature/firemind-cloud-animation-suite" ]]; then
  echo "Expected branch feature/firemind-cloud-animation-suite; refusing to deploy another branch." >&2
  exit 1
fi

if [[ ! -r /etc/os-release ]]; then
  echo "Cannot identify the operating system." >&2
  exit 1
fi
. /etc/os-release
if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "24.04" ]]; then
  echo "This bootstrap supports Ubuntu Server 24.04 only." >&2
  exit 1
fi

ARCH="$(dpkg --print-architecture)"
if [[ "${ARCH}" != "arm64" ]]; then
  echo "Expected an ARM64/AArch64 Oracle Ampere A1 instance; detected ${ARCH}." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl git openssl

install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc

cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${VERSION_CODENAME}
Components: stable
Architectures: ${ARCH}
Signed-By: /etc/apt/keyrings/docker.asc
EOF

apt-get update
apt-get install -y --no-install-recommends \
  docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker

cd "${APP_DIR}"

# Keep this stack private until an adult operator has configured HTTPS and
# completed the repository's privacy/security release checklist.
if ! grep -Fq '127.0.0.1:8000:8000' docker-compose.yml; then
  echo "The Compose gateway is not loopback-bound; refusing to start it." >&2
  exit 1
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
fi

set_secret_if_placeholder() {
  local key="$1"
  local value
  if ! grep -qE "^\${key}=" .env; then
    echo "Missing ${key} entry in .env.example." >&2
    exit 1
  fi
  if grep -qE "^\${key}=(replace|)$" .env; then
    value="$(openssl rand -hex 32)"
    sed -i "s|^\${key}=.*|\${key}=\${value}|" .env
  fi
}

set_secret_if_placeholder FIREMIND_API_KEY
set_secret_if_placeholder FIREMIND_ID_PEPPER

# Fail closed: never turn on public inference during automated provisioning.
if grep -q '^FIREMIND_ENV=' .env; then
  sed -i 's/^FIREMIND_ENV=.*/FIREMIND_ENV=production/' .env
else
  printf '\nFIREMIND_ENV=production\n' >> .env
fi
chmod 600 .env

docker compose config -q
docker compose up -d --build
docker compose ps

echo
echo "FireMind containers have been started."
echo "Local-only check: curl http://127.0.0.1:8000/"
echo "The gateway is NOT published to the internet. Do not open ports 8000 or 8080."
echo "Android access requires a separately reviewed HTTPS domain/reverse-proxy setup."
echo "Public inference remains disabled by the code-level production release gate."
