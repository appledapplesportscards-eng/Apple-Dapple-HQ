"""Isolated authorized local inspection helpers: no network, no execution of supplied files."""
import base64, hashlib, io, json, pathlib, subprocess, sys, tempfile, warnings
from PIL import Image, ImageOps
ROOT=pathlib.Path(__file__).resolve().parents[1]
MAX_ENCODED=810000
def decode(value, field):
    if not isinstance(value,str) or not 8 <= len(value) <= MAX_ENCODED:
        raise ValueError(f'{field}: select a nonempty file under 600 KB.')
    try: return base64.b64decode(value,validate=True)
    except Exception: raise ValueError(f'{field}: invalid encoded file.')

def static_report(p):
    if p.get('authorized') is not True: raise ValueError('Confirm you own or have permission to analyze the selected file.')
    raw=decode(p.get('binary'),'Binary')
    magic=raw[:4]
    if magic not in (b'\xfe\xed\xfa\xce',b'\xce\xfa\xed\xfe',b'\xfe\xed\xfa\xcf',b'\xcf\xfa\xed\xfe',b'\xca\xfe\xba\xbe',b'\xbe\xba\xfe\xca',b'\xca\xfe\xba\xbf',b'\xbf\xba\xfe\xca'):
        raise ValueError('Only Mach-O files are supported. The selected file was not executed.')
    with tempfile.TemporaryDirectory(prefix='ad-static-') as td:
        target=pathlib.Path(td)/'input.macho'
        target.write_bytes(raw)
        args=[sys.executable,str(ROOT/'reverse-engineering/static_inspect.py'),'--authorized',str(target)]
        if p.get('disassembly') is True: args.append('--disassembly')
        r=subprocess.run(args,capture_output=True,text=True,timeout=80)
        if r.returncode: raise ValueError('Static helper could not safely parse the Mach-O file. The input was not executed.')
        report=r.stdout.replace(str(target),'[selected binary]')
        if not all(x in report for x in ['TYPE','HEADER','LINKED LIBRARIES','SYMBOLS']): raise ValueError('Incomplete static report.')
        sections={x:x in report for x in ['TYPE','HEADER','LINKED LIBRARIES','SYMBOLS','DISASSEMBLY']}
        return {'status':'needs_review' if '[Exit ' in report or '[Inspection timed out]' in report else 'static_report',
                'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'report':report[:65000],
                'qa':{'reviewer':'Static evidence checker','sections_present':sections,'target_executed':False,
                      'notes':'Independent section and command-status checks only. Ghidra decompiler not used; no proof of behavior or safety.'}}

def load_image(raw):
    if not raw.startswith((b'\xff\xd8',b'\x89PNG\r\n\x1a\n')): raise ValueError('Use PNG or JPEG')
    with warnings.catch_warnings():
        warnings.simplefilter('error',Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw)) as im:
            if im.width*im.height>12000000: raise ValueError('Image too large; maximum 12 megapixels.')
            if getattr(im,'n_frames',1)!=1: raise ValueError('Choose a still image, not a multi-frame asset.')
            im=ImageOps.exif_transpose(im).convert('RGB')
            im.load()
            # Asset duplicates only, no recognition of individual people, no facial landmarks.
            return im

def compare_assets(p):
    if p.get('authorized') is not True or p.get('category') not in ('trading_card','logo','product','owned_artwork'):
        raise ValueError('Confirm consent and choose a non-person card, logo, product, or owned artwork. This tool does not identify anyone or search social accounts.')
    a,b=decode(p.get('first'),'First image'),decode(p.get('second'),'Second image')
    x,y=load_image(a),load_image(b)
    ha,hb=hashlib.sha256(a).hexdigest(),hashlib.sha256(b).hexdigest()
    px,py=hashlib.sha256(x.tobytes()).hexdigest(),hashlib.sha256(y.tobytes()).hexdigest()
    exact=ha==hb
    same_pixels=x.size==y.size and px==py
    match='byte_identical' if exact else 'identical_decoded_pixels' if same_pixels else 'not_exact_duplicate'
    return {'status':match,'first':{'sha256':ha,'width':x.width,'height':x.height},
            'second':{'sha256':hb,'width':y.width,'height':y.height},
            'qa':{'reviewer':'Independent byte/pixel check','byte_match':exact,'decoded_pixels_match':same_pixels,
                  'note':'Only exact duplicate checks of two explicitly selected local images. A different result is not proof of a different product; perspective/crop/compression can change pixels. No face recognition, online lookup or upload.'}}

if __name__=='__main__':
    try:
        payload=json.load(sys.stdin)
        if not isinstance(payload,dict):raise ValueError('JSON object expected.')
        operation=payload.pop('operation',None)
        result=static_report(payload) if operation=='static' else compare_assets(payload) if operation=='compare' else None
        if result is None:raise ValueError('Choose static or compare.')
        print(json.dumps(result,ensure_ascii=False))
    except Exception as e:
        print(json.dumps({'error':str(e)[:300] if isinstance(e,ValueError) else 'Inspection failed: '+type(e).__name__},ensure_ascii=False));sys.exit(1)
