#!/usr/bin/env bash
# First install and later updates on an Ubuntu server. Run from the repository root:
#   bash deploy/setup.sh your-name.duckdns.org
set -euo pipefail

DOMAIN="${1:-}"
cd "$(dirname "$0")/.."
ENV_FILE=deploy/.env
COMPOSE="sudo docker compose -f deploy/docker-compose.deploy.yml --env-file $ENV_FILE"

if [ ! -f "$ENV_FILE" ]; then
  case "$DOMAIN" in
    *.*) ;;
    *) echo "Give the domain that points to this server: bash deploy/setup.sh name.duckdns.org"; exit 1 ;;
  esac
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "== Installing Docker"
  curl -fsSL https://get.docker.com | sudo sh
fi

# Some cloud images (Oracle Ubuntu among them) block web ports in the server's own firewall.
if command -v iptables >/dev/null 2>&1; then
  for port in 80 443; do
    sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null || sudo iptables -I INPUT -p tcp --dport "$port" -j ACCEPT
  done
  if command -v netfilter-persistent >/dev/null 2>&1; then sudo netfilter-persistent save >/dev/null; fi
fi

if [ ! -f "$ENV_FILE" ]; then
  echo "== Creating $ENV_FILE with new secrets"
  ( umask 077
    {
      echo "APP_DOMAIN=$DOMAIN"
      echo "SECRET_KEY=$(openssl rand -hex 32)"
      echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
      echo "STORAGE_ENCRYPTION_KEY=$(openssl rand -base64 32)"
    } > "$ENV_FILE" )
  echo "!! Copy $ENV_FILE to a safe place NOW. Without STORAGE_ENCRYPTION_KEY, uploaded files can never be opened."
else
  echo "== Keeping the existing $ENV_FILE (secrets are never regenerated)"
fi

echo "== Building (the first build can take several minutes)"
$COMPOSE build
echo "== Starting"
$COMPOSE up -d || { $COMPOSE ps -a; $COMPOSE logs --tail 60 migrate api web caddy; exit 1; }
# Nginx and Caddy keep old addresses and old config after an update, so restart them.
$COMPOSE restart web caddy
$COMPOSE ps
echo
echo "Open https://$(grep '^APP_DOMAIN=' "$ENV_FILE" | cut -d= -f2-)  (the first certificate can take a minute)"
