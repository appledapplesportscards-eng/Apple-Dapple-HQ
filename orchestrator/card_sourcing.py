"""Private release / restock evidence ledger; no retailer scraping or purchases."""
from datetime import datetime,date,timezone,timedelta
from decimal import Decimal,InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
import argparse, json, re, sqlite3, threading, urllib.request, urllib.robotparser, uuid, xml.etree.ElementTree as ET
from core import ROOT
from tls_context import verified_context

DB=ROOT/'card_sourcing.sqlite3'
LOCK=threading.Lock()
CATALOG='https://serializedreports.com/releases.ics?cat=sports'
PANINI='https://blog.paniniamerica.net/feed/'
SOURCE_LINKS=[
 ('Topps release calendar','https://www.topps.com/release-calendar','Open official release calendar manually'),
 ('Panini coming soon','https://www.paniniamerica.net/coming-soon.html','Open official release list manually'),
 ('Panini news','https://blog.paniniamerica.net/','Official news; published RSS available'),
 ('Steel City release calendar','https://www.steelcitycollectibles.com/product-release-calendar','Open retailer calendar and stock manually'),
 ('Steel City restocks','https://www.steelcitycollectibles.com/back-in-stock','Open retailer restock page manually'),
 ('Target sports cards','https://www.target.com/c/football-trading-cards-sports-toys-games/-/N-34cuf','Stock may depend on location; open and check manually'),
 ("Dave & Adam's","https://www.dacardworld.com/","Open merchant and use official stock alerts"),
 ('Blowout Cards','https://www.blowoutcards.com/','Open merchant manually'),
 ('Walmart','https://www.walmart.com/','Check seller and delivery ZIP manually'),
 ('Best Buy','https://www.bestbuy.com/','Verify current local store inventory manually'),
 ('GameStop','https://www.gamestop.com/','Verify availability and exact SKU manually'),
 ('SerializedReports sports release subscription','https://serializedreports.com/releases/sports','Supplemental calendar; dates provisional and need manufacturer confirmation')
]
STOCK={'in_stock','out_of_stock','preorder','unknown','backorder'}
FORMATS={'hobby box','jumbo hobby box','mega box','blaster/value box','hanger box','fat/value pack','retail box','sealed case','sealed pack','collector kit','tin','complete set','other exact sealed format'}
SPORTS={'football','basketball','baseball','hockey','soccer','pokemon','other'}
TERMS={'www.topps.com':'https://www.topps.com/pages/terms-of-use','www.target.com':'https://www.target.com/c/terms-conditions/-/N-4sr7l','www.steelcitycollectibles.com':'https://www.steelcitycollectibles.com/terms-conditions'}
def now():return datetime.now(timezone.utc).isoformat()
def db(path=DB):
    c=sqlite3.connect(path,timeout=8)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript('''
      CREATE TABLE IF NOT EXISTS watches(id TEXT PRIMARY KEY,product TEXT NOT NULL,sport TEXT NOT NULL,format TEXT NOT NULL,identifier TEXT NOT NULL,merchant TEXT NOT NULL,source_url TEXT NOT NULL,limit_cents INTEGER,created TEXT NOT NULL,UNIQUE(product,format,identifier,source_url));
      CREATE TABLE IF NOT EXISTS observations(id INTEGER PRIMARY KEY AUTOINCREMENT,watch_id TEXT NOT NULL REFERENCES watches(id),checked TEXT NOT NULL,stock TEXT NOT NULL,price_cents INTEGER,currency TEXT NOT NULL,shipping_cents INTEGER,tax_cents INTEGER,exact_match INTEGER NOT NULL,evidence_type TEXT NOT NULL,release_date TEXT,release_time TEXT,release_timezone TEXT,release_url TEXT,notes TEXT,restock INTEGER NOT NULL DEFAULT 0);
      CREATE INDEX IF NOT EXISTS observation_watch ON observations(watch_id,id);
      CREATE TABLE IF NOT EXISTS feeds(name TEXT PRIMARY KEY,checked TEXT NOT NULL,success INTEGER NOT NULL,status TEXT NOT NULL,items TEXT NOT NULL);
    ''')
    return c
def val(p,k,n=200,required=False):
    v=p.get(k,'')
    if not isinstance(v,str):raise ValueError('Invalid '+k)
    v=v.strip()
    if len(v)>n or any(ord(x)<32 for x in v):raise ValueError('Invalid '+k)
    if required and not v:raise ValueError('Enter '+k)
    return v
def valid_url(v):
    u=urlsplit(v)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443) or u.fragment or len(v)>1500:
        raise ValueError('Use a normal public HTTPS product/source URL.')
    # Manual links are not remotely opened by this service. Reject local/private URLs and query credentials.
    if not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}',u.hostname,re.I) or u.hostname.endswith(('.local','.internal','.localhost')) or re.search(r'(token|password|key|secret|auth)=',u.query,re.I):
        raise ValueError('Use a public source URL without credentials.')
    return v
def cents(v):
    if v is None or v=='':return None
    if isinstance(v,bool):raise ValueError('Invalid amount')
    try:
        d=Decimal(str(v))
        if not d.is_finite() or d<0 or d>1000000 or d.quantize(Decimal('.01'))!=d:raise ValueError('Use a nonnegative price with at most two decimals.')
        return int(d*100)
    except InvalidOperation:raise ValueError('Invalid price.')
def ident(v):
    # Prefer GTIN/UPC; manufacturer SKU is allowed if its authenticity is checked by owner.
    s=re.sub(r'[ -]','',v).upper()
    if s and not re.fullmatch(r'[A-Z0-9]{5,40}',s):raise ValueError('Enter a manufacturer SKU or UPC, not seller-specific listing ID.')
    if s.isdigit() and len(s) in (8,12,13,14):
        # Standard GTIN check digit.
        calc=sum(int(x)*(3 if i%2==0 else 1) for i,x in enumerate(reversed(s[:-1])))
        if (10-calc%10)%10!=int(s[-1]):raise ValueError('UPC/GTIN check digit invalid.')
        s=s.zfill(14)
    return s
def add_watch(p,c):
    product=val(p,'product',180,True);sport=val(p,'sport',30,True);fmt=val(p,'format',40,True)
    if sport not in SPORTS or fmt not in FORMATS:raise ValueError('Choose sport and exact sealed format.')
    identifier=ident(val(p,'identifier',60));url=valid_url(val(p,'source_url',1500,True))
    merchant=val(p,'merchant',80,True);limit=cents(p.get('limit'))
    row_id=uuid.uuid4().hex
    try:c.execute('INSERT INTO watches VALUES (?,?,?,?,?,?,?,?,?)',(row_id,product,sport,fmt,identifier,merchant,url,limit,now()))
    except sqlite3.IntegrityError:raise ValueError('That exact product/source is already watched.')
    c.commit();return row_id
def capture(p,c,kind='owner_observed'):
    wid=val(p,'id',32,True);w=c.execute('SELECT * FROM watches WHERE id=?',(wid,)).fetchone()
    if not w:raise ValueError('Watch not found.')
    stock=val(p,'stock',30,True)
    if stock not in STOCK:raise ValueError('Choose stock status.')
    price=cents(p.get('price'));shipping=cents(p.get('shipping'));tax=cents(p.get('tax'))
    currency=val(p,'currency',3).upper() or 'USD'
    if currency not in {'USD','CAD','GBP','EUR'}:raise ValueError('Choose a supported currency.')
    exact=p.get('exact_match') is True
    # Never rank a claimed price without source, date and exact product verification.
    if stock=='in_stock' and (price is None or not exact):raise ValueError('To record in-stock, enter displayed price and verify exact product/format.')
    release=val(p,'release_date',10);rtime=val(p,'release_time',5);tz=val(p,'release_timezone',80);rurl=val(p,'release_url',1500)
    if release:
        date.fromisoformat(release)
        if not rurl:raise ValueError('A release date requires a source URL.')
        rurl=valid_url(rurl)
    elif rtime or tz or rurl:raise ValueError('Enter release date before source/time.')
    if rtime:
        datetime.strptime(rtime,'%H:%M')
        if not tz:raise ValueError('A release time requires source timezone; otherwise leave time blank.')
        try:ZoneInfo(tz)
        except Exception:raise ValueError('Enter a valid timezone, such as America/New_York.')
    elif tz:raise ValueError('Do not assign timezone to a date-only source.')
    checked=now()
    last=c.execute("SELECT stock FROM observations WHERE watch_id=? AND stock!='unknown' AND exact_match=1 ORDER BY id DESC LIMIT 1",(wid,)).fetchone()
    restock=stock=='in_stock' and exact and bool(last and last['stock']=='out_of_stock')
    c.execute('INSERT INTO observations(watch_id,checked,stock,price_cents,currency,shipping_cents,tax_cents,exact_match,evidence_type,release_date,release_time,release_timezone,release_url,notes,restock) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(wid,checked,stock,price,currency,shipping,tax,int(exact),kind,release or None,rtime or None,tz or None,rurl or None,val(p,'notes',300),int(restock)))
    c.commit()
    return {'restock':restock,'status':'Saved local source observation; no purchase or stock reservation.'}
def view(c):
    watches=[dict(w) for w in c.execute('SELECT * FROM watches ORDER BY created DESC')]
    cutoff=(datetime.now(timezone.utc)-timedelta(hours=24)).isoformat()
    groups={}
    for w in watches:
        obs=c.execute('SELECT * FROM observations WHERE watch_id=? ORDER BY id DESC LIMIT 1',(w['id'],)).fetchone()
        w['latest']=dict(obs) if obs else None
        w['history']=[dict(o) for o in c.execute('SELECT checked,stock,price_cents,currency,restock,evidence_type FROM observations WHERE watch_id=? ORDER BY id DESC LIMIT 8',(w['id'],))]
        w['compare_eligible']=bool(obs and w['identifier'] and obs['stock']=='in_stock' and obs['price_cents'] is not None and obs['exact_match'] and obs['evidence_type']=='owner_observed' and obs['checked']>=cutoff)
        w['alert']=bool(w['compare_eligible'] and (obs['restock'] or (w['limit_cents'] is not None and obs['currency']=='USD' and obs['price_cents']<=w['limit_cents'])))
        if w['compare_eligible']:
            # Exact normalized UPC/manufacturer SKU and format, same currency.
            g=(w['identifier'],w['format'],obs['currency'])
            groups.setdefault(g,[]).append((obs['price_cents'],w))
    comparisons=[]
    for (identifier,fmt,curr),eligible in groups.items():
        eligible.sort(key=lambda x:(x[0],x[1]['merchant']))
        lowest=eligible[0][0]
        same_name=len({re.sub(r'[^a-z0-9]','',x[1]['product'].lower()) for x in eligible})==1
        # Conflicting name is a separate QA warning; don't assert comparisons.
        if same_name:
            comparisons.append({'identifier':identifier,'format':fmt,'currency':curr,'product':eligible[0][1]['product'],'lowest_price_cents':lowest,'lowest_ids':[w['id'] for p,w in eligible if p==lowest],'offers':len(eligible),'qa':'Exact identifier, format, name, currency, in-stock, owner-confirmed source checked within 24h. Shipping/tax excluded.'})
        else:
            comparisons.append({'identifier':identifier,'format':fmt,'currency':curr,'product':'Conflicting product names','lowest_price_cents':None,'lowest_ids':[],'offers':len(eligible),'qa':'NEEDS REVIEW: identical identifier has conflicting product names; no lowest price calculated.'})
    feeds=[dict(f)|{'items':json.loads(f['items'])} for f in c.execute('SELECT * FROM feeds ORDER BY name')]
    return {'watches':watches,'comparisons':comparisons,'feeds':feeds,'sources':SOURCE_LINKS,'provider_slots':[{'provider':'CardSight AI release calendar','docs':'https://play.cardsight.ai/endpoints/release-calendar','status':'Optional; authorized API key required, not configured'},{'provider':'Best Buy Products/Stores','docs':'https://developer.bestbuy.com/apis','status':'Optional; authorized API key required, not configured'},{'provider':'eBay Browse active listings','docs':'https://developer.ebay.com/api-docs/buy/browse/basics/overview.html','status':'Optional; authorized app token and production access required, not configured'}],'subscriptions':[{'url':CATALOG,'permission':'Public sports .ics subscription advertised by provider on https://serializedreports.com/releases/sports; robots checked, supplemental dates only.'},{'url':PANINI,'permission':'Published RSS syndication feed for official Panini blog; robots checked, only titles, publication date and links retained.'}],'manual_only_terms':TERMS,'scheduler':'No automatic retailer polling enabled. Refresh published release feeds manually; owner source checks or authorized supplier feeds required for stock.', 'qa':'Source evidence only. Owner observations are not independent real-time website confirmations. No cart, login or orders. Never mix formats. Prices are item-only; shipping/tax are shown separately if known.'}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
def retrieve(url):
    # Exactly these published subscription endpoints, not arbitrary product or account URLs.
    if url not in (CATALOG,PANINI):raise ValueError('Only listed public subscription feeds may be fetched.')
    u=urlsplit(url);op=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=verified_context()),NoRedirect())
    headers={'User-Agent':'AppleDappleHQ/1.0 (local release feed reader)','Accept':'text/calendar, application/rss+xml, text/xml, text/plain'}
    robot_url='https://'+u.hostname+'/robots.txt'
    try:
        with op.open(urllib.request.Request(robot_url,headers=headers),timeout=12) as r:
            robots=r.read(200001)
            if len(robots)>200000:raise ValueError('Robots file too large')
        rp=urllib.robotparser.RobotFileParser();rp.set_url(robot_url);rp.parse(robots.decode('utf-8','replace').splitlines())
        if not rp.can_fetch('AppleDappleHQ',url):raise ValueError('Source robots policy does not allow automatic feed reading.')
    except urllib.error.HTTPError as e:
        if e.code!=404:raise ValueError('Source robots could not be verified; no feed access attempted.')
        # RSS intended for subscription; no explicit robots file (404) is not a disallow.
    with op.open(urllib.request.Request(url,headers=headers),timeout=15) as r:
        data=r.read(1000001)
        if len(data)>1000000:raise ValueError('Feed exceeded size limit.')
        return data.decode('utf-8','strict')
def calendar_items(text):
    if 'BEGIN:VCALENDAR' not in text[:200]:raise ValueError('Source calendar not returned.')
    # iCal line unfolding; event source dates are expressly published, not manufacturer-confirmed automatically.
    text=re.sub(r'\r?\n[ \t]','',text)
    items=[]
    for chunk in text.split('BEGIN:VEVENT')[1:]:
        chunk=chunk.split('END:VEVENT',1)[0]
        fields={}
        for line in chunk.splitlines():
            if ':' not in line:continue
            k,v=line.split(':',1);fields[k]=v.replace('\\,',',').replace('\\;', ';').replace('\\n',' ')
        start=next(((k,v) for k,v in fields.items() if k.startswith('DTSTART')),None)
        if not start or not fields.get('SUMMARY'):continue
        k,d=start
        try:
            day=datetime.strptime(d[:8],'%Y%m%d').date()
        except ValueError:continue
        if not date.today()-timedelta(days=30)<=day<=date.today()+timedelta(days=180):continue
        stamp=None;tz=None
        if len(d)>8:
            try:
                stamp=datetime.strptime(d[9:15],'%H%M%S').strftime('%H:%M:%S')
                tz='UTC' if d.endswith('Z') else (k.split('TZID=',1)[1].split(';')[0] if 'TZID=' in k else None)
            except ValueError:pass
        try:url=valid_url(fields.get('URL',''))
        except Exception:url='https://serializedreports.com/releases/sports'
        items.append({'product':fields['SUMMARY'][:180],'release_date':day.isoformat(),'release_time':stamp,'release_timezone':tz,'source_url':url,'source_note':fields.get('DESCRIPTION','')[:200], 'confidence':'Supplemental calendar; verify with manufacturer. Dates subject to change.'})
    return sorted(items,key=lambda x:x['release_date'])[:120]
def rss_items(text):
    if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():raise ValueError('Unsupported RSS document.')
    root=ET.fromstring(text)
    rows=[]
    for item in root.findall('./channel/item')[:20]:
        try:url=valid_url(item.findtext('link',''))
        except Exception:continue
        rows.append({'title':item.findtext('title','')[:180], 'published':item.findtext('pubDate','')[:80], 'source_url':url,'confidence':'Official Panini news publication; not a release date.'})
    return rows
def refresh(c,force=False):
    if not LOCK.acquire(False):raise ValueError('Feed refresh is already running.')
    try:
        for name,url,parse in [('Sports release calendar',CATALOG,calendar_items),('Panini official news',PANINI,rss_items)]:
            row=c.execute('SELECT * FROM feeds WHERE name=?',(name,)).fetchone()
            if row and datetime.fromisoformat(row['checked'])>datetime.now(timezone.utc)-timedelta(minutes=30) and not force:continue
            try:
                items=parse(retrieve(url))
                if not items:raise ValueError('No usable source entries.')
                result=(name,now(),1,'Published feed retrieved; item dates are not automatically manufacturer-confirmed.',json.dumps(items))
            except Exception:
                result=(name,now(),0,'Refresh unavailable; cached list if shown is stale. Review the official source manually.',row['items'] if row else '[]')
            c.execute('INSERT OR REPLACE INTO feeds VALUES (?,?,?,?,?)',result);c.commit()
    finally:LOCK.release()
    return view(c)
def handle(payload,path=DB):
    from product_sourcing import handle_product
    return handle_product(payload,path)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('operation',choices=['view','refresh']);args=a.parse_args()
    print(json.dumps(handle({'operation':args.operation}),ensure_ascii=False))
