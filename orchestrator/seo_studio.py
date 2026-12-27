"""Reywick local draft websites and deterministic read-only SEO checks."""
import html
import http.client
import ipaddress
import json
import pathlib
import re
import socket
import ssl
import time
import urllib.parse
import urllib.robotparser
import uuid
from html.parser import HTMLParser
from tls_context import verified_context

ROOT = pathlib.Path(__file__).resolve().parents[1]
PREVIEWS = ROOT / 'website_previews'
UA = 'ReywickSEOAudit/1.0'
MAX_BYTES = 1_500_000

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = []
        self.title_open = False
        self.title_count = 0
        self.lang = ''
        self.meta = {}
        self.headings = []
        self.heading = None
        self.images = []
        self.canonicals = []
        self.links = []
        self.jsonld = []
        self.schema_open = False
        self.schema_buffer = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'html':
            self.lang = a.get('lang') or ''
        elif tag == 'title':
            self.title_open = True
            self.title_count += 1
        elif tag == 'meta':
            name = (a.get('name') or a.get('property') or '').lower()
            if name:
                self.meta.setdefault(name, a.get('content') or '')
        elif tag in ('h1','h2','h3','h4','h5','h6'):
            self.heading = [tag, '']
        elif tag == 'img':
            self.images.append({'src': (a.get('src') or '')[:180], 'alt_present': 'alt' in a})
        elif tag == 'link' and 'canonical' in (a.get('rel') or '').lower().split():
            self.canonicals.append((a.get('href') or '')[:500])
        elif tag == 'a':
            self.links.append((a.get('href') or '')[:500])
        elif tag == 'script' and (a.get('type') or '').lower() == 'application/ld+json':
            self.schema_open = True
            self.schema_buffer = []

    def handle_endtag(self, tag):
        if tag == 'title':
            self.title_open = False
        if self.heading and tag == self.heading[0]:
            self.headings.append(self.heading)
            self.heading = None
        if tag == 'script' and self.schema_open:
            self.schema_open = False
            try:
                value = json.loads(''.join(self.schema_buffer))
                self.jsonld.append({'valid_json': True, 'type': value.get('@type') if isinstance(value, dict) else None})
            except ValueError:
                self.jsonld.append({'valid_json': False})

    def handle_data(self, data):
        if self.title_open:
            self.title.append(data)
        if self.heading:
            self.heading[1] += data
        if self.schema_open:
            self.schema_buffer.append(data)

def audit_html(html_text):
    if not isinstance(html_text, str) or len(html_text) > MAX_BYTES:
        raise ValueError('HTML must be text, up to 1.5 MB.')
    p = Page()
    p.feed(html_text)
    clean = lambda s: ' '.join(s.split())
    title = clean(''.join(p.title))
    desc = clean(p.meta.get('description', ''))
    headings = [{'level':tag,'text':clean(value)[:200]} for tag,value in p.headings]
    h1 = [h for h in headings if h['level']=='h1']
    missing_alt = [i['src'] for i in p.images if not i['alt_present']]
    checks=[]
    def ck(name, passed, observation, recommendation, category='SEO', optional=False):
        checks.append({'check':name,'result':'pass' if passed else ('review' if optional else 'fail'),'evidence':observation,'recommendation':recommendation,'category':category})
    ck('Document title', bool(title) and p.title_count==1, {'title':title[:200], 'characters':len(title), 'title_elements':p.title_count},'Use one descriptive, unique page title.')
    ck('Meta description', bool(desc), {'description':desc[:300], 'characters':len(desc)},'Write a useful page-specific description; search engines can choose other snippets.')
    ck('Primary heading',len(h1)==1 and bool(h1[0]['text']),h1,'Use one descriptive main heading and a logical heading hierarchy.')
    ck('Mobile viewport','width=device-width' in p.meta.get('viewport','').replace(' ',''),p.meta.get('viewport',''),'Include a responsive viewport and test on real devices.','Mobile')
    ck('Document language',bool(p.lang),p.lang,'Declare the language on the html element.','Accessibility')
    ck('Image alt attributes',not missing_alt,{'image_count':len(p.images),'missing_alt':missing_alt[:20]},'Describe meaningful images; use empty alt for decoration. This is not a full accessibility audit.','Accessibility')
    ck('Indexability directive','noindex' not in (p.meta.get('robots','')+' '+p.meta.get('googlebot','')).lower(),{'robots':p.meta.get('robots',''),'googlebot':p.meta.get('googlebot','')},'Confirm indexability is intended; noindex is correct for staging or private pages.')
    ck('Canonical declaration',len(p.canonicals)==1 and bool(p.canonicals[0]),p.canonicals,'Consider a single canonical URL for the final public page. Do not invent a domain.',optional=True)
    ck('Social preview title',bool(p.meta.get('og:title')),p.meta.get('og:title',''),'Consider Open Graph metadata for sharing previews.',optional=True)
    ck('JSON-LD syntax',bool(p.jsonld) and all(x['valid_json'] for x in p.jsonld),p.jsonld,'Add accurate structured data where relevant; validate against the intended rich-result type.',optional=True)
    return {'title':title,'description':desc,'headings':headings[:50],'links_count':len(p.links),'checks':checks,
            'summary':{k:sum(c['result']==k for c in checks) for k in ('pass','fail','review')},
            'limitations':'Static HTML checks only. Not a Lighthouse, WCAG, Search Console, search ranking or browser-performance measurement. JavaScript-rendered content and accessibility need separate browser tests.'}

def _public_target(value):
    if not isinstance(value,str) or len(value)>2000:
        raise ValueError('Enter a direct public HTTPS URL.')
    u=urllib.parse.urlsplit(value)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443) or u.query or u.fragment:
        raise ValueError('Use a direct public HTTPS page URL; no login, query or fragment.')
    host=u.hostname.encode('idna').decode('ascii')
    addresses=sorted({a[4][0].split('%')[0] for a in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)})
    if not addresses or not all(ipaddress.ip_address(a).is_global and not ipaddress.ip_address(a).is_multicast for a in addresses):
        raise ValueError('Non-public or mixed DNS destination is blocked.')
    return host,addresses[0],u.path or '/'

class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        super().__init__(host,port=443,timeout=12,context=verified_context())
        self.ip=ip
    def connect(self):
        raw=socket.create_connection((self.ip,443),self.timeout)
        try:
            self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
        except Exception:
            raw.close()
            raise

def _fetch(host, ip, path, accept):
    con=_PinnedHTTPS(host,ip)
    start=time.monotonic()
    try:
        con.request('GET',urllib.parse.quote(path,safe="/%:@!$&'()*+,;=-._~"),headers={'User-Agent':UA,'Accept':accept,'Accept-Encoding':'identity','Connection':'close'})
        with con.getresponse() as r:
            status=r.status
            content_type=r.getheader('Content-Type','')
            if r.getheader('Content-Encoding','identity').lower() not in ('identity',''):
                raise ValueError('Compressed responses are not accepted by this bounded static checker.')
            body=r.read(MAX_BYTES+1)
            if len(body)>MAX_BYTES:raise ValueError('Page exceeds audit size limit.')
            return status,content_type,body,round((time.monotonic()-start)*1000),r.getheader('X-Robots-Tag',''),r.getheader('Location','')[:500]
    finally:
        con.close()

def audit(data):
    url=data.get('url','')
    host,ip,path=_public_target(url)
    # Pin the exact public IP for both requests to prevent DNS rebinding; never follow redirects.
    code,_,body,_,_,_= _fetch(host,ip,'/robots.txt','text/plain')
    if code==200:
        parser=urllib.robotparser.RobotFileParser()
        parser.parse(body.decode('utf-8','replace').splitlines())
        if not parser.can_fetch(UA,url):
            raise ValueError('robots.txt disallows this audit.')
    elif code not in (404,410):
        raise ValueError('Robots permissions could not be established; audit stopped.')
    status,ctype,body,elapsed,robots,location=_fetch(host,ip,path,'text/html,application/xhtml+xml')
    if status!=200:
        return {'url':url,'http_status':status,'redirect_location':location,'status':'Page did not return 200; redirects are intentionally not followed. No page audit performed.'}
    if not ('text/html' in ctype.lower() or 'application/xhtml+xml' in ctype.lower()):
        raise ValueError('URL did not return HTML.')
    report=audit_html(body.decode('utf-8','replace'))
    report.update({'url':url,'http_status':status,'download_ms':elapsed,'html_bytes':len(body),'x_robots_tag':robots,'source':'Live public HTTPS response, DNS-pinned, no script execution or redirect.'})
    if 'noindex' in robots.lower():
        report['checks'].append({'check':'HTTP indexability directive','result':'review','evidence':robots,'recommendation':'Check whether the X-Robots-Tag noindex setting is intentional.','category':'SEO'})
        report['summary']['review']+=1
    return report

def build_site(data):
    def field(key,required=True,maxlen=500):
        value=data.get(key,'')
        if not isinstance(value,str):raise ValueError(key+' must be text.')
        value=value.strip()
        if len(value)>maxlen or (required and not value):raise ValueError('Enter '+key+' (max '+str(maxlen)+' characters).')
        return html.escape(value,quote=True)
    name=field('name',maxlen=100)
    tagline=field('tagline',maxlen=120)
    desc=field('description',maxlen=500)
    city=field('city',False,120)
    items=data.get('services')
    if not isinstance(items,list) or not 1<=len(items)<=8 or any(not isinstance(s,str) or not s.strip() or len(s)>160 for s in items):
        raise ValueError('Provide 1–8 service names, each up to 160 characters.')
    services=''.join('<li>'+html.escape(s.strip())+'</li>' for s in items)
    email=data.get('email','')
    if not isinstance(email,str) or len(email)>254 or (email and not re.fullmatch(r'[A-Za-z0-9._+\-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}',email)):
        raise ValueError('Use a valid email address or leave it blank.')
    contact=('<a class="cta" href="mailto:'+html.escape(email,quote=True)+'">Email '+name+'</a>') if email else '<p>Contact details to be added before launch.</p>'
    page=f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{name} | {tagline}</title><meta name="description" content="{desc}"><meta name="robots" content="noindex,nofollow"><meta property="og:title" content="{name} | {tagline}">
<style>body{{margin:0;color:#152033;background:#f5f7fa;font-family:system-ui,sans-serif;line-height:1.55}}header,main,footer{{max-width:960px;margin:auto;padding:24px}}header{{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}}nav a{{color:#224a57;margin-left:16px}}.hero{{padding:clamp(24px,6vw,64px);background:#1a3a44;color:white;border-radius:24px}}h1{{font-size:clamp(32px,6vw,54px);line-height:1.1}}h2{{font-size:28px}}ul{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;padding:0;list-style:none}}li{{padding:20px;background:white;border-radius:12px;border:1px solid #dae2e8}}.cta{{display:inline-block;background:#cce9a9;color:#173022;padding:12px 18px;border-radius:8px;font-weight:bold}}.draft{{color:#4d5761;font-size:14px}}</style></head>
<body><header><strong>{name}</strong><nav aria-label="Main"><a href="#services">Services</a><a href="#contact">Contact</a></nav></header><main><section class="hero"><p>{city}</p><h1>{tagline}</h1><p>{desc}</p><a class="cta" href="#services">Explore services</a></section><section id="services"><h2>Services</h2><ul>{services}</ul></section><section id="contact"><h2>Contact</h2>{contact}</section><p class="draft">Local preview only. Not published.</p></main><footer>{name}</footer></body></html>'''
    PREVIEWS.mkdir(exist_ok=True,mode=0o700)
    ident=uuid.uuid4().hex
    dest=PREVIEWS/(ident+'.html')
    with dest.open('x',encoding='utf-8') as f:f.write(page)
    report=audit_html(page)
    for c in report['checks']:
        if c['check']=='Indexability directive':
            c['result']='review'
            c['recommendation']='Intentional noindex for this local preview. Change only before an approved public launch.'
    report['summary']={k:sum(c['result']==k for c in report['checks']) for k in ('pass','fail','review')}
    return {'preview_id':ident,'file':str(dest),'report':report,'status':'Local website preview generated. No publication. noindex is intentional; review actual business facts and contact details before launch.'}

def browser_preview(data):
    """Measure layout of a generated local preview with headless Chromium. No network or public sites."""
    import os, subprocess
    ident=data.get('preview_id','')
    if not isinstance(ident,str) or not re.fullmatch('[0-9a-f]{32}',ident):
        raise ValueError('Invalid preview ID.')
    file=PREVIEWS/(ident+'.html')
    if not file.is_file() or file.is_symlink():
        raise ValueError('Local preview not found.')
    env=os.environ.copy();env['PLAYWRIGHT_BROWSERS_PATH']=str(ROOT/'playwright-browsers')
    result=subprocess.run([str(ROOT/'research-venv/bin/python'),str(pathlib.Path(__file__).resolve()),'browser',str(file)],env=env,capture_output=True,text=True,timeout=45)
    if result.returncode:
        raise RuntimeError('Local headless browser QA unavailable.')
    return json.loads(result.stdout)

def _browser_worker(filename):
    from playwright.sync_api import sync_playwright
    content=pathlib.Path(filename).read_text(encoding='utf-8')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        try:
            results=[]
            for width,height in [(375,812),(1440,900)]:
                page=browser.new_page(viewport={'width':width,'height':height},java_script_enabled=False)
                try:
                    page.route('**/*',lambda route:route.abort())
                    page.set_content(content,wait_until='domcontentloaded')
                    measured=page.locator('body').evaluate("""(body) => ({width:document.documentElement.clientWidth,scroll_width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,visible_heading:!!(document.querySelector('h1')?.getBoundingClientRect().height),nav_links:document.querySelectorAll('nav a').length})""")
                    measured.update({'viewport_height':height,'horizontal_overflow':measured['scroll_width']>measured['width']})
                    results.append(measured)
                finally:page.close()
            return {'measurements':results,'pass':all(not r['horizontal_overflow'] and r['visible_heading'] for r in results),'status':'Rendered the local draft at two viewports with JavaScript disabled and network blocked. Layout evidence only, not a Lighthouse or full accessibility audit.'}
        finally:browser.close()

if __name__=='__main__':
    import sys
    if len(sys.argv)==3 and sys.argv[1]=='browser':
        print(json.dumps(_browser_worker(sys.argv[2])))
