#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/lime-connect-chatbot"
SWAP_FILE="/swapfile"
SWAP_SIZE="2G"

if [[ ${EUID} -ne 0 ]]; then
  echo "ERROR: Run this script as root or via sudo." >&2
  exit 1
fi

echo "==> [1/4] Configuring ${SWAP_SIZE} Linux swap at ${SWAP_FILE}"
if ! swapon --show=NAME --noheadings | grep -qx "${SWAP_FILE}"; then
  if [[ ! -f "${SWAP_FILE}" ]]; then
    fallocate -l "${SWAP_SIZE}" "${SWAP_FILE}" || dd if=/dev/zero of="${SWAP_FILE}" bs=1M count=2048 status=progress
  fi
  chmod 600 "${SWAP_FILE}"
  mkswap "${SWAP_FILE}"
  swapon "${SWAP_FILE}"
else
  echo "Swap file ${SWAP_FILE} is already active."
fi

if ! grep -qE "^${SWAP_FILE}[[:space:]]" /etc/fstab; then
  echo "${SWAP_FILE} none swap sw 0 0" >> /etc/fstab
fi

if [[ ! -f /etc/sysctl.d/99-lime-connect-swap.conf ]]; then
  cat <<'EOF' > /etc/sysctl.d/99-lime-connect-swap.conf
vm.swappiness=10
EOF
  sysctl -p /etc/sysctl.d/99-lime-connect-swap.conf >/dev/null || true
fi

echo "==> [2/4] Installing Docker Engine & Compose plugin"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y --no-install-recommends ca-certificates curl gnupg lsb-release git ufw

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  if [[ ! -f /etc/apt/keyrings/docker.asc ]]; then
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
  fi

  ARCH="$(dpkg --print-architecture)"
  CODENAME="$(. /etc/os-release && echo "${VERSION_CODENAME}")"
  cat <<EOF > /etc/apt/sources.list.d/docker.list
deb [arch=${ARCH} signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${CODENAME} stable
EOF

  apt-get update -y
  apt-get install -y --no-install-recommends \
    docker-ce \
    docker-ce-cli \
    containerd.io \
    docker-buildx-plugin \
    docker-compose-plugin
fi

systemctl enable --now docker

if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
  usermod -aG docker "${SUDO_USER}" || true
fi

echo "==> [3/4] Configuring UFW firewall (22, 80, 443)"
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo "==> [4/4] Preparing ${APP_DIR}"
mkdir -p "${APP_DIR}"
if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
  chown -R "${SUDO_USER}:${SUDO_USER}" "${APP_DIR}"
fi

echo ""
echo "Lightsail bootstrap complete."
echo "Next steps:"
echo "  1. Clone the repository into ${APP_DIR} (if not already cloned)."
echo "  2. Create ${APP_DIR}/.env from .env.example (set OPENROUTER_API_KEY, DEMO_ACCESS_PASSWORD, SITE_ADDRESS)."
echo "  3. Start production stack: cd ${APP_DIR} && docker compose -f docker-compose.prod.yml up -d --build"
