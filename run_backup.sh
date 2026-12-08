#!/usr/bin/env bash
# Laptop backup server: one worker, its own SQLite file, optional Cloudflare Quick Tunnel.
#   ./run_backup.sh               local only, http://127.0.0.1:8010
#   PORT=8193 ./run_backup.sh     another port
#   ./run_backup.sh --tunnel      also runs cloudflared (publishes this machine; only on purpose)
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8010}"
TUNNEL=0
for arg in "$@"; do
  case "$arg" in
    --tunnel) TUNNEL=1 ;;
    *) echo "Unknown option: $arg (only --tunnel is supported)" >&2; exit 2 ;;
  esac
done

PY=".venv/bin/python"
[ -x "$PY" ] || PY="python3"

if "$PY" - "$PORT" <<'PYEOF'
import socket, sys
s = socket.socket()
s.settimeout(0.5)
busy = s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0
sys.exit(0 if busy else 1)
PYEOF
then
  echo "Port $PORT is already in use. Stop that server first, or pick another: PORT=8012 ./run_backup.sh" >&2
  exit 1
fi

if [ "$TUNNEL" = 1 ] && ! command -v cloudflared >/dev/null 2>&1; then
  echo "cloudflared isn't installed. Install it (brew install cloudflared) or run without --tunnel." >&2
  exit 1
fi

mkdir -p storage/backup
export COX_STORAGE="$PWD/storage/backup"
export COX_DATABASE_URL="sqlite:///$PWD/storage/backup/state.db"

# The tunnel serves https, so the cookie must be Secure and the proxy's headers trusted.
[ "$TUNNEL" = 1 ] && export COX_HTTPS=1
"$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --workers 1 --proxy-headers &
SERVER=$!
TUNNEL_PID=""
cleanup() {
  [ -n "$TUNNEL_PID" ] && kill "$TUNNEL_PID" 2>/dev/null || true
  kill "$SERVER" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Backup server starting: http://127.0.0.1:$PORT/app/  (state in storage/backup/state.db)"
if [ "$TUNNEL" = 1 ]; then
  echo "Starting the tunnel. The public link appears below (https://....trycloudflare.com)."
  cloudflared tunnel --url "http://localhost:$PORT" &
  TUNNEL_PID=$!
fi
wait "$SERVER"
