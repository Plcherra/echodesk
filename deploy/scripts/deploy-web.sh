#!/usr/bin/env bash
# Build the Vite web app and publish it for nginx.
#
# Source:  web/          (repo path from project root)
# Target:  /var/www/echodesk-web
#
# Run from project root on the VPS:
#   bash deploy/scripts/deploy-web.sh
#
# Reads NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY from the
# app .env (/opt/echodesk/app/.env) and exports them as VITE_SUPABASE_URL and
# VITE_SUPABASE_ANON_KEY. VITE_API_BASE_URL is set empty so the browser calls
# same-origin /api (nginx proxies that to FastAPI).
#
# Requires: node, npm, rsync, sudo.
# Vite 6.4 (see web/package-lock.json) accepts Node.js 18.x, 20.x, or 22+.
# Node 19 and 21 are not supported. CI uses Node.js 22.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WEB_DIR="$ROOT/web"
SRC_DIR="$WEB_DIR/dist"
TARGET_DIR="/var/www/echodesk-web"
NGINX_USER="www-data"
ENV_FILE="$ROOT/.env"

print_node_install() {
  echo "Install Node.js 22 (Vite 6.4 needs Node.js 18.x, 20.x, or 22+; CI uses 22):"
  echo "  curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -"
  echo "  sudo apt-get install -y nodejs"
  echo "Confirm with: node -v && npm -v"
  echo "Ubuntu 24.04's apt nodejs package (18.x) is new enough if it is already installed."
}

require_node() {
  if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    echo "ERROR: node and npm are required to build the web app, and were not found on PATH."
    print_node_install
    exit 1
  fi

  local ver major
  ver="$(node -v 2>/dev/null || true)"
  ver="${ver#v}"
  major="${ver%%.*}"
  if ! [[ "$major" =~ ^[0-9]+$ ]]; then
    echo "ERROR: could not parse the node version: $(node -v 2>/dev/null || echo unknown)"
    print_node_install
    exit 1
  fi

  # Matches vite@6.4.6 engines: ^18.0.0 || ^20.0.0 || >=22.0.0
  if (( major < 18 )) || (( major == 19 )) || (( major == 21 )); then
    echo "ERROR: Node.js $(node -v) is too old or unsupported for the Vite web build."
    echo "Need Node.js 18.x, 20.x, or 22+. Node 19 and 21 are not supported."
    echo "Found: node $(node -v), npm $(npm -v 2>/dev/null || echo missing)."
    print_node_install
    exit 1
  fi

  echo "Using node $(node -v), npm $(npm -v)"
}

# Print the value of KEY from an env file. Does not source the file.
# Returns 1 when the key is absent. Empty values are printed as empty.
read_env_value() {
  local key="$1"
  local file="$2"
  local line value
  line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?${key}=" "$file" | tail -n 1 || true)"
  if [[ -z "$line" ]]; then
    return 1
  fi
  value="${line#*=}"
  value="${value%$'\r'}"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  if [[ ${#value} -ge 2 && "$value" == \"*\" ]]; then
    value="${value:1:$((${#value} - 2))}"
  elif [[ ${#value} -ge 2 && "$value" == \'*\' ]]; then
    value="${value:1:$((${#value} - 2))}"
  fi
  printf '%s' "$value"
}

deploy_web() {
  local supabase_url supabase_anon

  echo "=== Deploy web app ==="
  echo "Source:  $WEB_DIR"
  echo "Target:  $TARGET_DIR"

  require_node

  if [[ ! -f "$ENV_FILE" ]]; then
    echo "ERROR: app env file not found: $ENV_FILE"
    echo "The web build needs NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY in the app .env."
    exit 1
  fi

  supabase_url="$(read_env_value NEXT_PUBLIC_SUPABASE_URL "$ENV_FILE" || true)"
  supabase_anon="$(read_env_value NEXT_PUBLIC_SUPABASE_ANON_KEY "$ENV_FILE" || true)"
  if [[ -z "$supabase_url" || -z "$supabase_anon" ]]; then
    echo "ERROR: NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY must both be set in $ENV_FILE."
    echo "They are exported for the Vite build as VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY."
    echo "Values are not printed."
    exit 1
  fi

  export VITE_SUPABASE_URL="$supabase_url"
  export VITE_SUPABASE_ANON_KEY="$supabase_anon"
  # Same-origin /api. nginx proxies /api/ to FastAPI on 127.0.0.1:8000.
  export VITE_API_BASE_URL=""
  echo "Web env: VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY set from $ENV_FILE (values not printed)."
  echo "Web env: VITE_API_BASE_URL is empty (same-origin /api)."

  if [[ ! -f "$WEB_DIR/package-lock.json" ]]; then
    echo "ERROR: $WEB_DIR/package-lock.json not found. npm ci needs the lockfile."
    exit 1
  fi

  echo "Building web/ ..."
  (
    cd "$WEB_DIR"
    # devDependencies include vite and typescript. A production NODE_ENV would omit them.
    npm ci --include=dev
    npm run build
  )

  if [[ ! -f "$SRC_DIR/index.html" ]]; then
    echo "ERROR: web build output not found at: $SRC_DIR/index.html"
    exit 1
  fi

  echo "Creating target directory (if needed)..."
  sudo mkdir -p "$TARGET_DIR"

  echo "Syncing web files to $TARGET_DIR ..."
  sudo rsync -a --delete "$SRC_DIR"/ "$TARGET_DIR"/

  echo "Setting ownership and permissions for nginx user ($NGINX_USER)..."
  if id "$NGINX_USER" >/dev/null 2>&1; then
    sudo chown -R "$NGINX_USER:$NGINX_USER" "$TARGET_DIR"
  else
    echo "WARNING: user '$NGINX_USER' not found; skipping chown."
  fi

  sudo find "$TARGET_DIR" -type d -exec chmod 755 {} \;
  sudo find "$TARGET_DIR" -type f -exec chmod 644 {} \;

  echo "=== Web deploy complete ==="
  echo "Deployed files:"
  sudo find "$TARGET_DIR" -maxdepth 2 -type f -print | sed 's/^/  /'
  echo
  echo "SPA files are in $TARGET_DIR. Reload nginx after sync-nginx-config.sh so app routes are served."
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  deploy_web
fi
