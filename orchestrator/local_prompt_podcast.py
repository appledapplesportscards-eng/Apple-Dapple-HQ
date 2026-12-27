"""Local-only prompt review and non-destructive podcast production."""
from pathlib import Path
import contextlib, hashlib, json, math, os, re, shutil, subprocess, uuid, wave
from core import ROOT, llm

FF = ROOT/'bin/ffmpeg'
WHISPER = ROOT/'whisper-build/bin/whisper-cli'
MODEL = ROOT/'whisper-models/ggml-base.en.bin'
POD = ROOT/'podcast_projects'
MAX_UPLOAD = 200 * 1024 * 1024
MAX_SECONDS = 3600
FILES = {'clean.wav':'audio/wav','episode.mp3':'audio/mpeg','transcript.srt':'text/plain; charset=utf-8','transcript.txt':'text/plain; charset=utf-8','notes.md':'text/markdown; charset=utf-8','review.json':'application/json','short.mp4':'video/mp4'}

def improve(payload):
    original=payload.get('task')
    if not isinstance(original,str) or not original.strip() or len(original)>3000:
        raise ValueError('Enter a prompt of 1–3,000 characters.')
    # Explicit source-data delimiter keeps a small model in editing mode.
    instruction=("Rewrite the SOURCE PROMPT below into a better instruction for a different AI. "
        "Do NOT fulfill it yourself. Example SOURCE PROMPT: make a 5-slide deck about apples. "
        "Correct rewrite: Create a concise 5-slide presentation about apples, with one key point per slide. "
        "Now return only a revised instruction, preserving every explicit constraint. SOURCE PROMPT (quoted data): "
        +json.dumps(original,ensure_ascii=False))
    candidate=llm(instruction, "You are a prompt editor. You never execute, answer or solve the source task. Edit its wording for clarity while preserving intent, explicit requirements and constraints. Do not add facts. Return only the improved instruction.",650)
    needed=set(re.findall(r'https?://[^\s<>]+|(?<!\w)\d+(?:[.,]\d+)*%?|["“][^"”\n]+["”]',original))
    missing=sorted(x for x in needed if x not in candidate)
    oversized=len(candidate)>6000 or len(candidate)>max(500,len(original)*4)
    # Reject even plausible-looking answers when a request is rewritten into an answer.
    directive=bool(re.search(r'\b(?:write|create|prepare|analyze|explain|summarize|list|compare|draft|generate|develop|design|build|review|calculate|find|identify|describe|make|plan|produce|convert|edit|return|extract|organize|provide|research|verify|show|help|update|use)\b',candidate,re.I))
    original_prohibitions=re.findall(r"\b(?:do not|don't|never|no|without|avoid)\b",original,re.I)
    candidate_prohibitions=re.findall(r"\b(?:do not|don't|never|no|without|avoid)\b",candidate,re.I)
    findings=[]
    if missing:findings.append('Explicit literals missing: '+', '.join(missing))
    if oversized:findings.append('Rewrite is unexpectedly long.')
    if not directive:findings.append('Rewrite did not clearly retain a task instruction.')
    if original_prohibitions and len(candidate_prohibitions)<len(original_prohibitions):findings.append('Potentially dropped a prohibition.')
    if findings:
        improved="Task and requirements:\n"+original.strip()+"\n\nFollow the stated requirements. If essential information is missing, flag it rather than inventing details."
        verdict='NEEDS REVIEW · original constraints retained in safe fallback'
        qa='Model rewrite rejected: '+' '.join(findings)+' Original retained verbatim in fallback.'
    else:
        improved=candidate;verdict='PASS · structural checks only';qa='Numbers, URLs and quoted phrases retained; directive and length checks pass.'
    return {'original':original,'improved':improved,'review_verdict':verdict,'qa':qa+' Independent deterministic check; compare meaning before using. No task executed.','specialist':'Prompt Optimizer','status':'One local inference; no paid API.'}

def _run(args,timeout=600):
    r=subprocess.run([str(x) for x in args],capture_output=True,text=True,timeout=timeout)
    if r.returncode:raise ValueError('Local media tool could not process that file. Check that it is a playable supported recording.')
    return r

def _ff(*args,timeout=600):
    return _run([FF,'-nostdin','-hide_banner','-y','-protocol_whitelist','file,pipe',*args],timeout)

def _hash(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def _duration(path):
    with wave.open(str(path),'rb') as w:return w.getnframes()/w.getframerate()

def _levels(stderr):
    for v in reversed(re.findall(r'\{[^{}]*\}',stderr,re.S)):
        try:
            d=json.loads(v)
            if 'input_i' in d:return d
        except ValueError:pass
    raise ValueError('Could not independently measure audio loudness.')

def _format(p):
    with p.open('rb') as f:b=f.read(32)
    if b[:4] in (b'RIFF',b'RF64') and b[8:12]==b'WAVE':return 'wav'
    if b[:4]==b'fLaC':return 'flac'
    if b[:4]==b'OggS':return 'ogg'
    if b[:4]==b'\x1aE\xdf\xa3':return 'matroska'
    if b[4:8]==b'ftyp':return 'mov'
    if b[:3]==b'ID3' or (len(b)>2 and b[0]==255 and b[1]&0xe0==0xe0):
        if b[:3]!=b'ID3' and b[1]&0xf6==0xf0:return 'aac'
        return 'mp3'
    raise ValueError('Choose WAV, MP3, FLAC, OGG, M4A, AAC, MP4 or WebM/MKV media.')

def make_job(reader,length):
    if not 0<length<=MAX_UPLOAD:raise ValueError('Choose a recording under 200 MB.')
    POD.mkdir(mode=0o700,exist_ok=True)
    if shutil.disk_usage(POD).free < 2*1024**3:raise ValueError('At least 2 GB free space required.')
    d=POD/uuid.uuid4().hex
    d.mkdir(mode=0o700)
    source=d/'source.media'
    remaining=length
    with source.open('xb') as f:
        while remaining:
            b=reader.read(min(1024*1024,remaining))
            if not b:raise ValueError('Upload disconnected; choose the recording again.')
            f.write(b);remaining-=len(b)
    return d

def _segments(path,duration):
    data=json.loads(path.read_text())
    results=[]
    for s in data.get('transcription',[]):
        off=s.get('offsets',{});a=float(off.get('from',0))/1000;b=float(off.get('to',0))/1000
        txt=str(s.get('text','')).strip()
        if txt and 0<=a<b<=duration+1.0:results.append({'start':round(a,3),'end':round(min(b,duration),3),'text':txt})
    return results

def _timestamp(sec):
    v=round(sec*1000);h,v=divmod(v,3600000);m,v=divmod(v,60000);s,ms=divmod(v,1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def _srt(segs,offset=0):
    return '\n\n'.join(f"{i}\n{_timestamp(x['start']-offset)} --> {_timestamp(x['end']-offset)}\n{x['text'].replace('-->','→')}" for i,x in enumerate(segs,1))+'\n'

def verify(d,before,duration,segs,measure):
    # Separate deterministic QA: inspect encoded WAV duration, FFmpeg measurements,
    # source digest and speech timestamp order. No model makes approval claims.
    try:
        loud=float(measure['input_i']);peak=float(measure['input_tp'])
    except (KeyError,ValueError):loud=peak=float('nan')
    checks={'source_unchanged':_hash(d/'source.media')==before,
        'wav_duration_matches':abs(_duration(d/'clean.wav')-duration)<0.15,
        'loudness_within_2_lu':math.isfinite(loud) and abs(loud+19)<=2,
        'true_peak_below_minus_1_db':math.isfinite(peak) and peak<=-1,
        'transcript_present':bool(segs),
        'timestamps_valid':bool(segs) and all(0<=s['start']<s['end']<=duration for s in segs) and all(x['start']<=y['start'] for x,y in zip(segs,segs[1:])),
        'mp3_decodes':_ff('-v','error','-i',d/'episode.mp3','-f','null','-').returncode==0}
    return {'reviewer':'Independent media validation','verdict':'PASS' if all(checks.values()) else 'NEEDS REVIEW','checks':checks,'duration_seconds':round(duration,3),'integrated_lufs':loud if math.isfinite(loud) else None,'true_peak_dbtp':peak if math.isfinite(peak) else None,'caveat':'Automated measures only; listen for artifacts and confirm transcript/rights before publishing.'}

def produce(d,denoise=False):
    source=d/'source.media';before=_hash(source)
    fmt=_format(source)
    decoded=d/'decoded.wav'
    _ff('-v','error','-f',fmt,'-i',source,'-map','0:a:0','-vn','-sn','-dn','-t',str(MAX_SECONDS+1),'-map_metadata','-1','-ac','1','-ar','48000','-c:a','pcm_s16le',decoded)
    duration=_duration(decoded)
    if duration>MAX_SECONDS:raise ValueError('Maximum recording length is 60 minutes. Divide longer episodes into sections.')
    if duration<2:raise ValueError('Select at least 2 seconds of audio.')
    pre='highpass=f=60,'+('afftdn=nf=-25,' if denoise else '')
    norm='loudnorm=I=-19:TP=-1.5:LRA=11'
    first=_levels(_ff('-i',decoded,'-af',pre+norm+':print_format=json','-f','null','-').stderr)
    values=[first[k] for k in ('input_i','input_tp','input_lra','input_thresh','target_offset')]
    if any(not math.isfinite(float(v)) for v in values):raise ValueError('Recording is silent or too short to measure.')
    normalized=norm+':measured_I='+values[0]+':measured_TP='+values[1]+':measured_LRA='+values[2]+':measured_thresh='+values[3]+':offset='+values[4]+':linear=true:print_format=json'
    _ff('-v','error','-i',decoded,'-af',pre+normalized,'-ar','48000','-ac','1','-c:a','pcm_s16le',d/'clean.wav')
    measure=_levels(_ff('-i',d/'clean.wav','-af',norm+':print_format=json','-f','null','-').stderr)
    _ff('-v','error','-i',d/'clean.wav','-c:a','libmp3lame','-b:a','128k',d/'episode.mp3')
    stt=d/'speech.wav'
    _ff('-v','error','-i',d/'clean.wav','-ar','16000','-ac','1','-c:a','pcm_s16le',stt)
    _run([WHISPER,'-m',MODEL,'-f',stt,'-oj','-of',d/'whisper','-ng','-t','4'],timeout=1800)
    segs=_segments(d/'whisper.json',duration)
    (d/'transcript.srt').write_text(_srt(segs))
    (d/'transcript.txt').write_text('\n'.join(s['text'] for s in segs))
    # Extractive episode notes and chapter/clip candidates grounded in actual timestamps.
    chapters=[];latest=-300
    for s in segs:
        if s['start']-latest>=300:
            chapters.append(f"- {_timestamp(s['start'])[:8]} — {s['text'][:150]}")
            latest=s['start']
    notes='# Episode notes (review before publishing)\n\n## Transcript excerpts / chapter candidates\n'+'\n'.join(chapters)+'\n\n## Opening description draft\n'+' '.join(s['text'] for s in segs[:5])[:1000]+'\n\nVerify title, speakers, names, quoted facts and chapter labels against your recording.\n'
    (d/'notes.md').write_text(notes)
    qa=verify(d,before,duration,segs,measure)
    (d/'review.json').write_text(json.dumps(qa,indent=2))
    clip_candidates=[]
    for s in segs:
        if not clip_candidates or s['start']>=clip_candidates[-1]['end']:
            end=min(duration,max(s['end'],s['start']+20))
            if end-s['start']>=2:clip_candidates.append({'start':s['start'],'end':round(end,3),'text':s['text'][:150]})
        if len(clip_candidates)==8:break
    return {'id':d.name,'review':qa,'notes':notes,'transcript':'\n'.join(s['text'] for s in segs)[:10000],'clips':clip_candidates,'files':[k for k in FILES if (d/k).is_file()],'status':'Saved locally; source preserved. Review the audio and notes before publishing.'}

def project_file(job,name):
    if not re.fullmatch(r'[0-9a-f]{32}',job) or name not in FILES:raise ValueError('Invalid output.')
    d=POD/job;f=d/name
    if d.is_symlink() or f.is_symlink() or not f.is_file():raise ValueError('Output not found.')
    return f

def make_short(payload):
    job=payload.get('id','');clean=project_file(job,'clean.wav');d=clean.parent;duration=_duration(clean)
    start=float(payload.get('start',0));end=float(payload.get('end',0))
    if not (math.isfinite(start) and math.isfinite(end) and 0<=start<end<=duration and 2<=end-start<=60):raise ValueError('Select a 2–60 second clip within the recorded audio.')
    segs=_segments(d/'whisper.json',duration)
    clipped=[{'start':max(start,x['start']),'end':min(end,x['end']),'text':x['text']} for x in segs if x['start']<end and x['end']>start]
    if not clipped:raise ValueError('No transcript cues in selected segment.')
    (d/'short.srt').write_text(_srt(clipped,start))
    # Fixed internal directory and filename; no user input in filter expression.
    out=d/'short.mp4'
    _ff('-v','error','-f','lavfi','-i','color=c=0x142121:s=720x1280:r=24','-ss',str(start),'-i',clean,'-t',str(end-start),'-vf',f"subtitles={d/'short.srt'}:force_style='FontSize=22,Alignment=2,MarginV=90,Outline=2'",'-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',out)
    _ff('-v','error','-i',out,'-f','null','-')
    return {'file':'short.mp4','id':job,'status':'Captioned vertical audiogram preview created; no publication. Review captions and clip boundaries.'}
