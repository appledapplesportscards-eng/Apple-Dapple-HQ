"""Fetch a specific pre-verified upstream repository; no scripts executed."""
import json,pathlib,subprocess,sys,urllib.parse
root=pathlib.Path(__file__).resolve().parent
entries={x['repo']:x for x in json.loads((root/'verified-repositories.json').read_text()) if not x.get('error') and not x.get('archived')}
if len(sys.argv)!=2 or sys.argv[1] not in entries:
    print('Choose one reviewed repository:');print('\n'.join(entries));sys.exit(2)
name=sys.argv[1];e=entries[name];url=e['url'];parts=urllib.parse.urlsplit(url)
if parts.scheme!='https' or parts.netloc!='github.com' or parts.path.strip('/').removesuffix('.git')!=name:raise SystemExit('Invalid source URL')
dest=root/'repos'/name.replace('/','--')
if dest.exists():raise SystemExit('Already downloaded; not modifying '+str(dest))
subprocess.run(['/usr/bin/git','clone','--depth','1','--no-tags',url,str(dest)],check=True,timeout=600)
print('Source checkout only:',dest)
print('Commit:',subprocess.check_output(['/usr/bin/git','-C',str(dest),'rev-parse','HEAD'],text=True).strip())
