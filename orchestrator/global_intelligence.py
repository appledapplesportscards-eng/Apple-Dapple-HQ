"""Official public NWS weather + radar data. No browser GPS, saved location, API key or arbitrary URL fetch."""
import base64, datetime as dt, json, math, pathlib, re, struct, threading, time
import urllib.parse as parse
import urllib.request as req
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from tls_context import verified_context
API='https://api.weather.gov'
RADAR='https://opengeo.ncep.noaa.gov/geoserver/conus/conus_bref_qcd/ows'
BORDERS='https://mapservices.weather.noaa.gov/static/rest/services/nws_reference_maps/nws_reference_map/MapServer/export'
SOURCES={'forecast':'https://www.weather.gov/documentation/services-web-api','radar':'https://radar.weather.gov/','gis':'https://www.weather.gov/gis/cloudgiswebservices'}
# Fixed approximate city centers, never a device position or residential address.
PLACES={'bangor':('Bangor, ME',44.80,-68.77),'hampden':('Hampden, ME',44.74,-68.84),'boston':('Boston, MA',42.36,-71.06),'newyork':('New York, NY',40.71,-74.01),'orlando':('Orlando, FL',28.54,-81.38),'miami':('Miami, FL',25.76,-80.19),'chicago':('Chicago, IL',41.88,-87.63),'denver':('Denver, CO',39.74,-104.99),'seattle':('Seattle, WA',47.61,-122.33),'losangeles':('Los Angeles, CA',34.05,-118.24)}
HOSTS={'api.weather.gov','opengeo.ncep.noaa.gov','mapservices.weather.noaa.gov'}
CACHE={}; CACHE_LOCK=threading.Lock(); REQUEST_LOCK=threading.Lock()
NOW=lambda:dt.datetime.now(dt.timezone.utc)
class NoRedirect(req.HTTPRedirectHandler):
 def redirect_request(self,r,fp,code,msg,h,newurl):
  # Official API may redirect active alerts internally; never leave exact approved HTTPS hosts.
  p=parse.urlsplit(newurl)
  if p.scheme!='https' or p.hostname not in HOSTS or p.port not in (None,443) or p.username or p.password:raise ValueError('Unapproved redirect')
  return super().redirect_request(r,fp,code,msg,h,newurl)
def fetch(url,ttl=300,max_stale=3600,kind='json'):
 p=parse.urlsplit(url)
 if p.scheme!='https' or p.hostname not in HOSTS or p.port not in (None,443) or p.username or p.password:raise ValueError('Unapproved official source')
 with CACHE_LOCK:
  old=CACHE.get(url)
 if old and time.monotonic()-old[0]<ttl:
  return old[2],old[1],False
 try:
  opener=req.build_opener(NoRedirect(),req.HTTPSHandler(context=verified_context()))
  r=req.Request(url,headers={'User-Agent':'Apple-Enterprises-HQ/1.0 (local weather dashboard)','Accept':'application/geo+json' if kind=='json' else 'image/png' if kind=='png' else 'text/xml'})
  with opener.open(r,timeout=9) as f:
   raw=f.read(3_000_001); content=f.headers.get('Content-Type','')
   if len(raw)>3_000_000:raise ValueError('Source response too large')
  if kind=='json':data=json.loads(raw)
  elif kind=='xml':data=raw
  else:
   if not content.startswith('image/png') or not raw.startswith(b'\x89PNG\r\n\x1a\n') or len(raw)<33:raise ValueError('Radar/image not a PNG')
   w,h=struct.unpack('>II',raw[16:24])
   if not (1<=w<=1600 and 1<=h<=1600):raise ValueError('Invalid image dimensions')
   data=base64.b64encode(raw).decode()
  stamp=NOW().isoformat()
  with CACHE_LOCK:
   if len(CACHE)>=96:
    CACHE.pop(min(CACHE,key=lambda k:CACHE[k][0]),None)
   CACHE[url]=(time.monotonic(),stamp,data)
  return data,stamp,False
 except Exception:
  if old and time.monotonic()-old[0]<=max_stale:return old[2],old[1],True
  raise RuntimeError('Official source unavailable or connection failed')
def api_url(url,path):
 p=parse.urlsplit(str(url))
 if p.scheme!='https' or p.hostname!='api.weather.gov' or p.port not in (None,443) or p.username or p.password or p.query or p.fragment or not re.fullmatch(path,p.path):raise ValueError('Unexpected NWS discovery link')
 return str(url)
def age_minutes(value):
 try:
  t=dt.datetime.fromisoformat(str(value).replace('Z','+00:00'))
  return round((NOW()-t).total_seconds()/60,1)
 except Exception:return None
def field(x,n):
 v=x.get(n,{})
 return v.get('value') if isinstance(v,dict) else None
def c_to_f(x): return round(x*9/5+32,1) if isinstance(x,(int,float)) and math.isfinite(x) else None
def kmh_to_mph(x):return round(x/1.609344,1) if isinstance(x,(int,float)) and math.isfinite(x) else None
def issue(url,fn,ttl=300,stale=7200):
 try:
  d,ts,old=fetch(url,ttl,stale)
  result=fn(d);return {'state':'stale' if old else 'current','retrieved_utc':ts,'source':url,**result}
 except Exception:return {'state':'unavailable','source':url,'error':'Official feed unavailable; no estimate substituted.'}
def forecast(d,hourly=False):
 p=d['properties'];rows=[]
 for x in p.get('periods',[])[:18 if hourly else 14]:
  r={k:x.get(k) for k in ['name','startTime','endTime','temperature','temperatureUnit','windSpeed','windDirection','shortForecast']}
  r['precipitationProbability']=field(x,'probabilityOfPrecipitation')
  if not hourly:r['detailedForecast']=x.get('detailedForecast','')
  rows.append(r)
 if not rows:raise ValueError('No forecast periods')
 return {'updated_utc':p.get('updateTime') or p.get('generatedAt'),'periods':rows}
def alerts(d):
 rows=[]
 for f in d.get('features',[])[:100]:
  p=f.get('properties',{});rows.append({k:p.get(k) for k in ['event','severity','urgency','headline','effective','expires','ends','instruction','description']})
 if not isinstance(d.get('features'),list):raise ValueError('Invalid alert result')
 return {'alerts':rows,'count':len(d['features']),'updated_utc':d.get('updated')}
def observation(url):
 try:
  d,ts,old=fetch(url,3600,86400); features=d.get('features',[])
  for f in features[:3]:
   p=f.get('properties',{});sid=p.get('stationIdentifier')
   if not isinstance(sid,str) or not re.fullmatch('[A-Z0-9]{3,12}',sid):continue
   u=f'{API}/stations/{sid}/observations/latest'
   result=issue(u,lambda d:{'station':sid,'station_name':p.get('name'),'observed_utc':d['properties'].get('timestamp'),'temperature_f':c_to_f(field(d['properties'],'temperature')),'dewpoint_f':c_to_f(field(d['properties'],'dewpoint')),'humidity_percent':field(d['properties'],'relativeHumidity'),'wind_mph':kmh_to_mph(field(d['properties'],'windSpeed')),'wind_direction_degrees':field(d['properties'],'windDirection'),'conditions':d['properties'].get('textDescription')},300,7200)
   if result['state']!='unavailable' and result.get('observed_utc'):
    if old or age_minutes(result['observed_utc']) is None or age_minutes(result['observed_utc'])>120:result['state']='stale'
    return result
 except Exception:pass
 return {'state':'unavailable','source':url,'error':'Nearby station observation unavailable.'}
def radar(lat,lon):
 q=lambda base,params:base+'?'+parse.urlencode(params)
 try:
  caps=q(RADAR,dict(service='WMS',request='GetCapabilities',version='1.3.0'))
  raw,ts,old=fetch(caps,180,7200,'xml')
  tree=ET.fromstring(raw)
  layer=next(x for x in tree.findall('.//{*}Layer') if x.findtext('{*}Name')=='conus_bref_qcd')
  stamp=layer.find('{*}Dimension').get('default')
  if age_minutes(stamp) is None:raise ValueError('Missing radar image time')
  bbox=[round(lon-3,3),round(lat-1.8,3),round(lon+3,3),round(lat+1.8,3)]
  box=','.join(map(str,bbox));size=(700,420)
  mapurl=q(RADAR,dict(service='WMS',version='1.1.1',request='GetMap',layers='conus_bref_qcd',styles='',srs='EPSG:4326',bbox=box,width=size[0],height=size[1],format='image/png',transparent='true',time=stamp))
  pic,rt,rold=fetch(mapurl,180,7200,'png')
  legend=None; borders=None
  legendurl=q(RADAR,dict(service='WMS',version='1.0.0',request='GetLegendGraphic',layer='conus_bref_qcd',format='image/png'))
  borderurl=q(BORDERS,dict(bbox=box,bboxSR=4326,imageSR=4326,size='700,420',format='png32',transparent='true',layers='show:3',f='image'))
  try:legend=fetch(legendurl,86400,86400,'png')[0]
  except Exception:pass
  try:borders=fetch(borderurl,86400,86400,'png')[0]
  except Exception:pass
  return {'state':'stale' if old or rold or age_minutes(stamp)>20 else 'current','retrieved_utc':rt,'radar_utc':stamp,'source':mapurl,'capabilities_url':caps,'legend_source':legendurl,'border_source':borderurl,'bbox':bbox,'map_png':pic,'legend_png':legend,'border_png':borders,'coverage_note':'CONUS base reflectivity mosaic; transparent pixels may mean no visible echo, no coverage, or unavailable observations. Not a precipitation forecast.'}
 except Exception:return {'state':'unavailable','source':SOURCES['radar'],'error':'Official radar unavailable. Open NWS Radar directly.'}
def snapshot(payload):
 if not isinstance(payload,dict) or set(payload)!={'place'} or payload.get('place') not in PLACES:raise ValueError('Choose a listed coarse municipal example. No GPS or address accepted.')
 name,lat,lon=PLACES[payload['place']]
 if not REQUEST_LOCK.acquire(False):return {'status':'busy','message':'Weather request already running. Try again shortly.'}
 try:
  pointurl=f'{API}/points/{lat:.2f},{lon:.2f}'
  alerturl=f'{API}/alerts/active?point={lat:.2f},{lon:.2f}'
  result={'status':'partial','location':name,'latitude':lat,'longitude':lon,'scope':'Coarse public city center only. US NWS coverage. Not device location.','sources':SOURCES}
  with ThreadPoolExecutor(max_workers=3) as ex:
   r_future=ex.submit(radar,lat,lon);a_future=ex.submit(issue,alerturl,alerts,120,1800)
   try:
    d,ts,old=fetch(pointurl,3600,86400);p=d['properties']
    result['point']={'source':pointurl,'retrieved_utc':ts,'state':'stale' if old else 'current','timezone':p.get('timeZone')}
    f=api_url(p.get('forecast'),r'/gridpoints/[A-Z0-9]{3}/\d+,\d+/forecast')
    h=api_url(p.get('forecastHourly'),r'/gridpoints/[A-Z0-9]{3}/\d+,\d+/forecast/hourly')
    st=api_url(p.get('observationStations'),r'/gridpoints/[A-Z0-9]{3}/\d+,\d+/stations')
    fs=ex.submit(issue,f,forecast,300,43200);hs=ex.submit(issue,h,lambda d:forecast(d,True),300,43200);os=ex.submit(observation,st)
    result.update(forecast=fs.result(),hourly=hs.result(),observation=os.result())
    for key in ('forecast','hourly'):
     feed=result[key]
     if feed['state']=='current' and (old or age_minutes(feed.get('updated_utc')) is None or age_minutes(feed.get('updated_utc'))>720):feed['state']='stale'
   except Exception:result['point']={'source':pointurl,'state':'unavailable','error':'NWS points or forecast discovery unavailable.'}
   result['alerts']=a_future.result();result['radar']=r_future.result()
  keys=('forecast','hourly','observation','alerts','radar')
  for key in keys:result.setdefault(key,{'state':'unavailable','error':'Feed unavailable.'})
  result['status']='current' if all(result[k]['state']=='current' for k in keys) else 'partial'
  result['qa']={'reviewer':'Official-source / timestamp verifier','checks':{k:result[k]['state'] for k in keys},'note':'Official NOAA responses only; missing feeds marked unavailable, aged or failed refreshes marked stale. Not emergency monitoring; follow official alerts.'}
  return result
 finally:REQUEST_LOCK.release()
if __name__=='__main__':
 print(json.dumps(snapshot(json.load(__import__('sys').stdin)),ensure_ascii=False))
