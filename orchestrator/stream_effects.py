"""Local OBS FX control. Existing password used in-memory, never printed or stored here."""
import pathlib,json,time,sys,os,uuid,base64,re
import obsws_python
ROOT=pathlib.Path(__file__).resolve().parents[1];D=ROOT/'obs_assets/effects'
MANIFEST=D/'manifest.json';STATE=D/'state.json'
BROWSER='ADS FX • Animated GIFs';AUDIO='ADS FX • Soundboard';IMAGE='ADS FX • Reaction GIF'
BROWSER_URL='http://127.0.0.1:8766/stream-fx-overlay'
def client():
 p=pathlib.Path.home()/'Library/Application Support/obs-studio/plugin_config/obs-websocket/config.json'
 cfg=json.loads(p.read_text())
 if not cfg.get('server_enabled') or not cfg.get('auth_required') or not cfg.get('server_password'):raise ValueError('Authenticated OBS WebSocket is not enabled.')
 return obsws_python.ReqClient(host='127.0.0.1',port=int(cfg['server_port']),password=cfg['server_password'],timeout=5)
def write_json(p,d):
 t=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp');t.write_text(json.dumps(d));os.replace(t,p)
def state(kind=None):
 event={'effect':kind,'id':uuid.uuid4().hex,'expires_ms':int(time.time()*1000)+2100 if kind else 0};write_json(STATE,event);return event
def status(c):
 scenes=c.get_scene_list();inputs=c.get_input_list().inputs
 names={i['inputName'] for i in inputs};scene=scenes.current_program_scene_name
 return {'connected':True,'scene':scene,'scenes':[s['sceneName'] for s in scenes.scenes],'live':c.get_stream_status().output_active,'recording':c.get_record_status().output_active,'effects_sources_present':IMAGE in names and AUDIO in names}
def setup(c):
 s=status(c)
 if s['live'] or s['recording']:raise ValueError('Stop streaming/recording before first-time effects setup.')
 scene=s['scene'];existing={i['inputName']:i for i in c.get_input_list().inputs}
 if IMAGE not in existing:
  c.create_input(scene,IMAGE,'image_source',{'file':str(D/'blank.png'),'unload':False},True)
  item_id=c.get_scene_item_id(scene,IMAGE).scene_item_id
  c.set_scene_item_transform(scene,item_id,{'positionX':60.0,'positionY':620.0,'scaleX':1.6,'scaleY':1.6,'alignment':5})
 elif pathlib.Path(c.get_input_settings(IMAGE).input_settings.get('file','')).parent!=D:
  raise ValueError('Existing FX image source differs; not changed.')
 # Disable our initial browser-based source, which did not render reliably in OBS.
 if BROWSER in existing and c.get_input_settings(BROWSER).input_settings.get('url')==BROWSER_URL:
  item=c.get_scene_item_id(scene,BROWSER).scene_item_id
  c.set_scene_item_enabled(scene,item,False)
 if AUDIO not in existing:
  c.create_input(scene,AUDIO,'ffmpeg_source',{'is_local_file':True,'local_file':str(D/'silence.wav'),'looping':False,'restart_on_activate':False,'clear_on_media_end':True,'close_when_inactive':False},True)
  c.set_input_volume(AUDIO,vol_db=-12)
 else:
  f=c.get_input_settings(AUDIO).input_settings.get('local_file','')
  if pathlib.Path(f).parent!=D:raise ValueError('Existing FX soundboard source differs; not changed.')
 for n in (IMAGE,AUDIO):
  item_id=c.get_scene_item_id(scene,n).scene_item_id
  if not c.get_scene_item_enabled(scene,item_id).scene_item_enabled:c.set_scene_item_enabled(scene,item_id,True)
 state()
 return {**status(c),'status':'Both effects sources created/verified; silent and transparent until you trigger an effect.'}
def trigger(c,p):
 effect=p.get('effect');m=json.loads(MANIFEST.read_text())
 if effect not in m:raise ValueError('Choose a listed effect.')
 if p.get('confirm')!='PLAY EFFECT':raise ValueError('Click an effect in the local panel.')
 s=status(c)
 if not s['effects_sources_present']:raise ValueError('Run Install FX Sources first.')
 if not c.get_scene_item_enabled(s['scene'],c.get_scene_item_id(s['scene'],IMAGE).scene_item_id).scene_item_enabled:raise ValueError('FX overlay disabled in this scene.')
 if not c.get_scene_item_enabled(s['scene'],c.get_scene_item_id(s['scene'],AUDIO).scene_item_id).scene_item_enabled:raise ValueError('FX soundboard disabled in this scene.')
 c.set_input_settings(IMAGE,{'file':str(D/'blank.png')},True)
 c.set_input_settings(IMAGE,{'file':str(D/m[effect]['gif'])},True)
 a=D/m[effect]['sound']
 c.set_input_settings(AUDIO,{'local_file':str(a),'looping':False,'restart_on_activate':False},True)
 c.trigger_media_input_action(AUDIO,'OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART')
 evt=state(effect)
 return {'status':'Triggered '+m[effect]['label'],'live':s['live'],'effect':effect,'event_id':evt['id']}
def import_gif(p):
 if p.get('rights_confirmed') is not True:raise ValueError('Confirm you own or have permission to use the GIF on your business stream.')
 from PIL import Image
 import io
 name=str(p.get('name','')).strip()[:50]
 if not name:raise ValueError('Enter an effect name.')
 raw=base64.b64decode(p.get('gif',''),validate=True)
 if len(raw)>650000 or not raw.startswith((b'GIF87a',b'GIF89a')):raise ValueError('GIF file under 650 KB required.')
 im=Image.open(io.BytesIO(raw));n=im.n_frames
 if im.width*im.height>1600000 or n>200 or n*im.width*im.height>40000000:raise ValueError('GIF dimensions or frame count too large.')
 for j in range(n):im.seek(j);im.load()
 k='custom-'+uuid.uuid4().hex[:12];(D/(k+'.gif')).write_bytes(raw)
 m=json.loads(MANIFEST.read_text());m[k]={'label':name,'gif':k+'.gif','sound':'silence.wav','duration_ms':2000,'origin':'Owner-provided GIF; rights confirmed by owner'}
 write_json(MANIFEST,m);return {'status':'GIF added','effect':k}
if __name__=='__main__':
 try:
  p=json.load(sys.stdin);op=p.get('operation','status')
  if op=='import':result=import_gif(p)
  else:
   c=client()
   if op=='status':result=status(c)
   elif op=='setup':result=setup(c)
   elif op=='trigger':result=trigger(c,p)
   elif op=='clear':
    event_id=p.get('event_id')
    current=json.loads(STATE.read_text()) if STATE.exists() else {}
    if event_id and current.get('id')!=event_id:result={'status':'Newer effect active; old timer ignored.'}
    else:
     state();c.set_input_settings(IMAGE,{'file':str(D/'blank.png')},True)
     c.trigger_media_input_action(AUDIO,'OBS_WEBSOCKET_MEDIA_INPUT_ACTION_STOP');result={'status':'Effects cleared.'}
   else:raise ValueError('Unknown operation')
  print(json.dumps(result))
 except Exception as e:print(json.dumps({'error':str(e)[:300] if isinstance(e,ValueError) else 'OBS operation failed: '+type(e).__name__}));sys.exit(1)
