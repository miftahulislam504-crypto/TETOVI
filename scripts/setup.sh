#!/usr/bin/env bash
# One-time setup of a fresh Codespace or an Ubuntu/Debian machine: FFmpeg, Python packages, web packages,
# the two settings files. Safe to run again. A Codespace runs it by itself when it is created
# (.devcontainer/devcontainer.json); run it by hand if FFmpeg or a package goes missing.
#
#   INSTALL_PIPER=1 bash scripts/setup.sh    also installs the Piper voice engine (optional, for the voice bake-off)
#   INSTALL_OLLAMA=1 bash scripts/setup.sh   also installs Ollama, the local language model server (optional)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
say() { printf '\n==> %s\n' "$*"; }

SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo"; fi

say "FFmpeg (with libx264, librsvg and libass)"
if command -v ffmpeg >/dev/null 2>&1; then
  echo "already installed: $(ffmpeg -version | head -n 1)"
else
  $SUDO apt-get update -y
  $SUDO apt-get install -y --no-install-recommends ffmpeg
fi

say "Python packages"
pip_install() { python3 -m pip install --quiet "$@"; }
# A system Python marked "externally managed" refuses packages unless it is told to continue; a venv or a Codespace does not.
pip_install -r apps/api/requirements-dev.txt || pip_install --break-system-packages -r apps/api/requirements-dev.txt
if [ "${INSTALL_PIPER:-0}" = "1" ]; then
  pip_install piper-tts || pip_install --break-system-packages piper-tts
fi

if [ "${INSTALL_OLLAMA:-0}" = "1" ]; then
  say "Ollama"
  if command -v ollama >/dev/null 2>&1; then
    echo "already installed: $(ollama --version 2>&1 | head -n 1)"
  else
    curl -fsSL https://ollama.com/install.sh | sh
  fi
  echo "Start it with: ollama serve   then, in another terminal: ollama pull \$(grep ^OLLAMA_MODEL apps/api/.env | cut -d= -f2)"
fi

say "Web packages"
(cd apps/web && npm ci --no-audit --no-fund)

say "Settings files"
[ -f apps/api/.env ] || cp .env.example apps/api/.env
[ -f apps/web/.env.local ] || cp apps/web/.env.example apps/web/.env.local

# Replace KEY=value in a file, or add it.
set_var() {
  if grep -q "^$2=" "$1"; then sed -i "s|^$2=.*|$2=$3|" "$1"; else printf '%s=%s\n' "$2" "$3" >> "$1"; fi
}

# In a Codespace the browser reaches the API and the web app through forwarded addresses built from the codespace's name,
# so the web app must call the API there, and the API must let that web address in (CORS).
if [ -n "${CODESPACE_NAME:-}" ]; then
  domain="${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
  api_url="https://${CODESPACE_NAME}-8000.${domain}"
  web_url="https://${CODESPACE_NAME}-3000.${domain}"
  set_var apps/web/.env.local NEXT_PUBLIC_API_URL "$api_url"
  set_var apps/api/.env CORS_ORIGINS "http://localhost:3000,http://127.0.0.1:3000,${web_url}"
  echo "Codespace: web app calls ${api_url}"
fi

say "System check"
python3 scripts/doctor.py || true
echo
echo "Next: docs/codespaces.md says how to start the API and the web app."
