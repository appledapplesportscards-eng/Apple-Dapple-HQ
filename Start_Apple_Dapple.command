#!/bin/zsh
set -eu
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
mkdir -p logs
PYTHON="$(command -v python3)"
if /usr/bin/curl -fsS --max-time 2 http://127.0.0.1:8766/health >/dev/null; then
  echo "A local service already responds on port 8766; verify it before use."
else
  nohup "$PYTHON" "$ROOT/orchestrator/server.py" >>"$ROOT/logs/server.log" 2>&1 </dev/null &
  for i in {1..15}; do /usr/bin/curl -fsS --max-time 2 http://127.0.0.1:8766/health >/dev/null && break; sleep 1; done
fi
/usr/bin/curl -fsS --max-time 3 http://127.0.0.1:8766/health >/dev/null
open 'http://127.0.0.1:8766/'
