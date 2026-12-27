"""Private Apple Enterprises HQ controls. Only explicit commands invoke actions."""
import pathlib, json, urllib.request, urllib.parse, time, os
from core import ROOT, route
from tls_context import verified_context
def config():
    d={}
    p=ROOT/'.env'
    if p.is_file():
        for line in p.read_text().splitlines():
            if not line.strip() or line.lstrip().startswith('#') or '=' not in line:continue
            k,v=line.split('=',1); d[k.strip()]=v.strip().strip('"').strip("'")
    return d

import base64, fcntl, re, secrets, urllib.error
from core import APPS, ROLES, campaign

HOME='🏠 Home'
CANCEL='✖ Cancel'
MENU=[['🤖 Specialists','📊 HQ status'],['🎨 Studio','💼 Business'],['💻 Mac apps','🎛 OBS'],['✨ Effects','📈 Markets'],['❓ Help',CANCEL]]
LINKS=dict(zip(sum(MENU,[]),'/agents /status /studio /business /apps /obs /effects /markets /help /cancel'.split()))
LINKS[HOME]='/menu'
WELCOME='🍎 Apple Enterprises HQ\n\nType a request for automatic routing or tap 🤖 Specialists to choose who answers.\n\nSend a card photo to identify it or a short voice note to transcribe it.'
TEAMS=dict(zip(['🖥 Computer','🌐 Web','☎️ Calls','🃏 Cards','🎬 Video & OBS','📉 Analytics','🎁 Products','🛍 Shopify','📊 Finance','📄 Documents','🔎 Review'],ROLES))
TOOLS={'🖼 Image':'/image A red apple on a white table','🎙 Voice':'/voice Welcome to the show','🎞 Thumbnail':'/thumbnail Friday card show','🎭 Avatar':'/avatar Welcome back','📐 Overlay':'/overlay Card night | Live now','📞 Script':'/call Write a greeting for a new customer','💰 Profit':'/profit 20 50 13 4 0.30\n\nOrder: cost, sale price, fee %, shipping, fixed fee','🌐 Website':'/site Pine | Local service | Home repairs | Painting, repairs','🔍 Audit':'/audit https://example.com','📚 Research':'/research https://example.com'}
def rows(keys):
    return [keys[i:i+2] for i in range(0,len(keys),2)]+[[HOME,CANCEL]]
def screen(remote,text):
    text=LINKS.get(text,text)
    role=getattr(remote,'selected',None)
    remote.selected=None
    if not text.startswith('/confirm '):remote.pending=None
    if text in ('/start','/menu'):
        remote.pending=None
        return WELCOME,MENU
    if text=='/agents':
        return '🤖 Specialists\n\nChoose a team, then a specialist for your next message.',rows(list(TEAMS))
    if text in TEAMS:
        names=ROLES[TEAMS[text]]
        return TEAMS[text]+'\n\nChoose who should answer.',[['👤 '+n] for n in names]+[['🤖 Specialists',HOME]]
    if text.startswith('👤 ') and any(text[2:] in v for v in ROLES.values()):
        remote.selected=text[2:]
        return text[2:]+'\n\nType your task now. After one answer, HQ returns to automatic routing.',[['🤖 Specialists',HOME],[CANCEL]]
    if text in ('/studio','/business'):
        studio=text=='/studio'
        keys=list(TOOLS)[:6] if studio else list(TOOLS)[6:]+['📥 Sheet','📈 Markets']
        return ('🎨 Creative studio' if studio else '💼 Business tools')+'\n\nTap a tool for an example. Sheet downloads a template.' if not studio else '🎨 Creative studio\n\nTap a tool for an editable example.',rows(keys+['📋 All commands'])
    if text=='📋 All commands':return GUIDE['studio']+'\n\n'+GUIDE['business'],MENU
    if text in TOOLS:return 'Copy and edit this example, then send it.\n\n'+TOOLS[text],[[HOME,'🎨 Studio','💼 Business']]
    if text=='📥 Sheet':text='/sheet'
    if role and not text.startswith('/'):return remote.chat(text,role),MENU
    result=remote.command(text)
    if text in ('/apps','/effects'):
        apps=text=='/apps'
        keys=[s for s in result.splitlines() if s.startswith('/open ' if apps else '/fx ')]
        return ('💻 Tap to launch an app on your Mac.' if apps else '✨ Choose an effect, then confirm to play it.\n/fxsetup · Install sources\n/clear · Clear effects'),rows(keys)
    if remote.pending and '/confirm ' in str(result):return result,[['/confirm '+remote.pending[0],CANCEL]]
    return result,MENU
GUIDE = {
'help':"""Apple Enterprises HQ • Private remote
Tap a button below or send a command.
/status — check HQ and the AI model
/apps — launch Mac apps
/agents — choose a specialist
/studio — make images, audio and media
/business — spreadsheets, sales and websites
/obs — scenes and broadcast status
/effects — OBS soundboard
/markets — public market data
/cancel — discard a pending action

Send a photo for card identification or a short voice note for transcription. Plain text goes to the draft assistant. Sending email, publishing, power, settings and money actions stay on the Mac.""",
'studio':"""Creative studio
/image prompt
/thumbnail title
/avatar short script
/voice text
/call phone script
/product product name
/overlay title | subtitle
Send a card photo or a voice note up to 20 seconds.""",
'business':"""Business tools
/profit buy sale fee% shipping fixed
Example  /profit 20 50 13 4 0.30
/sheet — download a template, or attach CSV or XLSX for a report
/site name | tagline | description | service, service
/audit https://example.com
/research https://example.com
/campaign subject | body | email address (preview only)
/listing JSON — HQ eBay, Shopify or Whatnot draft data
/markets optional series ticker
/market exact ticker
/paper CSV with probability,outcome columns""",
}
EXTRA={'comfy':'open_comfy','photocraft':'open-photocraft','paperclip':'start-paperclip','ghidra':'open-ghidra'}
def request(url,data=None,headers=None,limit=16000000,timeout=380):
    headers=dict(headers or {})
    if isinstance(data,dict):
        headers['Content-Type']='application/json'
        data=json.dumps(data).encode()
    class Fixed(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args): return None
    handlers=[urllib.request.ProxyHandler({}),Fixed()]
    if url.startswith('https:'):
        handlers.append(urllib.request.HTTPSHandler(context=verified_context()))
    with urllib.request.build_opener(*handlers).open(urllib.request.Request(url,data,headers),timeout=timeout) as r:
        raw=r.read(limit+1)
        if len(raw)>limit: raise ValueError('File too large')
        return raw

def local(path,body=None,binary=False):
    for attempt in range(4):
        try:
            raw=request('http://127.0.0.1:8766/'+path,body,{'X-Local-Token':(ROOT/'.local-token').read_text().strip()})
            break
        except urllib.error.HTTPError as e:
            if e.code!=409 or attempt==3 or path not in ('api/chat','api/vision','api/prompt-image'):raise
            e.close()
            time.sleep(2**attempt)
    return raw if binary else json.loads(raw)

def pretty(d):
    if isinstance(d,dict):
        return '\n'.join(str(k).replace('_',' ').capitalize()+' · '+(json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else str(v)) for k,v in d.items() if k not in ('token','file','path','preview_id','event_id'))
    return str(d)

def owner_message(update,owner,now):
    m=update.get('message',{})
    chat=m.get('chat',{})
    if (chat.get('type')=='private' and chat.get('id')==owner==m.get('from',{}).get('id')
        and not m.get('from',{}).get('is_bot') and not m.get('forward_origin')
        and not m.get('via_bot') and not m.get('sender_chat') and 0<=now-m.get('date',0)<=180):
        return m

class Remote:
    pending=None
    def confirm(self,text,action):
        code=secrets.token_hex(3)
        self.pending=(code,time.monotonic()+90,action)
        return text+'? Send /confirm '+code+' within 90 seconds or /cancel.'
    def command(self,text):
        fields=text.strip().split(None,1)
        cmd=fields[0].lower() if fields else ''
        arg=fields[1].strip() if len(fields)>1 else ''
        if not cmd.startswith('/'):
            return self.chat(text)
        c=cmd[1:]
        if c in ('start','menu'): c='help'
        if c in GUIDE:return GUIDE[c]
        if c=='cancel':
            self.pending=None
            return 'Pending action cleared.'
        if c=='confirm':
            item,self.pending=self.pending,None
            if not item or time.monotonic()>item[1] or not secrets.compare_digest(item[0],arg):
                return 'No matching active request. Repeat the original command.'
            return pretty(item[2]())
        if c=='status':
            d=local('api/status')
            return f"🟢 HQ online\nAI model: {'ready' if d['brain'] else 'unavailable'}\n{d['agents']} specialists • {sum(d['apps'].values())} installed apps\n🔒 Private chat"
        if c=='apps':
            return 'Open on your Mac\n'+'\n'.join('/open '+k for k,v in APPS.items() if pathlib.Path(v).exists())+'\n'+'\n'.join('/open '+k for k in EXTRA)
        if c=='open':
            name=arg.lower()
            if name in EXTRA:return pretty(local('api/'+EXTRA[name],{}))
            if name in APPS:return pretty(local('api/open',{'app':name}))
            return 'Choose an installed app from /apps, e.g. /open obs'
        if c=='agents':
            return '/ask specialist | task\n\n'+'\n\n'.join(k+'\n'+', '.join(v) for k,v in ROLES.items())
        if c=='ask':
            role,_,task=arg.partition('|')
            r=next((n for group in ROLES.values() for n in group if n.lower()==role.strip().lower()),None)
            if not r or not task.strip():return 'Use /ask specialist | task with a name from /agents.'
            return self.chat(task.strip(),r)
        if c=='effects':
            return 'OBS effects • plays on the current scene after confirmation\n'+'\n'.join('/fx '+k for k in local('api/effects-manifest'))+'\n/fxsetup — install sources\n/clear — clear FX'
        if c in ('fx','fxsetup','clear','obs'):
            p={'operation':{'fx':'trigger','fxsetup':'setup','clear':'clear','obs':'status'}[c]}
            if c=='fx':
                if arg not in local('api/effects-manifest'):return 'Select an effect from /effects.'
                p.update(effect=arg,confirm='PLAY EFFECT')
            action=lambda:local('api/stream-fx',p)
            if c=='obs':
                try:return pretty(action())
                except urllib.error.HTTPError as e:
                    if e.code!=400:raise
                    return 'OBS is unreachable. Send /open obs, wait for the app to open, then send /obs. If it is already running, check its authenticated WebSocket connection.'
            return self.confirm('OBS • '+p['operation']+' '+arg,action)
        if c=='streamdeck':
            d=local('api/streamdeck-status',{})
            if not d.get('connected'):return 'Stream Deck integration offline. No control tools detected. Check the Elgato app and its MCP connection on your Mac.'
            return pretty(d)
        if c=='markets':return pretty(local('api/live_markets',{'series_ticker':arg,'limit':5}))
        if c=='sheet':return self.sheet({'operation':'template'} if not arg else {'csv':arg})
        if not arg:return GUIDE.get('help') if not c else 'Include details. See /help, /studio or /business.'
        parts=[x.strip() for x in arg.split('|')]
        if c=='profit':
            nums=arg.replace('%','').split()
            if not 2<=len(nums)<=5:return 'Example: /profit 20 50 13 4 0.30'
            return pretty(local('api/margin',dict(zip(('buy','sale','fee','ship','fixed'),nums))))
        if c=='overlay':
            return self.confirm('Replace the Mac overlay preview with '+arg[:260],lambda:local('api/overlay',{'title':parts[0],'subtext':parts[1] if len(parts)>1 else ''}))
        if c=='campaign':
            subject,body,email=parts
            if not re.fullmatch(r'[^,\s@]+@[^,\s@]+',email):return 'Enter one email address.'
            return pretty(campaign(dict(subject=subject,body=body,csv='email\n'+email)))
        if c=='site':
            name,tagline,description,services=parts
            d=local('api/website-build',dict(name=name,tagline=tagline,description=description,services=[s.strip() for s in services.split(',')]))
            return self.asset('website-preview/'+d['preview_id']+'.html','site.html',d['status'])
        if c=='product':
            d=local('api/digital-product',{'name':arg})
            return self.asset(d['download_url'].lstrip('/'),'product.zip',d['status'])
        if c=='image':
            d=local('api/prompt-image',{'prompt':arg})
            return self.asset(d['url'].lstrip('/'),'image.png','Image generated in HQ.')
        if c=='voice':return ('voice.wav',local('api/voice',{'text':arg},True),'Voice preview')
        if c in ('thumbnail','avatar'):
            p={'operation':'thumbnail','title':arg} if c=='thumbnail' else {'operation':'avatar-preview','script':arg}
            path=pathlib.Path(local('api/media',p)['result']).resolve()
            rel=str(path.relative_to(ROOT))
            if not re.fullmatch(r'obs_assets/thumbnails/whatnot-\d+\.png|custom_face/renders/voice_portrait_preview\.mp4',rel):raise ValueError()
            if path.stat().st_size>16000000:return 'Saved on Mac • '+rel
            return (path.name,path.read_bytes(),'HQ media preview')
        if c=='listing':
            data=json.loads(arg)
            if not isinstance(data,dict):raise ValueError()
            return ('draft.json',json.dumps(local('api/marketplace-draft',data),indent=2).encode(),'Draft only • review before publishing')
        if c=='market':return pretty(local('api/live_markets',{'mode':'market','ticker':arg}))
        if c in ('audit','research','paper','call'):
            path,key={'audit':('website-audit','url'),'research':('research','url'),'paper':('paper','csv'),'call':('call_preview','script')}[c]
            return pretty(local('api/'+path,{key:arg}))
        return 'Unknown command. See /help.'
    def asset(self,path,name,note):
        if not re.fullmatch(r'website-preview/[a-f0-9]{32}\.html|digital-products/[a-f0-9]{32}/bundle\.zip|prompt-images/reywick_prompt_[a-f0-9]{32}\.png',path):raise ValueError()
        return (name,local(path,binary=True),note)
    def sheet(self,p):
        d=local('api/spreadsheet',p)
        return ('hq.xlsx',base64.b64decode(d['xlsx']),pretty(d.get('summary',{})) or 'HQ spreadsheet template')
    def chat(self,text,role='auto'):
        d=local('api/chat',{'role':role,'task':text})
        return d['specialist']+'\n'+d['draft']+'\n\nQA • '+d['qa']

def api(token,method,fields,headers=None):
    result=json.loads(request('https://api.telegram.org/bot'+token+'/'+method,fields,headers,timeout=45))
    if not result.get('ok'):raise RuntimeError()
    return result['result']

def attachment(m,token,remote):
    if 'photo' in m:
        options=[f for f in m['photo'] if f.get('file_size',0)<=620000]
        f=max(options,key=lambda a:a['width'])
        kind='photo'
    elif 'voice' in m:
        f=m['voice']
        if f.get('duration',0)>20:return 'Please record up to 20 seconds.'
        kind='voice'
    else:
        f=m.get('document',{})
        kind=f.get('file_name','').lower().split('.')[-1]
        if kind not in ('csv','xlsx'):return 'Send text, a photo, a short voice note, CSV or XLSX.'
    if f.get('file_size',0)>620000:return 'Please send a file under 600 KB.'
    path=api(token,'getFile',{'file_id':f['file_id']})['file_path']
    if not re.fullmatch(r'[\w/-]+\.\w+',path):raise ValueError()
    raw=request('https://api.telegram.org/file/bot'+token+'/'+path,limit=620000,timeout=35)
    encoded=base64.b64encode(raw).decode()
    if kind=='photo':return pretty(local('api/vision',{'image':encoded}))
    if kind=='voice':return local('api/transcribe',{'audio':encoded})['text'].strip() or 'No speech detected. Record a short voice note and try again.'
    return remote.sheet({kind:raw.decode('utf-8-sig') if kind=='csv' else encoded})

def reply(token,owner,result,keyboard=None):
    if isinstance(result,tuple):
        name,raw,note=result
        b=secrets.token_hex(16)
        data=''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k,v in [('chat_id',owner),('caption',note[:800])])
        if keyboard:
            markup=json.dumps(dict(keyboard=keyboard,resize_keyboard=True,is_persistent=True))
            data+=f'--{b}\r\nContent-Disposition: form-data; name="reply_markup"\r\n\r\n{markup}\r\n'
        data+=f'--{b}\r\nContent-Disposition: form-data; name="document"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
        api(token,'sendDocument',data.encode()+raw+f'\r\n--{b}--\r\n'.encode(),{'Content-Type':'multipart/form-data; boundary='+b})
        return
    if len(result)>7000:return reply(token,owner,('report.txt',result.encode(),'Full HQ report'),keyboard)
    for i in range(0,len(result),3400):
        body=dict(chat_id=owner,text=result[i:i+3400],disable_web_page_preview=True)
        if keyboard:body['reply_markup']=dict(keyboard=keyboard,resize_keyboard=True,is_persistent=True)
        api(token,'sendMessage',body)

def problem(text,e):
    cmd=text.split()[0].lower() if text else ''
    if getattr(e,'code',0)==409:return 'HQ is still working on another AI job. Try again when it finishes.'
    if isinstance(e,urllib.error.URLError) and not isinstance(e,urllib.error.HTTPError):return 'Connection failed. Check HQ and Telegram before repeating the request.'
    if isinstance(e,TimeoutError):return 'Request timed out. Check HQ before repeating it.'
    return {
        '/profit':'Use numbers only. Example: /profit 20 50 13 4 0.30',
        '/sheet':'Use a CSV with a header and at least one data row, or send /sheet for a blank template.',
        '/site':'Use /site name | tagline | description | service, service',
        '/campaign':'Use /campaign subject | message | name@example.com for a preview.',
        '/ask':'Check the specialist in /agents and the local model in /status.',
        '/market':'Check the market ticker and your internet connection.',
        '/image':'Check ComfyUI on the Mac. Image prompts must be 1–1000 characters.',
        '/audit':'Use a direct public HTTPS page that permits access.',
        '/research':'Use a direct public HTTPS URL without a query or login.',
        '/listing':'Check the draft JSON, marketplace type and required fields in HQ.',
        '/fx':'Check /obs and /effects before trying again.',
        '':'Use a photo, a voice note up to 20 seconds or a CSV/XLSX file under 600 KB.'
    }.get(cmd,'HQ could not finish this request. Check /status and the Mac before retrying an action.')

def run():
    lock=open(ROOT/'logs/telegram.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    cfg=config()
    token=cfg['TELEGRAM_BOT_TOKEN']
    owner=int(cfg['TELEGRAM_ALLOWED_USER_ID'])
    if owner<=0 or not re.fullmatch(r'\d+:[\w-]+',token):raise SystemExit('Check pairing')
    remote=Remote()
    cursor=ROOT/'logs'/('telegram-offset-'+token.split(':')[0])
    offset=int(cursor.read_text()) if cursor.exists() else 0
    scope={'type':'chat','chat_id':owner}
    commands=[dict(command=k,description=v) for k,v in dict(menu='Show the HQ keyboard',status='Check HQ and the AI model',apps='Launch Mac apps',agents='Choose a specialist',studio='Create media',business='Sales, spreadsheets and websites',obs='Check OBS and scenes',effects='Control OBS effects',markets='Read public markets',cancel='Cancel pending action',help='Command guide').items()]
    try:
        api(token,'setMyCommands',dict(scope=scope,commands=commands))
        if api(token,'getMyCommands',dict(scope=scope))==commands:print('Owner menu verified',flush=True)
    except Exception as e:print('Menu registration failed',type(e).__name__,flush=True)
    print('Remote started',flush=True)
    while True:
        try:
            updates=api(token,'getUpdates',dict(offset=offset,timeout=20,allowed_updates=['message']))
            for u in updates:
                offset=u['update_id']+1
                tmp=cursor.with_suffix('.tmp')
                tmp.write_text(str(offset))
                os.replace(tmp,cursor)
                m=owner_message(u,owner,time.time())
                if not m:continue
                text=m.get('text','').strip()
                if text.startswith('/start '):continue
                keyboard=MENU
                try:
                    if not text or text.split()[0].lower() in ('/image','/voice','/avatar','/site','/ask','/research') or (not text.startswith('/') and text not in LINKS and text not in TEAMS and text not in TOOLS):
                        try:api(token,'sendChatAction',dict(chat_id=owner,action='typing'))
                        except Exception:pass
                    if text:
                        result,keyboard=screen(remote,text)
                    else:
                        remote.selected=None
                        remote.pending=None
                        result=attachment(m,token,remote)
                    reply(token,owner,result,keyboard)
                except Exception as e:
                    print('Request error',type(e).__name__,getattr(e,'code',''),flush=True)
                    reply(token,owner,problem(text,e),MENU)
        except Exception as e:
            print('Polling error',type(e).__name__,getattr(e,'code',''),flush=True)
            time.sleep(6)

if __name__=='__main__':run()
