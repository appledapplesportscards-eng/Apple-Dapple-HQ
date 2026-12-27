"""Owner-paired loopback-only phone companion. No HQ proxy or mutations."""
import argparse,getpass,hashlib,hmac,html,json,os,secrets,stat,threading,time,urllib.request,urllib.parse,urllib.error
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from http.cookies import SimpleCookie
from decimal import Decimal
ROOT=Path.home()/"AI_Business_Stack"
CONFIG=ROOT/".mobile-gateway.json"
PORT=8767
COOKIE="hq_mobile_session"
def derive(p,s):return hashlib.scrypt(p.encode(),salt=s,n=2**15,r=8,p=1,maxmem=64*1024**2,dklen=32)
def initialize(p,path=CONFIG):
    if type(p)!=str or not 20<=len(p)<=256:raise ValueError("Use a unique generated passphrase of 20–256 characters.")
    s=secrets.token_bytes(16)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"w") as f:json.dump({"version":1,"salt":s.hex(),"hash":derive(p,s).hex()},f)
def load_config(path):
    fd=os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0))
    with os.fdopen(fd) as f:
        s=os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_size>1024:raise ValueError("Pairing config requires owner-only 0600 permissions.")
        d=json.load(f)
    salt,hashed=bytes.fromhex(d["salt"]),bytes.fromhex(d["hash"])
    if d["version"]!=1 or len(salt)!=16 or len(hashed)!=32:raise ValueError("Invalid pairing config.")
    return salt,hashed
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):raise urllib.error.HTTPError(req.full_url,403,"No redirects",{},None)
def safe_status():
    try:
        op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with op.open("http://127.0.0.1:8766/api/status",timeout=4) as r:raw=r.read(128*1024+1)
        if len(raw)>128*1024:raise ValueError()
        s=json.loads(raw)
        # Exclude all raw URLs, paths, settings, tokens, models and private activity.
        roles={}
        for k,v in s.get("roles",{}).items():
            if isinstance(k,str) and isinstance(v,list) and 0<len(k)<=80:
                roles[k]=[x[:100] for x in v[:60] if isinstance(x,str) and len(x)<=100 and not any(z in x.lower() for z in ("http:","https:","token","secret","password","/users/"))]
        apps=[k[:80] for k,v in s.get("apps",{}).items() if v is True and isinstance(k,str) and "/" not in k]
        return {"hq":True,"brain":s.get("brain") is True,"voice":s.get("kokoro") is True,"count":sum(map(len,roles.values())),"roles":roles,"apps":apps}
    except Exception:return {"hq":False,"brain":False,"voice":False,"count":0,"roles":{},"apps":[]}
def esc(x):return html.escape(str(x),quote=True)
ICON='<svg xmlns="http://www.w3.org/2000/svg" width="192" height="192" viewBox="0 0 192 192"><rect width="192" height="192" rx="42" fill="#13120f"/><circle cx="96" cy="96" r="61" fill="none" stroke="#e8c277" stroke-width="6"/><path d="M58 127l38-65 38 65h-15l-9-16H82l-10 16zM88 99h16l-8-14z" fill="#e8c277"/></svg>'
MANIFEST={"name":"Apple Enterprises HQ Mobile","short_name":"HQ Mobile","start_url":"/","display":"standalone","background_color":"#13120f","theme_color":"#13120f","icons":[{"src":"/icon.svg","sizes":"192x192","type":"image/svg+xml","purpose":"any"}]}
def page(title,s):
    return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#13120f"><title>'+esc(title)+'</title><style>body{margin:0;background:#13120f;color:#eee7d8;font:16px system-ui}*{box-sizing:border-box}main{max-width:720px;margin:auto;padding:18px}h1{font-size:clamp(28px,7vw,42px);margin:8px 0;color:#e8c277}h2{font-size:1.2rem;color:#f4dba4}p,li{line-height:1.55;color:#d7d2c6}section,details{background:#211f19;border:1px solid #55482d;border-radius:16px;padding:15px;margin:12px 0}label{display:block;margin:8px 0}input,button{font:inherit;min-height:44px;width:100%;border-radius:9px;padding:10px}input{background:#15140f;color:white;border:1px solid #76633a}button,a.btn{display:block;background:#e8c277;color:#17140b;font-weight:800;text-align:center;padding:12px;border:0;border-radius:9px;text-decoration:none;margin:7px 0}input:focus-visible,button:focus-visible,a:focus-visible,summary:focus-visible{outline:3px solid white;outline-offset:3px}summary{cursor:pointer;font-weight:bold;color:#e8c277}ul{padding-left:18px}.small{font-size:.85rem} .grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}.grid div{border:1px solid #55482d;border-radius:10px;padding:8px}</style><main>'+s+'</main></html>'
class MobileServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,config=CONFIG,port=PORT,status_fn=safe_status):
        self.pairing=load_config(config);self.sessions={};self.attempts=[];self.lock=threading.Lock();self.login_lock=threading.Lock();self.status_fn=status_fn;self.host_value=f"127.0.0.1:{port}";self.origin="http://"+self.host_value
        super().__init__(("127.0.0.1",port),Handler)
class Handler(BaseHTTPRequestHandler):
    server_version="LocalMobile";sys_version=""
    def setup(self):super().setup();self.connection.settimeout(10)
    def log_message(self,*_):pass
    def send(self,status,body,kind="text/html; charset=utf-8",cookie=None,location=None):
        if not isinstance(body,bytes):body=(json.dumps(body) if isinstance(body,dict) else body).encode()
        self.send_response(status)
        for k,v in {"Content-Type":kind,"Content-Length":str(len(body)),"Cache-Control":"private, no-store","Pragma":"no-cache","X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; manifest-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'","Cross-Origin-Resource-Policy":"same-origin","Permissions-Policy":"camera=(), microphone=(), geolocation=()"}.items():self.send_header(k,v)
        if cookie:self.send_header("Set-Cookie",cookie)
        if location:self.send_header("Location",location)
        self.end_headers();self.wfile.write(body)
    def deny(self,code=403):self.send(code,page("Access unavailable",'<h1>Access unavailable</h1><a class="btn" href="/login">Sign in locally</a>'))
    def boundary(self,post=False):
        return (self.headers.get_all("Host")==[self.server.host_value] and not any(self.headers.get(k) for k in ("Forwarded","X-Forwarded-Host","X-Forwarded-Proto","X-Forwarded-For")) and self.headers.get("Sec-Fetch-Site") not in ("cross-site","same-site") and not self.path.startswith("//") and (self.headers.get_all("Origin")==[self.server.origin] if post else self.headers.get_all("Origin") in (None,[self.server.origin])))
    def session(self):
        try:key=SimpleCookie(self.headers.get("Cookie",""))[COOKIE].value
        except Exception:return None,None
        if len(key)!=43:return None,None
        with self.server.lock:
            row=self.server.sessions.get(key);now=time.monotonic()
            if not row or now-row["seen"]>1800 or now-row["created"]>28800:self.server.sessions.pop(key,None);return None,None
            row["seen"]=now;return key,row.copy()
    def cookie(self,val,clear=False):return f"{COOKIE}={val}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age="+("0" if clear else "28800")
    def login(self,error=""):
        return page("Private HQ Mobile",'<h1>Private HQ Mobile</h1><p>Owner sign-in. Local Mac prototype only.</p>'+('<p>'+esc(error)+'</p>' if error else '')+'<form action="/login" method="post"><label>Owner passphrase<input type="password" name="password" maxlength="256" autocomplete="current-password" required></label><button>Sign in</button></form>')
    def home(self,row,result=""):
        s=self.server.status_fn();yes=lambda x:"Ready" if x else "Unavailable";csrf=esc(row["csrf"])
        roster="".join('<details><summary>'+esc(k)+' · '+str(len(v))+'</summary><ul>'+"".join("<li>"+esc(x)+"</li>" for x in v)+'</ul></details>' for k,v in s.get("roles",{}).items())
        header='<link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/icon.svg"><h1>Apple Enterprises HQ</h1><p>Private mobile companion · read-only live information</p>'
        live='<section><h2>Local readiness</h2><div class="grid"><div>HQ<br><b>'+yes(s.get("hq"))+'</b></div><div>Brain<br><b>'+yes(s.get("brain"))+'</b></div><div>Voice<br><b>'+yes(s.get("voice"))+'</b></div><div>Worker roles<br><b>'+esc(s.get("count",0))+'</b></div></div><a class="btn" href="/">Refresh</a></section>'
        summary='<section><h2>Workspaces</h2><p>Sports cards · business operations · creative studio · public research · podcast · OBS · static analysis. Mac-only controls remain out of scope.</p><p>Installed app status: '+esc(", ".join(s.get("apps",[])) or "Unavailable")+'</p></section><section><h2>Local tasks still pending</h2><ul><li>Confirm horizontal layout and physical microphone.</li><li>Approve account-specific seller and Telegram tests.</li><li>OBS preflight offline; no broadcast.</li><li>Verify Show Desk archive; preserve original Jarvis.</li></ul></section>'
        calculator='<section><h2>Fee calculator</h2><p>Estimate only. No external actions.</p><form method="post" action="/margin"><input type="hidden" name="csrf" value="'+csrf+'"><label>Buy cost ($)<input type="number" name="buy" min="0" max="1000000" step=".01" required></label><label>Sale price ($)<input type="number" name="sale" min="0" max="1000000" step=".01" required></label><label>Fee %<input type="number" name="fee" min="0" max="100" value="13.25" step=".01" required></label><label>Shipping &amp; fixed fees ($)<input type="number" name="cost" min="0" max="1000000" value="0.30" step=".01" required></label><button>Calculate</button></form>'+('<p><b>'+esc(result)+'</b></p>' if result else '')+'</section>'
        return page("Apple Enterprises HQ Mobile",header+live+'<h2>Agent roster</h2>'+roster+summary+calculator+'<form method="post" action="/logout"><input type="hidden" name="csrf" value="'+csrf+'"><button>Sign out</button></form><p class="small">Private TLS transport not enabled. No account settings, files, publish/send, broadcast, power or shell controls.</p>')
    def do_GET(self):
        if not self.boundary():return self.deny()
        _,row=self.session()
        if not row:
            if self.path=="/login":return self.send(200,self.login())
            return self.deny(401)
        if self.path=="/":return self.send(200,self.home(row))
        if self.path=="/login":return self.send(303,"",location="/")
        if self.path=="/manifest.webmanifest":return self.send(200,MANIFEST,"application/manifest+json")
        if self.path=="/icon.svg":return self.send(200,ICON,"image/svg+xml")
        return self.deny(404)
    def form(self):
        if self.headers.get("Content-Type","").split(";")[0].strip()!="application/x-www-form-urlencoded" or self.headers.get("Transfer-Encoding"):raise ValueError()
        n=int(self.headers.get("Content-Length","-1"))
        if not 1<=n<=2048:raise ValueError()
        p=urllib.parse.parse_qs(self.rfile.read(n).decode(),strict_parsing=True,max_num_fields=8,keep_blank_values=True)
        if any(len(v)!=1 for v in p.values()):raise ValueError()
        return {k:v[0] for k,v in p.items()}
    def do_POST(self):
        if not self.boundary(True):return self.deny()
        try:p=self.form()
        except (ValueError,UnicodeError):return self.deny(400)
        if self.path=="/login":
            if set(p)!={"password"} or not 1<=len(p["password"])<=256:return self.deny(400)
            with self.server.login_lock:
                with self.server.lock:
                    now=time.monotonic();self.server.attempts=[t for t in self.server.attempts if now-t<60]
                    if len(self.server.attempts)>=5:return self.deny(429)
                    self.server.attempts.append(now)
                if not hmac.compare_digest(derive(p["password"],self.server.pairing[0]),self.server.pairing[1]):return self.send(401,self.login("Sign-in unsuccessful."))
                with self.server.lock:
                    now=time.monotonic();self.server.sessions={k:v for k,v in self.server.sessions.items() if now-v["seen"]<=1800 and now-v["created"]<=28800}
                    if len(self.server.sessions)>=8:self.server.sessions.pop(min(self.server.sessions,key=lambda k:self.server.sessions[k]["seen"]))
                    token=secrets.token_urlsafe(32);self.server.sessions[token]={"created":now,"seen":now,"csrf":secrets.token_urlsafe(32)}
                return self.send(303,"",cookie=self.cookie(token),location="/")
        key,row=self.session()
        if not row:return self.deny(401)
        if not hmac.compare_digest(p.get("csrf",""),row["csrf"]):return self.deny()
        if self.path=="/logout" and set(p)=={"csrf"}:
            with self.server.lock:self.server.sessions.pop(key,None)
            return self.send(303,"",cookie=self.cookie("",True),location="/login")
        if self.path=="/margin" and set(p)=={"csrf","buy","sale","fee","cost"}:
            try:
                vals=[Decimal(p[k]) for k in ("buy","sale","fee","cost")]
                if not all(v.is_finite() and 0<=v<=1000000 for v in vals) or vals[2]>100:raise ValueError()
                buy,sale,fee,cost=vals;result="Estimated net profit: $"+format(sale-buy-sale*fee/100-cost,",.2f")
            except Exception:return self.deny(400)
            return self.send(200,self.home(row,result))
        return self.deny(404)
if __name__=="__main__":
    parser=argparse.ArgumentParser();mode=parser.add_mutually_exclusive_group(required=True);mode.add_argument("--init",action="store_true");mode.add_argument("--serve",action="store_true");args=parser.parse_args()
    if args.init:
        first=getpass.getpass("New unique owner passphrase (20–256 characters): "); second=getpass.getpass("Repeat: ")
        if first!=second:raise SystemExit("Passphrases did not match.")
        initialize(first);print("Private verifier saved. Passphrase not stored or printed.")
    else:
        server=MobileServer();print("Private loopback companion: http://127.0.0.1:8767/login")
        try:server.serve_forever()
        finally:server.server_close()

