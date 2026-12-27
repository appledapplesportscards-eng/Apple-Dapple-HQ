import argparse, pathlib, os, subprocess, json, textwrap
from PIL import Image, ImageDraw, ImageFont
R=pathlib.Path(__file__).resolve().parents[1]
OLD=pathlib.Path.home()/'Library/Application Support/Jarvis Command Center'
def thumbnail(title,source=None):
    size=(1080,1920)
    canvas=Image.new('RGB',size,(18,26,19))
    if source:
        p=pathlib.Path(source).expanduser().resolve()
        if not p.is_file():raise ValueError('Photo not found')
        with Image.open(p) as im:
            im=im.convert('RGB')
            im.thumbnail((1080,1250))
            canvas.paste(im,((1080-im.width)//2,50))
    draw=ImageDraw.Draw(canvas)
    draw.rounded_rectangle((45,1310,1035,1850),radius=45,fill=(26,35,27),outline=(185,246,126),width=5)
    font_path='/System/Library/Fonts/Supplemental/Arial Bold.ttf'
    font=ImageFont.truetype(font_path,96)
    label=ImageFont.truetype(font_path,36)
    draw.text((90,1350),'APPLE DAPPLE SPORTS',font=label,fill=(185,246,126))
    lines=textwrap.wrap(title.upper()[:120],width=15)[:4]
    while any(draw.textbbox((0,0),l,font=font)[2]>900 for l in lines):
        font=ImageFont.truetype(font_path,font.size-4)
    for i,line in enumerate(lines):draw.text((90,1435+105*i),line,font=font,fill='white')
    import time
    dest=R/'obs_assets/thumbnails'/('whatnot-'+str(time.time_ns())+'.png');canvas.save(dest)
    return str(dest)
def clip(source,start,duration):
    p=pathlib.Path(source).expanduser().resolve()
    if not p.is_file() or p.suffix.lower() not in ('.mov','.mp4','.mkv','.m4v','.webm'):raise ValueError('Choose a local video file.')
    if not (0<=start<=86400 and 1<=duration<=120):raise ValueError('Clip duration 1–120 seconds.')
    import time
    dest=R/'obs_assets'/('vertical-clip-'+str(time.time_ns())+'.mp4')
    ffmpeg=R/'bin/ffmpeg'
    subprocess.run([str(ffmpeg),'-nostdin','-hide_banner','-loglevel','error','-n','-ss',str(start),'-i',str(p),'-t',str(duration),'-vf','scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1','-c:v','libx264','-preset','fast','-crf','23','-c:a','aac','-movflags','+faststart',str(dest)],check=True,timeout=300)
    return str(dest)
def obs_apply(source,confirm):
    if confirm!='APPLY OVERLAY':raise ValueError('No action without exact local confirmation.')
    from phone_bridge import config
    c=config()
    if c.get('OBS_HOST','localhost') not in ('localhost','127.0.0.1'):raise ValueError('OBS must be local.')
    if not c.get('OBS_PASSWORD'):raise ValueError('Set local OBS password in .env first; no connection made.')
    from obsws_python import ReqClient
    cl=ReqClient(host='127.0.0.1',port=int(c.get('OBS_PORT','4455')),password=c['OBS_PASSWORD'],timeout=5)
    result=cl.get_input_settings(source)
    if getattr(result,'input_kind',None)!='browser_source':raise ValueError('Select an existing OBS Browser source.')
    p=R/'obs_assets/overlays/preview.html'
    if not p.is_file():raise ValueError('Create a preview overlay first.')
    cl.set_input_settings(source,{'is_local_file':True,'local_file':str(p)},True)
    result=cl.get_input_settings(source)
    if result.input_settings.get('local_file')!=str(p):raise RuntimeError('OBS did not confirm the requested overlay.')
    return 'Updated overlay source. OBS stream state unchanged.'

def avatar_preview(script):
    import tempfile,time
    script=str(script).strip()[:500]
    if not script:raise ValueError('Enter a short narration.')
    portrait=R/'custom_face/renders/fictional_demo.png'
    if not portrait.is_file():raise ValueError('Fictional portrait is not available.')
    dest=R/'custom_face/renders/voice_portrait_preview.mp4'
    with tempfile.TemporaryDirectory(prefix='ad-avatar-') as d:
        d=pathlib.Path(d);wav=d/'speech.wav';tmp=d/'preview.mp4'
        subprocess.run([str(R/'voice-venv/bin/python'),str(R/'audio/speak.py'),'af_heart',str(wav)],input=script,text=True,check=True,capture_output=True,timeout=120)
        subprocess.run([str(R/'bin/ffmpeg'),'-nostdin','-hide_banner','-loglevel','error','-loop','1','-i',str(portrait),'-i',str(wav),'-vf','scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1','-r','24','-c:v','libx264','-preset','fast','-pix_fmt','yuv420p','-c:a','aac','-shortest','-movflags','+faststart',str(tmp)],check=True,timeout=150,capture_output=True)
        import shutil
        shutil.copy2(tmp,dest)
    return str(dest)
if __name__=='__main__':
    a=argparse.ArgumentParser();s=a.add_subparsers(dest='op',required=True)
    t=s.add_parser('thumbnail');t.add_argument('--title',required=True);t.add_argument('--source')
    v=s.add_parser('clip');v.add_argument('--source',required=True);v.add_argument('--start',type=float,required=True);v.add_argument('--duration',type=float,required=True)
    o=s.add_parser('obs-apply');o.add_argument('--source',required=True);o.add_argument('--confirm',required=True)
    av=s.add_parser('avatar-preview');av.add_argument('--script',required=True)
    p=a.parse_args()
    if p.op=='thumbnail':print(thumbnail(p.title,p.source))
    elif p.op=='clip':print(clip(p.source,p.start,p.duration))
    elif p.op=='avatar-preview':print(avatar_preview(p.script))
    else:print(obs_apply(p.source,p.confirm))
