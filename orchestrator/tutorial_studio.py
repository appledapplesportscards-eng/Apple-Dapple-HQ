"""Private tutorial studio: guide, print PDF, and local narrated slides."""
from pathlib import Path
import argparse, json, math, os, re, shutil, subprocess, threading, textwrap, time, uuid, wave
from PIL import Image, ImageDraw, ImageFont
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'tutorial_projects'
FF=ROOT/'bin/ffmpeg'; WH=ROOT/'whisper-build/bin/whisper-cli'
VOICEPY=ROOT/'voice-venv/bin/python'; SPEAK=ROOT/'audio/speak.py'; MODEL=ROOT/'whisper-models/ggml-base.en.bin'
LOCK=threading.Lock()
FONT='/System/Library/Fonts/Supplemental/Arial.ttf'
BOLD='/System/Library/Fonts/Supplemental/Arial Bold.ttf'
FILES={'guide.pdf':'application/pdf','guide.txt':'text/plain; charset=utf-8','tutorial.mp4':'video/mp4','captions.srt':'text/plain; charset=utf-8','qa.json':'application/json'}
GUIDES={
 'prompt':{'title':'Improve a prompt in HQ','steps':['Open Apple Enterprises HQ on your Mac at localhost port 8766.','Type a request in the main assistant box and choose Improve prompt.','Compare the original and proposed prompt. Use the improvement only if it preserves your instructions. Then choose Run task.'],'sources':['Existing HQ prompt editor and authenticated Improve Prompt endpoint; tested local workflow.']},
 'sourcing':{'title':'Check card release and restock evidence','steps':['Open Card Sourcing Intelligence from the HQ commerce navigation.','Choose Refresh releases to read the published release calendar and Panini news. Confirm dates on the manufacturer site.','Add an exact product watch with store URL, UPC and box format. Open the source and save the observed price and availability.'],'sources':['Existing /card-sourcing workspace and local stock observation ledger; public feed refresh tested.']},
 'podcast':{'title':'Produce local podcast notes and audio','steps':['Open Podcast and Audio Studio from HQ. Choose a recording you own or have permission to use.','Confirm permission, then choose Clean, transcribe and verify. The original stays unchanged.','Review the quality report and listen to the audio. Download the MP3, transcript and captioned short if needed.'],'sources':['Existing /podcast-studio route; local synthetic speech, export and audio checks tested.']},
 'stream':{'title':'Check Whatnot and OBS before a show','steps':['Open Stream Ready in HQ and choose Check OBS and Whatnot readiness.','Check the camera, audio, scene and stream state. Confirm your actual Whatnot show and physically test the microphone.','Resolve anything marked review. Preview your scene and approve the actual broadcast yourself.'],'sources':['Existing read-only stream readiness endpoint; hardware and Whatnot destination require owner verification.']},
 'whatnot':{'title':'Prepare Whatnot bulk listings','steps':['Open Whatnot Bulk Listing CSV in the HQ card workspace.','Enter or import listing information, then review the required fields and exact values.','Download the reviewed CSV. Open your authorized Whatnot Seller Hub to import and review it yourself.'],'sources':['Existing /whatnot-import workspace and official template tests; no live import or publish performed.']},
 'css':{'title':'Center a div with CSS Flexbox','steps':['Select the parent container in your HTML.','Set display to flex. Set justify-content to center for the horizontal axis.','Set align-items to center for the vertical axis. Give the parent an appropriate height if needed.'],'sources':['Standard CSS Flexbox; example assumes default flex-direction row.']}
}
def call(args,timeout=240):
    r=subprocess.run([str(a) for a in args],capture_output=True,text=True,timeout=timeout)
    if r.returncode:raise ValueError('Local tutorial render/check failed: '+(r.stderr.strip().splitlines()[-1][:180] if r.stderr.strip() else 'tool error'))
    return r
def font(sz,bold=False):return ImageFont.truetype(BOLD if bold else FONT,sz)
def wrap(draw,text,f,maxwidth):
    words=text.split();rows=[];row=''
    for word in words:
        next_=row+' '+word if row else word
        if draw.textlength(next_,font=f)<=maxwidth:row=next_
        else:
            if row:rows.append(row)
            # Wrap long code/URLs without truncating.
            row=''
            for ch in word:
                if row and draw.textlength(row+ch,font=f)>maxwidth:rows.append(row);row=ch
                else:row+=ch
    if row:rows.append(row)
    return rows
def draw_lines(draw,lines,xy,f,fill,gap):
    x,y=xy
    for line in lines:draw.text((x,y),line,font=f,fill=fill);y+=gap
    return y
def guide_payload(p):
    preset=p.get('preset','custom')
    if preset in GUIDES and p.get('use_preset') is True:return {**GUIDES[preset],'evidence':'Verified existing workflow / validated standard. Synthetic slides, not a screen capture.'}
    if preset!='custom' and preset not in GUIDES:raise ValueError('Unknown tutorial preset.')
    title=p.get('title');steps=p.get('steps')
    if p.get('approved_steps') is not True:raise ValueError('Review the exact steps and confirm before producing a custom guide.')
    if not isinstance(title,str) or not title.strip() or len(title)>90:raise ValueError('Enter a title of 1–90 characters.')
    if not isinstance(steps,list) or not 1<=len(steps)<=6 or any(not isinstance(s,str) or not s.strip() or len(s)>210 for s in steps):raise ValueError('Enter 1–6 steps, up to 210 characters each.')
    if any(ord(ch)<32 and ch not in '\t\n' for ch in title+' '.join(steps)):raise ValueError('Invalid characters in guide.')
    return {'title':title.strip(),'steps':[' '.join(s.split()) for s in steps],'sources':['Owner supplied/reviewed steps. Their factual accuracy and permissions have not been independently verified.'],'evidence':'Owner-approved custom draft. Review actual procedure before relying on it.'}
def pdf(d,guide):
    # 8.5x11 portrait pages at 180dpi; high contrast paper-friendly.
    W,H=1530,1980;im=Image.new('RGB',(W,H),'white');draw=ImageDraw.Draw(im)
    draw.text((95,80),'APPLE ENTERPRISES  |  TUTORIAL STUDIO',font=font(33,True),fill='#1e4656')
    y=draw_lines(draw,wrap(draw,guide['title'],font(62,True),W-190),(95,160),font(62,True),'#122332',74)+42
    draw.line((95,y,W-95,y),fill='#1e4656',width=4);y+=45
    for i,step in enumerate(guide['steps'],1):
        draw.rounded_rectangle((95,y,170,y+74),radius=14,fill='#e9eef0',outline='#1e4656',width=3)
        draw.text((116,y+8),str(i),font=font(44,True),fill='#1e4656')
        lines=wrap(draw,step,font(43),W-300)
        y=draw_lines(draw,lines,(215,y+1),font(43),'#202b34',58)+44
    y+=20;draw.text((95,y),'SOURCE / REVIEW',font=font(30,True),fill='#1e4656');y+=46
    for src in guide['sources']:
        y=draw_lines(draw,wrap(draw,src,font(29),W-190),(95,y),font(29),'#30424d',38)+15
    if y>H-90:raise ValueError('Tutorial is too long for one readable page; divide it into shorter guides.')
    im.save(d/'guide.pdf','PDF',resolution=180)
    im.save(d/'guide-preview.png')
def slide(dest,guide,n):
    W,H=1080,1920;im=Image.new('RGB',(W,H),'#0a1420');draw=ImageDraw.Draw(im)
    draw.rounded_rectangle((70,75,1010,255),radius=26,fill='#142838')
    draw.text((109,115),'APPLE ENTERPRISES',font=font(47,True),fill='#e9bb69')
    draw.text((109,178),'TUTORIAL STUDIO',font=font(30),fill='#6ae2ef')
    y=draw_lines(draw,wrap(draw,guide['title'],font(62,True),940),(70,330),font(62,True),'#f0f7fb',78)+72
    draw.rounded_rectangle((70,y,1010,y+76),radius=14,fill='#203b4b')
    draw.text((100,y+11),f'STEP {n} / {len(guide["steps"])}',font=font(43,True),fill='#7ee2eb')
    y+=130
    y=draw_lines(draw,wrap(draw,guide['steps'][n-1],font(58),880),(101,y),font(58),'#eff6fb',76)
    if y>1450:raise ValueError('Make each step shorter to keep slide readable.')
    draw.line((75,1550,1005,1550),fill='#3c596c',width=4)
    draw.text((90,1590),'Illustrated steps • not live screen recording',font=font(31),fill='#9db6c2')
    im.save(dest)
def stamp(s):
    h,m,sec=s.strip().replace(',','.').split(':')
    return int(h)*3600+int(m)*60+float(sec)
def tokens(s):return re.findall(r'[a-z0-9]+',s.lower())
def verify_pdf(d):
    # macOS PDFKit opens an independent export and checks page dimensions, then rasterizes a preview.
    helper=ROOT/'orchestrator/tutorial_pdf_verify.swift'
    r=call(['/usr/bin/swift',helper,d/'guide.pdf',d/'guide-verified.png'],timeout=90)
    data=json.loads(r.stdout)
    if data.get('pages')!=1 or abs(data.get('width',0)-612)>2 or abs(data.get('height',0)-792)>2:raise ValueError('PDF page geometry not US Letter.')
    with Image.open(d/'guide-verified.png') as im:im.verify()
    return data
def render(p):
    guide=guide_payload(p)
    if not LOCK.acquire(False):raise ValueError('Wait for the active tutorial render.')
    try:
        OUT.mkdir(mode=0o700,exist_ok=True)
        if shutil.disk_usage(OUT).free<1024**3:raise ValueError('At least 1 GB disk space required.')
        jid=uuid.uuid4().hex;d=OUT/jid;d.mkdir(mode=0o700)
        body=guide['title']+'\n\n'+'\n'.join(f'{i}. {s}' for i,s in enumerate(guide['steps'],1))+'\n\nEvidence: '+' '.join(guide['sources'])+'\n'
        (d/'guide.txt').write_text(body)
        pdf(d,guide);pqa=verify_pdf(d)
        qa={'pdf_opened':True,'letter_page':pqa,'content_matches_steps':all(x in body for x in guide['steps']),'source_review':guide['evidence'],'video':None}
        files=['guide.pdf','guide.txt']
        if p.get('video') is True:
            durations=[];spoken=[]
            for i,s in enumerate(guide['steps'],1):
                png=d/f'slide-{i}.png';wav=d/f'voice-{i}.wav';clip=d/f'part-{i}.mp4'
                slide(png,guide,i)
                narration=f'Step {i}. '+s;spoken.append(narration)
                r=subprocess.run([str(VOICEPY),str(SPEAK),'af_heart',str(wav)],input=narration,text=True,capture_output=True,timeout=120)
                if r.returncode:raise ValueError('Local Kokoro narration could not be rendered.')
                with wave.open(str(wav),'rb') as w:dur=w.getnframes()/w.getframerate()
                if not 1<=dur<=50:raise ValueError('Narrated step duration invalid; shorten the step.')
                durations.append(dur)
                call([FF,'-nostdin','-hide_banner','-loglevel','error','-n','-loop','1','-framerate','24','-i',png,'-i',wav,'-t',str(dur),'-c:v','libx264','-preset','veryfast','-threads','2','-pix_fmt','yuv420p','-c:a','aac','-ar','48000','-ac','1','-movflags','+faststart',clip])
            (d/'concat.txt').write_text('\n'.join("file '"+f"part-{i}.mp4"+"'\n" for i in range(1,len(spoken)+1)))
            call([FF,'-nostdin','-hide_banner','-loglevel','error','-n','-f','concat','-safe','1','-i',d/'concat.txt','-c','copy',d/'uncaptioned.mp4'])
            call([FF,'-nostdin','-hide_banner','-loglevel','error','-n','-i',d/'uncaptioned.mp4','-vn','-ar','16000','-ac','1','-c:a','pcm_s16le',d/'speech.wav'])
            call([WH,'-m',MODEL,'-f',d/'speech.wav','-osrt','-of',d/'captions','-ng','-t','3'],timeout=300)
            srt=(d/'captions.srt').read_text();pairs=re.findall(r'(\d\d:\d\d:\d\d,\d{3}) --> (\d\d:\d\d:\d\d,\d{3})',srt)
            actual=' '.join(line for line in srt.splitlines() if not re.fullmatch(r'\d+',line.strip()) and '-->' not in line)
            from difflib import SequenceMatcher
            match=SequenceMatcher(None,tokens(' '.join(spoken)),tokens(actual)).ratio()
            if not pairs or match<.78:raise ValueError('Caption transcription needs review; no verified video exported.')
            # Captions from actual decoded speech with measured timecodes, not invented times.
            call([FF,'-nostdin','-hide_banner','-loglevel','error','-n','-i',d/'uncaptioned.mp4','-vf',"subtitles="+str(d/'captions.srt')+":force_style='FontSize=18,Alignment=2,MarginV=65,Outline=2'",'-c:v','libx264','-preset','veryfast','-threads','2','-c:a','copy','-movflags','+faststart',d/'tutorial.mp4'])
            meta=call([FF,'-nostdin','-hide_banner','-i',d/'tutorial.mp4','-f','null','-'],timeout=240).stderr
            m=re.search(r'Duration:\s*(\d\d:\d\d:\d\d\.\d+)',meta)
            actual_dur=stamp(m.group(1)) if m else -1
            timing=all(0<=stamp(a)<stamp(b)<=actual_dur+0.5 for a,b in pairs)
            portrait=bool(re.search(r'Video:.*1080x1920',meta))
            if not (timing and portrait and abs(actual_dur-sum(durations))<1.0):raise ValueError('Independent duration/format/caption timing check needs review.')
            qa['video']={'full_decode':True,'portrait_1080x1920':portrait,'duration_seconds':round(actual_dur,2),'narration_duration_seconds':round(sum(durations),2),'captions':len(pairs),'caption_timestamps_valid':timing,'speech_word_match':round(match,3),'source':'Kokoro local narration; Whisper actual rendered speech transcription; synthetic title and step slides (not live screen recording).'}
            files+=['tutorial.mp4','captions.srt']
        qa['verdict']='PASS · file and technical checks only'
        qa['reviewer']='Independent tutorial output validation'
        (d/'qa.json').write_text(json.dumps(qa,indent=2));files+=['qa.json']
        return {'id':jid,'title':guide['title'],'steps':guide['steps'],'files':files,'qa':qa,'status':'Saved privately on this Mac. Technical QA does not certify custom steps or authorize publication.'}
    finally:LOCK.release()
def output_file(jid,name):
    if not re.fullmatch('[0-9a-f]{32}',jid) or name not in FILES:raise ValueError('Unknown output')
    d=OUT/jid;f=d/name
    if OUT.is_symlink() or d.is_symlink() or f.is_symlink() or not (d/'qa.json').is_file() or not f.is_file() or f.stat().st_size>150*1024**2:raise FileNotFoundError('Verified output unavailable')
    return f
def dispatch(payload):
    op=payload.get('operation','presets')
    if op=='presets':return {'presets':GUIDES,'video_tools_ready':all(f.is_file() for f in (FF,WH,MODEL,VOICEPY,SPEAK))}
    if op=='draft':
        topic=payload.get('topic')
        if not isinstance(topic,str) or not topic.strip() or len(topic)>1500:raise ValueError('Enter a tutorial topic (1–1,500 characters).')
        from core import route
        return route('Draft 1–6 short, actionable tutorial steps and identify anything that must be verified. Do not claim steps tested or publish anything. User topic: '+topic,'Tutorial & How-To Agent')
    if op=='render':return render(payload)
    raise ValueError('Unknown tutorial operation.')
if __name__=='__main__':
    import sys
    try:print(json.dumps(dispatch(json.load(sys.stdin)),ensure_ascii=False))
    except (ValueError,TypeError,KeyError) as e:print(json.dumps({'error':str(e)}));sys.exit(2)
    except Exception:print(json.dumps({'error':'Local tutorial tool unavailable or timed out; check setup.'}));sys.exit(1)
