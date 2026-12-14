#!/usr/bin/env bash
# One-time server setup for Ubuntu 22.04 / 24.04 (Azure, Oracle, AWS ...)
# Usage:  bash setup-server.sh https://github.com/<user>/<repo>.git
set -euo pipefail

REPO_URL="${1:?Usage: bash setup-server.sh <git-repo-url>}"
APP_DIR="$HOME/$(basename "$REPO_URL" .git)"

echo ">>> Installing Docker Engine + Compose plugin"
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"

echo ">>> Cloning project into $APP_DIR"
if [ -d "$APP_DIR/.git" ]; then git -C "$APP_DIR" pull; else git clone "$REPO_URL" "$APP_DIR"; fi
cd "$APP_DIR"

if [ ! -f .env ]; then
  echo ">>> Creating .env with random secrets"
  cat > .env <<ENV
DB_PASSWORD=$(openssl rand -hex 16)
SECRET_KEY=$(openssl rand -hex 32)
APP_PORT=80
ENV
fi

echo ">>> Opening port 80 in the OS firewall (if ufw is active)"
if command -v ufw >/dev/null && sudo ufw status | grep -q "Status: active"; then
  sudo ufw allow 22/tcp && sudo ufw allow 80/tcp
fi
# Oracle Cloud Ubuntu images block port 80 with iptables by default
if sudo iptables -L INPUT -n 2>/dev/null | grep -q "REJECT"; then
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
  sudo apt-get install -y iptables-persistent && sudo netfilter-persistent save || true
fi

echo ">>> Starting the stack"
sudo docker compose up -d --build
sudo docker compose ps

IP=$(curl -s https://api.ipify.org || echo "<server-ip>")
echo
echo "Done. Open:  http://$IP"
