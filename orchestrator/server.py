from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json, os, pathlib, subprocess, tempfile, secrets, threading, hashlib, time, re
from core import ROOT, OLD, ROLES, TOOLS, APPS, local_api, route, margin, overlay, campaign, identify_image, paper_evaluate, transcribe
from local_settings import status as settings_status,save as save_settings
from email_delivery import prepare as prepare_email, deliver as send_email
HOST='127.0.0.1'; PORT=8766
TOKEN_FILE=ROOT/'.local-token'
if not TOKEN_FILE.exists():
    TOKEN_FILE.write_text(secrets.token_urlsafe(32));TOKEN_FILE.chmod(0o600)
TOKEN=TOKEN_FILE.read_text().strip()
MAX_BODY=1_000_000
LOCK=threading.Lock()
FX_LOCK=threading.Lock()
PODCAST_LOCK=threading.Lock()
LEGACY=ROOT/'legacy_jarvis/current/Jarvis Command Center'
ARCHIVE_CSP="default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'unsafe-inline'; media-src 'self' data: blob:; connect-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-modals allow-downloads"
from collections import deque
import shutil, fcntl
HQ_ROUTES=['/api/global-intelligence','/api/tutorial','/api/card-sourcing','/api/video-reel','/api/whatnot-import','/api/local-inspection','/api/improve-prompt','/api/podcast-short','/api/stream-ready','/api/call_preview', '/api/campaign', '/api/campaign_send', '/api/chat', '/api/digital-product', '/api/live_markets', '/api/margin', '/api/marketplace-draft', '/api/media', '/api/open', '/api/open-ghidra', '/api/open-photocraft', '/api/open_comfy', '/api/overlay', '/api/paper', '/api/power', '/api/prompt-image', '/api/research', '/api/spreadsheet', '/api/start-paperclip', '/api/stream-fx', '/api/streamdeck-status', '/api/transcribe', '/api/vision', '/api/voice', '/api/website-audit', '/api/website-build']
EVENTS=deque(maxlen=30)
EVENT_LOCK=threading.Lock()
def monitor():
    with EVENT_LOCK: events=[dict(e) for e in EVENTS]
    disk=shutil.disk_usage(ROOT)
    running=False
    try:
        with open(ROOT/'logs/telegram.lock','r') as f:
            try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: running=True
    except OSError: pass
    try:
        updated=max((f.stat().st_mtime for f in (ROOT/'logs').glob('telegram-offset-*')),default=None)
    except OSError: updated=None
    return dict(events=events,bridge=running,telegramUpdate=updated,load=os.getloadavg()[0],cores=os.cpu_count(),free=round(disk.free/1e9,1),total=round(disk.total/1e9,1))
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send(self,status,body,typ='application/json',csp=None):
        event=getattr(self,'event',None)
        if event is not None:
            with EVENT_LOCK:
                event['state']='Complete' if status<400 else 'Failed'
                if isinstance(body,dict) and body.get('specialist') in {r for group in ROLES.values() for r in group}:
                    event['name']=body['specialist']
                event['duration']=round(time.time()-event['at'],1)
            self.event=None
        if isinstance(body,dict):body=json.dumps(body).encode()
        if isinstance(body,str):body=body.encode()
        self.send_response(status);self.send_header('Content-Type',typ)
        self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',csp or "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; img-src 'self' blob: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers();self.wfile.write(body)
    def host_ok(self):return self.headers.get('Host') in ('127.0.0.1:8766','localhost:8766')
    def auth(self):
        return self.host_ok() and self.headers.get('Origin') in (None,'http://127.0.0.1:8766','http://localhost:8766') and secrets.compare_digest(self.headers.get('X-Local-Token',''),TOKEN)
    def do_GET(self):
        if not self.host_ok():return self.send(403,{'error':'Local host only'})
        if self.path=='/api/monitor':
            if not self.auth():return self.send(403,{'error':'Local only'})
            return self.send(200,monitor())
        if self.path=='/':return self.send(200,(ROOT/'dashboard.html').read_text().replace('__LOCAL_TOKEN__',TOKEN),'text/html; charset=utf-8')
        # PWA static assets (exact paths only)
        pwa_assets={'/manifest.webmanifest': ('manifest.webmanifest', 'application/manifest+json'), '/app-icon-180.png': ('app-icon-180.png', 'image/png'), '/app-icon-192.png': ('app-icon-192.png', 'image/png'), '/app-icon-512.png': ('app-icon-512.png', 'image/png')}
        if self.path in pwa_assets:
            name,typ=pwa_assets[self.path];f=ROOT/'pwa_assets'/name
            return self.send(200,f.read_bytes(),typ) if f.is_file() else self.send(404,{'error':'App asset unavailable'})
        # Exact private reference artwork routes; never included in share archive.
        artwork={'/private-card-desk-background.png': ('card-desk-background.png', 'image/png'), '/private-lab-background.jpeg': ('lab-background.jpeg', 'image/jpeg'), '/private-command-background.jpeg': ('command-background.jpeg', 'image/jpeg')}
        if self.path in artwork:
            name,typ=artwork[self.path];base=ROOT/'private_assets';f=base/name
            if base.is_symlink() or f.is_symlink() or not f.is_file() or not 0<f.stat().st_size<=4*1024**2:return self.send(404,{'error':'Private reference unavailable'})
            return self.send(200,f.read_bytes(),typ)
        pages={'/card-sourcing':'card_sourcing.html','/whatnot-import':'whatnot_import.html','/local-inspection':'local_inspection.html','/video-studio':'video_studio.html','/global-intelligence':'global_intelligence.html','/tutorial-studio':'tutorial_studio.html','/private-money':'private_money.html'}
        if self.path in pages:
            f=ROOT/pages[self.path]
            return self.send(200,f.read_text().replace('__LOCAL_TOKEN__',TOKEN),'text/html; charset=utf-8') if f.is_file() else self.send(404,{'error':'Local workspace not yet available'})
        match=re.fullmatch(r'/tutorial-output/([0-9a-f]{32})/(guide[.]pdf|guide[.]txt|tutorial[.]mp4|captions[.]srt|qa[.]json)',self.path)
        if match:
            if not self.auth():return self.send(403,{'error':'Local authorization required'})
            base=ROOT/'tutorial_projects';folder=base/match.group(1);f=folder/match.group(2);proof=folder/'qa.json'
            if any(p.is_symlink() for p in (base,folder,f,proof)) or not f.is_file() or not proof.is_file() or f.stat().st_size>150*1024**2:return self.send(404,{'error':'Verified tutorial output not available'})
            try:
                if not str(json.loads(proof.read_text()).get('verdict','')).startswith('PASS'):raise ValueError()
            except Exception:return self.send(404,{'error':'Verified tutorial output not available'})
            typ={'guide.pdf':'application/pdf','guide.txt':'text/plain; charset=utf-8','tutorial.mp4':'video/mp4','captions.srt':'text/plain; charset=utf-8','qa.json':'application/json'}[f.name]
            try:
                with f.open('rb') as src:
                    self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(f.stat().st_size));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.end_headers()
                    shutil.copyfileobj(src,self.wfile,1024*1024)
            except (BrokenPipeError,ConnectionResetError):pass
            return
        if self.path=='/api/video-status':
            if not self.auth():return self.send(403,{'error':'Local authorization required'})
            from video_studio import video_status
            return self.send(200,video_status())
        match=re.fullmatch(r'/reel-output/([0-9a-f]{32})/(final[.]mp4|captions[.]srt)',self.path)
        if match:
            if not self.auth():return self.send(403,{'error':'Local authorization required'})
            from video_studio import output_file
            try:f=output_file(*match.groups())
            except (ValueError,FileNotFoundError):return self.send(404,{'error':'Verified draft not available'})
            try:
                with f.open('rb') as source:
                    self.send_response(200);self.send_header('Content-Type','video/mp4' if f.suffix=='.mp4' else 'text/plain; charset=utf-8');self.send_header('Content-Length',str(f.stat().st_size));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Disposition','attachment; filename="'+f.name+'"');self.end_headers()
                    shutil.copyfileobj(source,self.wfile,1024*1024)
            except (BrokenPipeError,ConnectionResetError):pass
            return
        if self.path=='/podcast-studio':
            return self.send(200,(ROOT/'podcast_studio.html').read_text().replace('__LOCAL_TOKEN__',TOKEN),'text/html; charset=utf-8')
        match=re.fullmatch(r'/podcast-output/([0-9a-f]{32})/([a-z0-9.]+)',self.path)
        if match:
            if not self.auth():return self.send(403,{'error':'Local authorization required'})
            from local_prompt_podcast import project_file, FILES
            try:
                f=project_file(*match.groups())
            except ValueError:return self.send(404,{'error':'Output not found'})
            try:
                with f.open('rb') as source:
                    self.send_response(200);self.send_header('Content-Type',FILES[f.name]);self.send_header('Content-Length',str(f.stat().st_size));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Disposition','attachment; filename="'+f.name+'"');self.end_headers()
                    shutil.copyfileobj(source,self.wfile,1024*1024)
            except (BrokenPipeError,ConnectionResetError):pass
            return
        if self.path=='/setup-checklist':return self.send(200,(ROOT/'setup_checklist.html').read_bytes(),'text/html; charset=utf-8')
        if self.path=='/business-operations':return self.send(200,(ROOT/'business_operations.html').read_text().replace('__LOCAL_TOKEN__',TOKEN),'text/html; charset=utf-8')
        match=re.fullmatch(r'/website-preview/([0-9a-f]{32})[.]html',self.path)
        if match:
            f=ROOT/'website_previews'/(match.group(1)+'.html')
            return self.send(200,f.read_bytes(),'text/html; charset=utf-8') if f.is_file() else self.send(404,{'error':'Preview not found'})
        match=re.fullmatch(r'/digital-products/([0-9a-f]{32})/(bundle[.]zip|preview[.]png|listing[.]json)',self.path)
        if match:
            from digital_products import product_file
            try:
                file=product_file(*match.groups())
                file=pathlib.Path(file)
                typ={'bundle.zip':'application/zip','preview.png':'image/png','listing.json':'application/json'}[match.group(2)]
                return self.send(200,file.read_bytes(),typ)
            except (ValueError,FileNotFoundError):return self.send(404,{'error':'Digital product not found'})
        match=re.fullmatch(r'/prompt-images/(reywick_prompt_[0-9a-f]{32}[.]png)',self.path)
        if match:
            if not self.auth():return self.send(403,{'error':'Local confirmation required'})
            f=ROOT/'prompt_images'/match.group(1)
            if not f.is_file() or f.is_symlink() or f.stat().st_size>12*1024*1024:return self.send(404,{'error':'Local image not found'})
            data=f.read_bytes()
            if data[:8]!=b'\x89PNG\r\n\x1a\n':return self.send(404,{'error':'Invalid image'})
            return self.send(200,data,'image/png')
        if self.path=='/api/local-creative-status':
            if not self.auth():return self.send(403,{'error':'Local confirmation required'})
            from prompt_image import local_image_status
            import urllib.request
            try:
                op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with op.open('http://127.0.0.1:3100',timeout=2) as r:paperclip=r.status==200
            except Exception:paperclip=False
            return self.send(200,{'image':local_image_status(),'photocraft':(ROOT/'apps/PhotoCraft.app').is_dir(),'photocraft_cli':(ROOT/'bin/photocraft-cli').is_file(),'paperclip':paperclip,'paperclip_agents':'Not configured'})
        if self.path=='/stream-fx':return self.send(200,(ROOT/'stream_fx.html').read_text().replace('__LOCAL_TOKEN__',TOKEN),'text/html; charset=utf-8')
        if self.path=='/stream-fx-overlay':return self.send(200,(ROOT/'stream_fx_overlay.html').read_bytes(),'text/html; charset=utf-8')
        if self.path=='/api/effects-manifest':return self.send(200,json.loads((ROOT/'obs_assets/effects/manifest.json').read_text()))
        if self.path=='/api/effects-state':
            f=ROOT/'obs_assets/effects/state.json'
            return self.send(200,json.loads(f.read_text()) if f.is_file() else {'effect':None,'expires_ms':0})
        match=re.fullmatch(r'/effects-assets/([a-z0-9-]+)[.]gif(?:[?]v=[a-z0-9]+)?',self.path)
        if match:
            manifest=json.loads((ROOT/'obs_assets/effects/manifest.json').read_text())
            f=ROOT/'obs_assets/effects'/(match.group(1)+'.gif')
            return self.send(200,f.read_bytes(),'image/gif') if match.group(1) in manifest and f.is_file() else self.send(404,{'error':'Effect not found'})
        if self.path=='/legacy-migration':
            f=ROOT/'legacy_jarvis/MIGRATION-INDEX.html'
            return self.send(200,f.read_bytes(),'text/html; charset=utf-8') if f.is_file() else self.send(404,{'error':'Migration index not ready'})
        archived_demos={'/legacy-avery':('avery-demo.html','text/html; charset=utf-8'),
                       '/legacy-reywick/index.html':('Reywick Preview/index.html','text/html; charset=utf-8'),
                       '/legacy-reywick/mark.svg':('Reywick Preview/mark.svg','image/svg+xml'),
                       '/legacy-reywick/harbor.png':('Reywick Preview/harbor.png','image/png'),
                       '/legacy-reywick/silver.png':('Reywick Preview/silver.png','image/png'),
                       '/legacy-reywick/pine/index.html':('Reywick Preview/pine/index.html','text/html; charset=utf-8'),
                       '/legacy-reywick/pine/food.png':('Reywick Preview/pine/food.png','image/png'),
                       '/legacy-reywick/pine/harbor.png':('Reywick Preview/pine/harbor.png','image/png'),
                       '/legacy-reywick/starter/index.html':('Reywick Preview/starter/index.html','text/html; charset=utf-8')}
        if self.path in archived_demos:
            name,typ=archived_demos[self.path];f=LEGACY/name
            return self.send(200,f.read_bytes(),typ,csp=ARCHIVE_CSP) if f.is_file() else self.send(404,{'error':'Archived demo not found'})
        if self.path=='/whatnot-orders':
            report=LEGACY/'Whatnot Orders/index.html'
            if not report.is_file():report=OLD/'Whatnot Orders/index.html'
            return self.send(200,report.read_bytes(),'text/html; charset=utf-8',csp=ARCHIVE_CSP) if report.exists() else self.send(404,{'error':'Shared local report not found'})
        allowed_reports={'/whatnot-orders-2026-12-25.csv':'Whatnot-Orders-2026-12-25.csv','/whatnot-buyers-2026-12-26.csv':'Whatnot-Buyers-2026-12-26.csv','/whatnot-orders-2026-12-26.csv':'Whatnot-Orders-2026-12-26.csv'}
        if self.path in allowed_reports:
            report=LEGACY/'Whatnot Orders'/allowed_reports[self.path]
            if not report.is_file():report=OLD/'Whatnot Orders'/allowed_reports[self.path]
            return self.send(200,report.read_bytes(),'text/csv; charset=utf-8') if report.exists() else self.send(404,{'error':'Report not available'})
        if self.path=='/avatar-preview.mp4':
            img=ROOT/'custom_face/renders/voice_portrait_preview.mp4'
            return self.send(200,img.read_bytes(),'video/mp4') if img.exists() else self.send(404,{'error':'Narration preview not ready'})
        if self.path=='/fictional-avatar.png':
            img=ROOT/'custom_face/renders/fictional_demo.png'
            return self.send(200,img.read_bytes(),'image/png') if img.exists() else self.send(404,{'error':'Preview not ready'})
        if self.path=='/telegram-setup':return self.send(200,(ROOT/'telegram_setup.html').read_text().replace('__LOCAL_TOKEN__',TOKEN),'text/html; charset=utf-8')
        if self.path=='/health':return self.send(200,{'ok':True,'app':'Apple Dapple','local_only':True})
        if self.path=='/api/settings':return self.send(200,settings_status())
        if self.path=='/api/status':
            try: models=[m['name'] for m in local_api('/api/tags',timeout=3)['models']]
            except Exception:models=[]
            return self.send(200,{'brain':'apple-dapple:latest' in models or 'apple-dapple' in models,'models':models,'agents':sum(map(len,ROLES.values())),'kokoro':(ROOT/'voice-venv/bin/python').exists(),'apps':{k:pathlib.Path(v).exists() for k,v in APPS.items()},'roles':ROLES,'tools':TOOLS})
        return self.send(404,{'error':'Not found'})
    def do_POST(self):
        if not self.auth():return self.send(403,{'error':'Local confirmation required'})
        try:
            if self.path=='/api/podcast-produce':
                from local_prompt_podcast import make_job, produce, MAX_UPLOAD
                if self.headers.get('Content-Type')!='application/octet-stream' or self.headers.get('X-Podcast-Permission')!='yes':
                    return self.send(400,{'error':'Select a recording and confirm permission.'})
                n=int(self.headers.get('Content-Length',0))
                if not 0<n<=MAX_UPLOAD:return self.send(413,{'error':'Maximum recording upload 200 MB.'})
                if not PODCAST_LOCK.acquire(False):return self.send(409,{'error':'Podcast processing already running.'})
                if not LOCK.acquire(False):
                    PODCAST_LOCK.release();return self.send(409,{'error':'HQ local model busy. Wait for the current task.'})
                try:
                    self.event=dict(name='Podcast & Audio Producer',state='Running',at=time.time())
                    with EVENT_LOCK:EVENTS.appendleft(self.event)
                    d=make_job(self.rfile,n)
                    return self.send(200,produce(d,self.headers.get('X-Podcast-Denoise')=='yes'))
                finally:
                    LOCK.release();PODCAST_LOCK.release()
            n=int(self.headers.get('Content-Length',0))
            if n<1 or n>MAX_BODY:return self.send(413,{'error':'Payload too large'})
            p=json.loads(self.rfile.read(n))
            if not isinstance(p,dict):raise ValueError('JSON object expected')
            if self.path in HQ_ROUTES:
                name=self.path[5:].replace('_',' ').replace('-',' ').title()
                if self.path=='/api/chat':
                    name='Auto routing'
                    if p.get('role') in [r for group in ROLES.values() for r in group]:name=p['role']
                self.event=dict(name=name,state='Running',at=time.time())
                with EVENT_LOCK:EVENTS.appendleft(self.event)
            if self.path=='/api/private-money':
                from private_money import dispatch
                code,result=dispatch(p,self.headers.get('X-Money-Session',''))
                return self.send(code,result)
            if self.path=='/api/global-intelligence':
                from global_intelligence import snapshot
                return self.send(200,snapshot(p))
            if self.path=='/api/tutorial':
                needs_lock=p.get('operation','presets') in ('draft','render')
                if needs_lock and not LOCK.acquire(False):return self.send(409,{'error':'HQ local tools are busy. Wait for the current operation.'})
                try:
                    r=subprocess.run([str(ROOT/'media-venv/bin/python'),str(ROOT/'orchestrator/tutorial_studio.py')],input=json.dumps(p),capture_output=True,text=True,timeout=1200)
                    result=json.loads(r.stdout)
                    return self.send(400 if r.returncode else 200,result)
                finally:
                    if needs_lock:LOCK.release()
            if self.path=='/api/card-sourcing':
                from card_sourcing import handle
                return self.send(200,handle(p))
            if self.path=='/api/whatnot-import':
                from whatnot_import import prepare_whatnot_import
                return self.send(200,prepare_whatnot_import(p))
            if self.path=='/api/local-inspection':
                r=subprocess.run([str(ROOT/'media-venv/bin/python'),str(ROOT/'orchestrator/inspection_tools.py')],input=json.dumps(p),capture_output=True,text=True,timeout=100)
                result=json.loads(r.stdout)
                return self.send(400 if r.returncode else 200,result)
            if self.path=='/api/video-reel':
                from video_studio import make_reel
                if not LOCK.acquire(False):return self.send(409,{'error':'HQ local tools are busy. Wait for the current operation.'})
                try:return self.send(200,make_reel(p))
                finally:LOCK.release()
            if self.path=='/api/improve-prompt':
                from local_prompt_podcast import improve
                if not LOCK.acquire(False):return self.send(409,{'error':'HQ local model busy. Wait for the current task.'})
                try:return self.send(200,improve(p))
                finally:LOCK.release()
            if self.path=='/api/podcast-short':
                from local_prompt_podcast import make_short
                if not PODCAST_LOCK.acquire(False):return self.send(409,{'error':'Podcast processing already running.'})
                try:return self.send(200,make_short(p))
                finally:PODCAST_LOCK.release()
            if self.path=='/api/stream-ready':
                if p:raise ValueError('No additional inputs allowed')
                r=subprocess.run([str(ROOT/'media-venv/bin/python'),str(ROOT/'orchestrator/stream_ready.py')],text=True,capture_output=True,timeout=45)
                result=json.loads(r.stdout)
                return self.send(400 if r.returncode else 200,result)
            if self.path=='/api/prompt-image':
                from prompt_image import generate_from_payload
                if not LOCK.acquire(False):return self.send(409,{'error':'Local model busy. Please wait.'})
                try:
                    result=generate_from_payload(p)
                    filename=pathlib.Path(result.pop('path')).name
                    if not re.fullmatch(r'reywick_prompt_[0-9a-f]{32}[.]png',filename):raise ValueError('Unexpected image filename')
                    result['url']='/prompt-images/'+filename
                    return self.send(200,result)
                finally:LOCK.release()
            if self.path in ('/api/open-ghidra','/api/start-paperclip'):
                if p:raise ValueError('No additional inputs allowed')
                launch=(ROOT/'reverse-engineering/Start_Ghidra.command' if self.path.endswith('ghidra') else ROOT/'paperclip/start.command')
                if not launch.is_file() or not os.access(launch,os.X_OK):raise ValueError('Verified local launcher unavailable')
                subprocess.run(['/usr/bin/open',str(launch)],check=True,timeout=10)
                return self.send(200,{'status':'Requested the verified local launcher. Follow any visible prompts.'})
            if self.path=='/api/open-photocraft':
                if p:raise ValueError('No additional inputs allowed')
                app=ROOT/'apps/PhotoCraft.app'
                if not app.is_dir():raise ValueError('PhotoCraft not installed')
                subprocess.run(['/usr/bin/open',str(app)],check=True,timeout=10)
                return self.send(200,{'status':'Opened PhotoCraft locally.'})
            if self.path=='/api/spreadsheet':
                r=subprocess.run([str(ROOT/'spreadsheet-venv/bin/python'),str(ROOT/'orchestrator/spreadsheet_studio.py')],input=json.dumps(p),capture_output=True,text=True,timeout=60)
                result=json.loads(r.stdout)
                return self.send(400 if r.returncode else 200,result)
            if self.path=='/api/marketplace-draft':
                from marketplace_drafts import prepare
                if p.get('kind')=='whatnot' and p.get('local_start'):
                    from datetime import datetime,timezone
                    from zoneinfo import ZoneInfo
                    dt=datetime.fromisoformat(p['local_start'])
                    if dt.tzinfo is not None:raise ValueError('Choose a local Eastern date/time')
                    zone=ZoneInfo('America/New_York');a=dt.replace(tzinfo=zone,fold=0);b=dt.replace(tzinfo=zone,fold=1)
                    if a.utcoffset()!=b.utcoffset():raise ValueError('Choose a time outside the daylight-saving clock change.')
                    p['start']=a.isoformat()
                return self.send(200,prepare(p))
            if self.path=='/api/digital-product':
                from digital_products import create_product
                return self.send(200,create_product(p))
            if self.path=='/api/website-audit':
                from seo_studio import audit
                return self.send(200,audit(p))
            if self.path=='/api/website-build':
                from seo_studio import build_site,browser_preview
                draft=build_site(p)
                try:draft['browser_qa']=browser_preview({'preview_id':draft['preview_id']})
                except Exception:draft['browser_qa']={'status':'Browser QA unavailable; static review only.'}
                return self.send(200,draft)
            if self.path=='/api/stream-fx':
                def fx_call(payload):
                    with FX_LOCK:
                        r=subprocess.run([str(ROOT/'media-venv/bin/python'),str(ROOT/'orchestrator/stream_effects.py')],input=json.dumps(payload),capture_output=True,text=True,timeout=30)
                        return r.returncode,json.loads(r.stdout)
                code,result=fx_call(p)
                if not code and p.get('operation')=='trigger' and result.get('event_id'):
                    timer=threading.Timer(2.1,lambda:fx_call({'operation':'clear','event_id':result['event_id']}))
                    timer.daemon=True;timer.start()
                return self.send(400 if code else 200,result)
            if self.path=='/api/streamdeck-status':
                from streamdeck_status import status
                return self.send(200,status())
            if self.path=='/api/chat':
                if not LOCK.acquire(False):return self.send(409,{'error':'Apple Dapple is already working. Try again shortly.'})
                try:return self.send(200,route(p.get('task',''),p.get('role','auto')))
                finally:LOCK.release()
            if self.path=='/api/transcribe':return self.send(200,transcribe(p))
            if self.path=='/api/vision':
                if not LOCK.acquire(False):return self.send(409,{'error':'Local model busy'})
                try:return self.send(200,identify_image(p))
                finally:LOCK.release()
            if self.path=='/api/research':
                url=str(p.get('url',''))[:2048]
                env=dict(os.environ,CRAWL4AI_NO_CLOUD_NOTICE='1',PLAYWRIGHT_BROWSERS_PATH=str(ROOT/'playwright-browsers'))
                result=subprocess.run([str(ROOT/'research-venv/bin/python'),str(ROOT/'orchestrator/research_preview.py'),url],capture_output=True,text=True,timeout=90,env=env)
                out=next((x[7:] for x in reversed(result.stdout.splitlines()) if x.startswith('RESULT:')),None)
                if out is None:raise ValueError('No research extraction result.')
                data=json.loads(out)
                if p.get('professional_scope') is True:
                    from public_business_research import annotate_source
                    data=annotate_source(data,url)
                return self.send(200,data)
            if self.path=='/api/call_preview':
                result=subprocess.run([str(ROOT/'call-venv/bin/python'),str(ROOT/'orchestrator/call_preview.py')],input=str(p.get('script',''))[:1200],capture_output=True,text=True,timeout=30)
                out=next((x[7:] for x in reversed(result.stdout.splitlines()) if x.startswith('RESULT:')),None)
                if out is None:raise ValueError('No local call-script preview.')
                return self.send(200,json.loads(out))
            if self.path.startswith('/api/telegram/'):
                from telegram_pairing import begin,check,start_bridge,stop_bridge
                op=self.path.rsplit('/',1)[-1]
                if op=='begin':return self.send(200,begin(p))
                if op=='check':return self.send(200,check())
                if op=='start':return self.send(200,start_bridge())
                if op=='stop':return self.send(200,stop_bridge())
                raise ValueError('Unknown Telegram operation')
            if self.path=='/api/live_markets':
                from live_market import snapshot
                return self.send(200,snapshot(p))
            if self.path=='/api/paper':return self.send(200,paper_evaluate(p))
            if self.path=='/api/media':
                op=p.get('operation');py=str(ROOT/'media-venv/bin/python');tool=str(ROOT/'orchestrator/media_tools.py')
                if op=='thumbnail':args=[py,tool,'thumbnail','--title',str(p.get('title',''))[:120]]
                elif op=='clip':
                    args=[py,tool,'clip','--source',str(p.get('source','')),'--start',str(p.get('start',0)),'--duration',str(p.get('duration',15))]
                elif op=='avatar-preview':args=[py,tool,'avatar-preview','--script',str(p.get('script',''))[:500]]
                elif op=='obs-apply':
                    if p.get('confirm')!='APPLY OVERLAY':raise ValueError('Type APPLY OVERLAY; no OBS action taken.')
                    args=[py,tool,'obs-apply','--source',str(p.get('source','')),'--confirm','APPLY OVERLAY']
                else:raise ValueError('Unknown media action.')
                r=subprocess.run(args,text=True,capture_output=True,timeout=310)
                if r.returncode:raise ValueError('Media action failed. Check file path, configuration and source name.')
                return self.send(200,{'result':r.stdout.strip(),'status':'Local action only. No broadcast or publication.'})
            if self.path=='/api/open_comfy':
                import urllib.request
                try:
                    with urllib.request.urlopen('http://127.0.0.1:8188/system_stats',timeout=2) as r: pass
                except Exception:
                    with open(ROOT/'logs/comfy-server.log','ab') as log:
                        subprocess.Popen([str(ROOT/'comfy-venv/bin/python'),'main.py','--listen','127.0.0.1','--port','8188','--disable-auto-launch','--lowvram'],cwd=ROOT/'repos/Comfy-Org--ComfyUI',stdout=log,stderr=log,start_new_session=True)
                return self.send(200,{'url':'http://127.0.0.1:8188/','status':'ComfyUI starting locally. Image checkpoint and face workflow setup are separate.'})
            if self.path=='/api/margin':return self.send(200,margin(p))
            if self.path=='/api/overlay':return self.send(200,overlay(p.get('title',''),p.get('subtext','')))
            if self.path=='/api/settings':return self.send(200,save_settings(p))
            if self.path=='/api/campaign':return self.send(200,prepare_email(p))
            if self.path=='/api/campaign_send':return self.send(200,send_email(p))
            if self.path=='/api/voice':
                t=str(p.get('text','')).strip()[:1200];v=p.get('voice','af_heart')
                if not t or v not in ('af_heart','am_michael','af_bella','bm_george'):raise ValueError('Select a voice and enter text.')
                with tempfile.TemporaryDirectory(prefix='appledapple-voice-') as d:
                    f=pathlib.Path(d)/'voice.wav'
                    subprocess.run([str(ROOT/'voice-venv/bin/python'),str(ROOT/'audio/speak.py'),v,str(f)],input=t,text=True,check=True,capture_output=True,timeout=120)
                    return self.send(200,f.read_bytes(),'audio/wav')
            if self.path=='/api/open':
                app=p.get('app');path=APPS.get(app)
                if not path or not pathlib.Path(path).exists():raise ValueError('App not installed')
                subprocess.run(['/usr/bin/open',path],check=True,timeout=10)
                return self.send(200,{'status':'Opened '+app})
            if self.path=='/api/power':
                action=p.get('action')
                if action not in ('sleep','restart','shutdown') or p.get('confirm')!='CONFIRM '+str(action).upper():
                    raise ValueError('Type the exact confirmation phrase; no action taken.')
                cmds={'sleep':['/usr/bin/pmset','sleepnow'],'restart':['/usr/bin/osascript','-e','tell application "System Events" to restart'],'shutdown':['/usr/bin/osascript','-e','tell application "System Events" to shut down']}
                self.send(200,{'status':'Requested '+action+' after typed local confirmation; macOS may require approval.'})
                subprocess.Popen(cmds[action],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                return
            return self.send(404,{'error':'Unknown operation'})
        except (ValueError,KeyError,TypeError) as e:return self.send(400,{'error':str(e)})
        except Exception as e:return self.send(503,{'error':'Local operation failed: '+type(e).__name__+'. Check the local service or setup.'})
if __name__=='__main__':
    os.umask(0o077)
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
