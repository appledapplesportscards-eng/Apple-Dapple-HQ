#!/bin/zsh
set -eu
R="$HOME/AI_Business_Stack"
if ! /usr/bin/curl -fsS --max-time 2 http://127.0.0.1:8188/system_stats >/dev/null 2>&1; then
  cd "$R/repos/Comfy-Org--ComfyUI"
  nohup "$R/comfy-venv/bin/python" main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch --lowvram >"$R/logs/comfy-server.log" 2>&1 </dev/null &
  for i in {1..45}; do
    /usr/bin/curl -fsS --max-time 2 http://127.0.0.1:8188/system_stats >/dev/null 2>&1 && break
    sleep 1
  done
fi
/usr/bin/curl -fsS --max-time 3 http://127.0.0.1:8188/system_stats >/dev/null
open 'http://127.0.0.1:8188/'
