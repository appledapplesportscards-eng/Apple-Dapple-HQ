"""Official Elgato MCP local IPC read-only discovery; never executes button actions."""
import subprocess,json,pathlib,queue,threading,time
ROOT=pathlib.Path(__file__).resolve().parents[1]
def status():
 node=pathlib.Path.home()/'ai-stack/runtime/node-v24.24.0-darwin-arm64/bin/node'
 server=ROOT/'streamdeck-mcp/node_modules/@elgato/mcp-server/bin/index.js'
 p=subprocess.Popen([str(node),str(server)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
 q=queue.Queue()
 def read():
  for l in p.stdout:
   try:q.put(json.loads(l))
   except Exception:pass
 threading.Thread(target=read,daemon=True).start()
 def call(i,m,params=None):
  d={'jsonrpc':'2.0','method':m}
  if i is not None:d['id']=i
  if params is not None:d['params']=params
  p.stdin.write(json.dumps(d)+'\n');p.stdin.flush()
  if i is None:return {}
  deadline=time.monotonic()+8
  while time.monotonic()<deadline:
   r=q.get(timeout=max(.1,deadline-time.monotonic()))
   if r.get('id')==i:return r
  raise TimeoutError(m)
 try:
  init=call(1,'initialize',{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'Apple Enterprises HQ','version':'1.0'}})
  if 'result' not in init:raise ValueError('MCP initialization failed.')
  call(None,'notifications/initialized')
  tools=[t.get('name') for t in call(2,'tools/list',{})['result']['tools']]
  count=0
  if 'streamdeck__get_executable_actions' in tools:
   r=call(3,'tools/call',{'name':'streamdeck__get_executable_actions','arguments':{}})
   for t in r.get('result',{}).get('content',[]):
    if t.get('type')=='text':
     try:count=len(json.loads(t['text']).get('actions',[]))
     except:pass
  return {'connected':'streamdeck__get_executable_actions' in tools,'control_tools':sum(n.startswith('streamdeck__') for n in tools if n),'configured_ai_actions':count,'status':'Local Elgato app discovery only. No action triggered; connect XL and configure a separate profile.'}
 finally:
  p.terminate()
  try:p.wait(timeout=2)
  except:p.kill()
