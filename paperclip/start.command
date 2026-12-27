#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
export PAPERCLIP_DEPLOYMENT_MODE=local_trusted
exec ./node_modules/.bin/paperclipai run --bind loopback --data-dir "$PWD/state"
