#!/bin/bash
# Safe, idempotent local-only setup. No rm/pkill/bootout, no external installs.
set -euo pipefail
ROOT="$HOME/AI_Business_Stack"
cd "$ROOT"
mkdir -p logs obs_assets/overlays obs_assets/thumbnails custom_face/renders campaigns
if ! /usr/local/bin/ollama list | grep -q '^apple-dapple:'; then
  /usr/local/bin/ollama create apple-dapple -f "$ROOT/Modelfile"
fi
chmod 700 "$ROOT/Start_Apple_Dapple.command"
if [ ! -e "$HOME/Desktop/Start_Apple_Dapple.command" ]; then
  ln -s "$ROOT/Start_Apple_Dapple.command" "$HOME/Desktop/Start_Apple_Dapple.command"
fi
exec "$ROOT/Start_Apple_Dapple.command"
