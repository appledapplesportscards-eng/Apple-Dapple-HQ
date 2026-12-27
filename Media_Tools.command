#!/bin/zsh
set -eu
R="$HOME/AI_Business_Stack"
cd "$R"
echo "Apple Dapple media tools (local only)"
echo "1 = Whatnot thumbnail (portrait)"
echo "2 = Vertical clip from local video"
echo "3 = Apply existing preview overlay to OBS (confirmation)"
read 'choice?Choose 1–3: '
case "$choice" in
1) read 'title?Title: '; "$R/media-venv/bin/python" orchestrator/media_tools.py thumbnail --title "$title";;
2) read 'source?Video file path: '; read 'start?Start seconds: '; read 'duration?Duration seconds: '; "$R/media-venv/bin/python" orchestrator/media_tools.py clip --source "$source" --start "$start" --duration "$duration";;
3) read 'name?Existing OBS Browser source name: '; read 'confirmation?Type APPLY OVERLAY to confirm: '; "$R/media-venv/bin/python" orchestrator/media_tools.py obs-apply --source "$name" --confirm "$confirmation";;
*) echo "No action";;
esac
