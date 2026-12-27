"""Local connection settings. No credential values returned to browser."""
from pathlib import Path
import re, os, tempfile, threading
from core import ROOT
FIELDS={'EMAIL_ADDRESS','EMAIL_APP_PASSWORD','REYWICK_EMAIL_ADDRESS','REYWICK_EMAIL_APP_PASSWORD','SPORTS_EMAIL_ADDRESS','SPORTS_EMAIL_APP_PASSWORD','OBS_PASSWORD','TELEGRAM_BOT_TOKEN','TELEGRAM_ALLOWED_USER_ID','GEMINI_API_KEY','ANTHROPIC_API_KEY','OPENAI_API_KEY','DEEPSEEK_API_KEY','VAPI_API_KEY','FIRECRAWL_API_KEY'}
lock=threading.Lock()
def read():
 p=ROOT/'.env';d={}
 if p.is_file():
  for line in p.read_text().splitlines():
   if line.strip() and not line.lstrip().startswith('#') and '=' in line:
    k,v=line.split('=',1);d[k.strip()]=v.strip()
 return d
def status():
 d=read()
 return {k:bool(d.get(k)) for k in sorted(FIELDS)}
def save(p):
 if not isinstance(p,dict):raise ValueError('Invalid settings')
 with lock:
  d=read()
  for k,v in p.items():
   if k not in FIELDS:raise ValueError('Unexpected setting')
   if not isinstance(v,str) or len(v)>500 or '\n' in v or '\r' in v or '\x00' in v:raise ValueError('Invalid setting format')
   v=v.strip()
   if not v:continue
   if k in ('EMAIL_ADDRESS','REYWICK_EMAIL_ADDRESS','SPORTS_EMAIL_ADDRESS') and not re.fullmatch(r'[A-Za-z0-9._%+-]+@gmail\.com',v,re.I):raise ValueError('Use your Gmail address.')
   if k in ('EMAIL_APP_PASSWORD','REYWICK_EMAIL_APP_PASSWORD','SPORTS_EMAIL_APP_PASSWORD'):
    v=v.replace(' ','')
    if not re.fullmatch(r'[A-Za-z0-9]{16}',v):raise ValueError('Gmail app password should contain 16 characters.')
   if k=='TELEGRAM_ALLOWED_USER_ID' and not v.isdigit():raise ValueError('Use your numeric Telegram user ID.')
   if k=='TELEGRAM_BOT_TOKEN' and not re.fullmatch(r'\d+:[A-Za-z0-9_-]+',v):raise ValueError('Invalid Telegram bot token format.')
   d[k]=v
  d['LOCAL_ONLY_MODE']='true';d['PAPER_TRADING_ONLY']='true';d['SMTP_HOST']='smtp.gmail.com';d['SMTP_PORT']='587';d['OBS_HOST']='localhost'
  fd,name=tempfile.mkstemp(prefix='.settings-',dir=ROOT)
  try:
   with os.fdopen(fd,'w') as f:
    os.fchmod(f.fileno(),0o600);f.write('\n'.join(k+'='+v for k,v in d.items())+'\n')
   os.replace(name,ROOT/'.env')
  finally:
   if os.path.exists(name):os.unlink(name)
 return status()
