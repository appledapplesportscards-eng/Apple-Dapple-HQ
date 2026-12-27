#!/bin/zsh
set -eu
cd "$HOME/AI_Business_Stack"
exec /Library/Frameworks/Python.framework/Versions/3.15/bin/python3 orchestrator/phone_bridge.py
