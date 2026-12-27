"""Read-only public market data. No authenticated trading, orders, bets, or account access."""
import urllib.request,urllib.parse,json,datetime,re,decimal,time,threading
BASE='https://external-api.kalshi.com/trade-api/v2'
LOCK=threading.Lock()
_CACHE={}
def ts():return datetime.datetime.now(datetime.timezone.utc).isoformat()
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**k):return None
from tls_context import verified_context
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=verified_context()))
def fetch(path,params):
 if path not in ('/series','/markets') and not re.fullmatch(r'/markets/[A-Z0-9_.-]{1,100}',path):raise ValueError('Only public read-only market endpoints are allowed.')
 url=BASE+path+('?' + urllib.parse.urlencode(params) if params else '')
 with LOCK:
  cached=_CACHE.get(url)
  if cached and time.monotonic()-cached[0]<20:return cached[1],cached[2]
 req=urllib.request.Request(url,headers={'User-Agent':'AppleDapple-HQ/1.0 (read-only research)','Accept':'application/json'},method='GET')
 with OPENER.open(req,timeout=15) as r:data=json.loads(r.read(16_000_000))
 fetched=ts()
 with LOCK:
  if len(_CACHE)>100:_CACHE.clear()
  _CACHE[url]=(time.monotonic(),data,fetched)
 return data,fetched
def market_fields(m):
 keys=('ticker','event_ticker','title','subtitle','yes_sub_title','no_sub_title','status','close_time','updated_time','yes_bid_dollars','yes_ask_dollars','no_bid_dollars','no_ask_dollars','last_price_dollars','volume_fp','volume_24h_fp','open_interest_fp')
 out={k:m.get(k) for k in keys if k in m}
 try:
  bid=decimal.Decimal(str(m['yes_bid_dollars']));ask=decimal.Decimal(str(m['yes_ask_dollars']))
  if bid.is_finite() and ask.is_finite() and 0<=bid<=ask<=1:out['yes_spread_dollars']=str(ask-bid)
 except (KeyError,ValueError,decimal.InvalidOperation):pass
 if 'rules_primary' in m:out['rules_primary']=str(m['rules_primary'])[:1200]
 return out
def snapshot(p):
 mode=p.get('mode','markets')
 if mode=='series':
  cat=p.get('category','Sports');q=str(p.get('query','')).strip().casefold()[:70]
  if cat not in ('Sports','Economics','Politics','Weather','Crypto','Financials','Entertainment',''):raise ValueError('Select a supported market category.')
  data,fetched=fetch('/series',{'category':cat} if cat else {})
  rows=[{'ticker':x.get('ticker'),'title':x.get('title'),'category':x.get('category')} for x in data.get('series',[]) if not q or q in (str(x.get('title',''))+' '+str(x.get('ticker',''))).casefold()]
  return {'source':'Kalshi public series API','fetched_utc':fetched,'count':len(rows),'series':rows[:30],'note':'Series are templates, not necessarily open markets.'}
 if mode=='market':
  ticker=str(p.get('ticker','')).upper()
  if not re.fullmatch(r'[A-Z0-9_.-]{1,100}',ticker):raise ValueError('Enter exact public market ticker.')
  data,fetched=fetch('/markets/'+ticker,{})
  rows=[data['market']] if data.get('market') else []
 else:
  params={'limit':min(25,max(1,int(p.get('limit',10)))),'status':'open'}
  ticker=str(p.get('series_ticker','')).strip().upper()
  if ticker:
   if not re.fullmatch(r'[A-Z0-9_.-]{1,100}',ticker):raise ValueError('Use exact series ticker from official series list.')
   params['series_ticker']=ticker
  data,fetched=fetch('/markets',params);rows=data.get('markets',[])
 return {'source':'Kalshi public production market API','fetched_utc':fetched,'markets':[market_fields(m) for m in rows],'cursor':data.get('cursor',''),'note':'Real exchange quotes, not guaranteed probabilities or sportsbook lines. No live execution, no account access. Verify market rules and current prices independently.'}
def evidence_for(task,role):
 t=task.lower();ticker=re.search(r'\bKX[A-Z0-9_.-]{3,90}\b',task)
 if ticker:return snapshot({'mode':'market','ticker':ticker.group(0)})
 # Do not transmit user's text; query only a fixed league name or public endpoint.
 sports={'NFL':'KXNFLGAME','NBA':'KXNBAGAME','NHL':'KXNHLGAME','MLB':'KXMLBGAME'}
 for league,series in sports.items():
  if league.lower() in t:
   return snapshot({'series_ticker':series,'limit':8})
 if 'sports' in t or 'sports' in role.lower():
  return snapshot({'mode':'series','category':'Sports','query':''})
 return snapshot({'limit':8})
