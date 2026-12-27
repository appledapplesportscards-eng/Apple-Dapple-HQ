"""Private Telegram owner pairing, no automatic outbound messages."""
import time,json,secrets,re,threading,subprocess,urllib.request, pathlib
from core import ROOT
from local_settings import status,read,save
from tls_context import verified_context
PAIR=None;LOCK=threading.Lock();BRIDGE=None
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**k):return None
def api(token,method,fields):
 if method not in ('getMe','getUpdates','getWebhookInfo'):raise ValueError('Pairing is read-only.')
 if not re.fullmatch(r'\d+:[A-Za-z0-9_-]+',token):raise ValueError('Invalid Telegram bot token.')
 req=urllib.request.Request('https://api.telegram.org/bot'+token+'/'+method,data=json.dumps(fields).encode(),headers={'Content-Type':'application/json'})
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=verified_context()))
 try:
  with op.open(req,timeout=12) as r:d=json.load(r)
 except Exception:raise ValueError('Telegram could not verify the bot token. No message was sent.')
 if not d.get('ok'):raise ValueError('Telegram returned an API error. No message sent.')
 return d.get('result')
def begin(p):
 global PAIR
 token=str(p.get('token','')).strip()
 me=api(token,'getMe',{})
 webhook=api(token,'getWebhookInfo',{})
 if webhook.get('url'):raise ValueError('This bot has an existing webhook. Use a dedicated new bot; no changes made.')
 code=secrets.token_hex(5).upper()
 with LOCK:PAIR={'token':token,'code':code,'username':me.get('username'),'expires':time.time()+600}
 return {'username':me.get('username'),'command':'/start '+code,'status':'Open this bot privately and send the pairing command yourself. Then click Check pairing. No messages sent by Apple Dapple.'}
def check():
 global PAIR
 with LOCK:
  p=PAIR
  if not p or time.time()>p['expires']:raise ValueError('Pairing code expired. Start again.')
  updates=api(p['token'],'getUpdates',{'timeout':0,'allowed_updates':['message'],'limit':100})
  for row in updates:
   msg=row.get('message',{});who=msg.get('from',{}).get('id');chat=msg.get('chat',{})
   if msg.get('text','').strip()=='/start '+p['code'] and isinstance(who,int) and chat.get('type')=='private' and chat.get('id')==who:
    save({'TELEGRAM_BOT_TOKEN':p['token'],'TELEGRAM_ALLOWED_USER_ID':str(who)})
    PAIR=None
    return {'paired':True,'status':'Paired to you only. Bridge stays off until you click Start.'}
 return {'paired':False,'status':'Pairing command not received yet. Send the code privately to your own bot, then check again.'}
def start_bridge():
 global BRIDGE
 d=read()
 if not d.get('TELEGRAM_BOT_TOKEN') or not d.get('TELEGRAM_ALLOWED_USER_ID','').isdigit():raise ValueError('Pair the bot first.')
 with LOCK:
  if BRIDGE and BRIDGE.poll() is None:return {'status':'Bridge already running.'}
  with open(ROOT/'logs/telegram-bridge.log','ab') as log:
   BRIDGE=subprocess.Popen(['/Library/Frameworks/Python.framework/Versions/3.15/bin/python3',str(ROOT/'orchestrator/phone_bridge.py')],stdout=log,stderr=log,start_new_session=True)
  return {'status':'Started private owner-only bridge. Send it a message to receive a local AI draft. No contact with anyone else.'}
def stop_bridge():
 global BRIDGE
 with LOCK:
  if BRIDGE and BRIDGE.poll() is None:BRIDGE.terminate()
  BRIDGE=None
 return {'status':'Bridge stopped.'}
