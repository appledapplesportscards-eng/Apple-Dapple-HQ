"""Isolated Pipecat script preview. Never connects to telephony."""
from pipecat.frames.frames import TextFrame
import json,sys
text=sys.stdin.read().strip()
if not text or len(text)>1200:raise SystemExit('Enter 1–1200 characters.')
frame=TextFrame(text=text)
print('RESULT:'+json.dumps({'text':frame.text,'status':'Pipecat local text frame; no call placed or connected.'}))
