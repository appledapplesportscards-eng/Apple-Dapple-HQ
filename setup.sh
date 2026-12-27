#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
export OLLAMA_HOST=127.0.0.1:11434
python3 -c 'import sys;sys.exit(0 if sys.version_info >= (3,13) else 1)' || { echo 'Install Python 3.13 or newer from python.org, then reopen Terminal.'; exit 1; }
command -v ollama >/dev/null || { echo 'Install Ollama and open it once, then reopen Terminal.'; exit 1; }
ollama list >/dev/null || { echo 'Open Ollama and try again.'; exit 1; }
if ! ollama show apple-dapple >/dev/null 2>&1; then
  ollama pull qwen3.5:2b
  ollama create apple-dapple -f Modelfile
else
  echo 'Keeping existing apple-dapple model.'
fi
python3 -B verify.py --chat
echo 'Ready. Keep this window open. Visit http://127.0.0.1:8766/ and press Control-C here to stop HQ.'
exec python3 -B orchestrator/server.py
