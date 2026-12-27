"""Owner-reviewed Gmail delivery. No automatic email; each preview is single-use."""
import smtplib,ssl,re,time,secrets,threading
from email.message import EmailMessage
from core import campaign
from local_settings import read
from tls_context import verified_context
PENDING={};LOCK=threading.Lock()
def sender_for(business):
 if business not in ('reywick','sports'):raise ValueError('Choose a business sender.')
 conf=read();prefix='REYWICK' if business=='reywick' else 'SPORTS'
 addr=conf.get(prefix+'_EMAIL_ADDRESS','');pw=conf.get(prefix+'_EMAIL_APP_PASSWORD','')
 if business=='reywick' and not addr:addr=conf.get('EMAIL_ADDRESS','');pw=conf.get('EMAIL_APP_PASSWORD','')
 default='owner@example.invalid' if business=='reywick' else 'owner@example.invalid'
 return addr or default, pw if addr else ''
def prepare(data):
 p=campaign(data);business=data.get('business','reywick');sender,password=sender_for(business)
 p['from']=sender;p['business']=business;p['connected']=bool(password);p['send_eligible']=False
 if not 1<=p['count']<=20:return p
 for item in p['preview']:
  if not re.fullmatch(r'[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+',item['to']) or '\r' in item['subject'] or '\n' in item['subject']:
   raise ValueError('Invalid recipient address or subject.')
 if not password:
  p['status']='Preview only: connect this Gmail account in local settings. No emails sent.'
  return p
 key=secrets.token_urlsafe(24)
 with LOCK:
  now=time.time()
  for k,v in list(PENDING.items()):
   if now-v[0]>600:del PENDING[k]
  if len(PENDING)>=20:PENDING.pop(next(iter(PENDING)))
  PENDING[key]=(now,p['preview'],business,sender)
 p['campaign_id']=key;p['send_eligible']=True;p['confirmation_phrase']='SEND '+str(p['count'])+' APPROVED EMAIL'+('S' if p['count']!=1 else '')
 p['status']='Review the selected business sender and every displayed recipient and message. Only the owner may explicitly approve delivery. No message sent.'
 return p
def deliver(data):
 key=data.get('campaign_id','');phrase=data.get('confirm','')
 if not data.get('authorized_recipients'):raise ValueError('Confirm you are authorized to contact these recipients.')
 with LOCK:
  item=PENDING.get(key)
  if not item or time.time()-item[0]>600:raise ValueError('Preview expired; generate a fresh one.')
  rows=item[1];business=item[2];preview_sender=item[3];expected='SEND '+str(len(rows))+' APPROVED EMAIL'+('S' if len(rows)!=1 else '')
  if phrase!=expected:raise ValueError('Confirmation phrase does not match; no emails sent.')
  sender,password=sender_for(business)
  if sender!=preview_sender:raise ValueError('Sender changed; create a fresh preview.')
  if not sender or not password:raise ValueError('Configure Gmail in local settings. No email sent.')
  PENDING.pop(key)
 sent=0;error=None
 try:
  with smtplib.SMTP('smtp.gmail.com',587,timeout=20) as session:
   session.ehlo();session.starttls(context=verified_context());session.ehlo()
   session.login(sender,password)
   for row in rows:
    msg=EmailMessage();msg['From']=sender;msg['To']=row['to'];msg['Subject']=row['subject'];msg.set_content(row['body'])
    session.send_message(msg);sent+=1
 except Exception as e:error=type(e).__name__
 return {'sent':sent,'requested':len(rows),'status':'Owner-approved SMTP delivery result. No automatic retry.','error':error}
