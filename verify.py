"""Check a fresh local copy on a temporary loopback port."""
import sys, threading, json, http.client
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'orchestrator'))
import server,core
with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as httpd:
    threading.Thread(target=httpd.serve_forever,daemon=True).start()
    def request(path,data=None,token=''):
        c=http.client.HTTPConnection(*httpd.server_address,timeout=240)
        c.request('POST' if data else 'GET',path,json.dumps(data) if data else None,
                  {'Host':'127.0.0.1:8766','X-Local-Token':token,'Content-Type':'application/json'})
        r=c.getresponse()
        return r.status,r.read()
    assert request('/health')[0]==200
    assert server.TOKEN.encode() in request('/')[1]
    status=json.loads(request('/api/status')[1])
    names=[n for group in status['roles'].values() for n in group]
    assert len(set(names))==69 and all(n in core.SPECIALTIES for n in names)
    assert request('/api/chat',{'task':'hello'})[0] in (401,403)
    print('Dashboard, access check and 69 roles passed. Local model ready:',status['brain'],flush=True)
    if '--chat' in sys.argv:
        for role in ['JARVIS','Site Auditor']:
            code,b=request('/api/chat',{'role':role,'task':'Draft one sentence explaining this finding: two links are broken.'},server.TOKEN)
            a=json.loads(b)
            assert code==200 and a['specialist']==role and a['draft'] and a['qa'],(code,list(a))
            print(role,'draft and QA passed',flush=True)
    httpd.shutdown()
