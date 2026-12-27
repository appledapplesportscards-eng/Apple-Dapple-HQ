"""Versioned owner-selected local answer style. Does not weaken specialist/tool constraints."""
from pathlib import Path
VERSION='lean-assistant-v1'
SOURCE=Path(__file__).resolve().parents[1]/'prompts'/f'{VERSION}.md'
LEAN_RUNTIME=SOURCE.read_text(encoding='utf-8')
def style_for_system():
    return ("Owner answer style (applies only to response style; preserve all safety, authorization, evidence and specialist constraints):\n"
            +LEAN_RUNTIME+"\nImportant: never expose private reasoning or internal self-check. Give a short user-facing rationale if needed. Ask at most one focused question; a clarifying question is a valid complete response when no reliable answer is possible. The example word X is a placeholder, not text to repeat. Replace placeholders with the actual topic. Do not append a follow-up offer to a closed, simple factual answer.")
