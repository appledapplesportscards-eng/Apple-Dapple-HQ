"""Owner-authorized local video -> Kokoro narration -> MPT -> local captions."""
import json, os, pathlib, re, shutil, subprocess, threading, uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
STAGE=ROOT/'video-staging'
MPT=STAGE/'sources/MoneyPrinterTurbo'
MPTPY=STAGE/'venvs/mpt/bin/python'
WANPY=STAGE/'venvs/wan/bin/python'
FF=ROOT/'bin/ffmpeg'
WHISPER=ROOT/'whisper-build/bin/whisper-cli'
WHISPER_MODEL=ROOT/'whisper-models/ggml-base.en.bin'
VOICEPY=ROOT/'voice-venv/bin/python'
OUT=ROOT/'obs_assets/reels'
LOCK=threading.Lock()
WAN_BLOBS={
'38071ab59bd94681c686fa51d75a1968f64e470262043be31f7a094e442fd981':507609880,
'96b6b242ca1c2f24e9d02cd6596066fab6d310e2d7538f33ae267cb18d957e8f':5676070424,
'6e197b4d3dbd71da14b4eb255f4fa91c9c1f2068b20a2de2472967ca3d22602b':16837417,
'7cace0da2b446bbbbc57d031ab6cf163a3d59b366da94e5afe36745b746fd81d':11361920418}
VOICES={'af_heart','am_michael','af_bella','bm_george'}
def video_status():
    hub=STAGE/'cache/huggingface/hub/models--Wan-AI--Wan2.1-T2V-1.3B/blobs'
    present=sum(n for name,n in WAN_BLOBS.items() if (hub/name).is_file() and (hub/name).stat().st_size==n)
    partial=sum(f.stat().st_size for f in hub.glob('*.incomplete') if f.is_file()) if hub.exists() else 0
    marker=STAGE/'logs/wan-checkpoints-verified.json'
    tested=any((STAGE/'outputs').glob('wan-smoke-*.mp4'))
    reels=sorted(OUT.glob('*/qa.json'),key=lambda f:f.stat().st_mtime,reverse=True)[:10] if OUT.exists() else []
    return {'mpt_installed':MPTPY.exists(),'wan_installed':WANPY.exists(),
        'wan_bytes':min(present+partial,sum(WAN_BLOBS.values())),
        'wan_total_bytes':sum(WAN_BLOBS.values()),
        'wan_hashes_verified':marker.is_file() and present==sum(WAN_BLOBS.values()),
        'wan_render_file_present':tested,'mpt_smoke_tested':(STAGE/'mpt-data/storage/tasks/6e3bb304-94a9-4afb-b2b2-6aac8db5a38a/final-1.mp4').is_file(),
        'ready':all(p.is_file() for p in (MPTPY,FF,WHISPER,WHISPER_MODEL,VOICEPY)),
        'reels':[json.loads(f.read_text()) for f in reels if f.is_file() and not f.is_symlink()],
        'note':'Local drafts only. Original video generation runs separately after verified model download; expensive renders need an idle Mac.'}
def _env(home):
    # No inherited cloud credentials, proxy or API environment.
    return {'HOME':str(pathlib.Path.home()),'PATH':str(FF.parent)+':/usr/bin:/bin:/usr/sbin:/sbin',
        'TMPDIR':str(home),'MPT_HOME':str(home),'HF_HOME':str(STAGE/'cache/huggingface'),
        'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','HF_HUB_DISABLE_TELEMETRY':'1',
        'HF_HUB_DISABLE_IMPLICIT_TOKEN':'1','IMAGEIO_FFMPEG_EXE':str(FF),
        'NO_PROXY':'127.0.0.1,localhost','DO_NOT_TRACK':'1','PYTHONUTF8':'1','LITELLM_LOCAL_MODEL_COST_MAP':'True'}
def _run(args,*,cwd,env,timeout,input=None):
    r=subprocess.run([str(x) for x in args],cwd=str(cwd),env=env,timeout=timeout,text=True,input=input,capture_output=True)
    if r.returncode: raise RuntimeError(f'{pathlib.Path(str(args[0])).name} exited {r.returncode}; review local job log.')
    return r
def _duration(log):
    m=re.search(r'Duration:\s*(\d+):(\d+):(\d+\.\d+)',log)
    if not m:raise RuntimeError('Media duration is unknown.')
    return int(m[1])*3600+int(m[2])*60+float(m[3])
def _metadata(source,job,env,full=False):
    args=[FF,'-nostdin','-hide_banner','-v','info','-protocol_whitelist','file,pipe','-i',source,'-map','0:v:0','-map','0:a?']
    if not full:args+=['-t','0.05']
    args+=['-f','null','-']
    r=_run(args,cwd=job,env=env,timeout=120)
    d=_duration(r.stderr)
    v=re.search(r'Stream #0:\d+[^\n]+Video:[^\n]+?\b(\d{2,5})x(\d{2,5})\b',r.stderr)
    if not v:raise RuntimeError('Unable to identify video dimensions.')
    return {'duration_seconds':d,'width':int(v[1]),'height':int(v[2]),'audio_present':bool(re.search(r'Stream #0:\d+[^\n]+Audio:',r.stderr)), 'decoded':True}
def make_reel(payload):
    if not isinstance(payload,dict):raise ValueError('Provide a local video and a short narration script.')
    src=pathlib.Path(str(payload.get('source',''))).expanduser()
    script=str(payload.get('script','')).strip()
    voice=payload.get('voice','af_heart')
    if payload.get('owned_media') is not True:raise ValueError('Confirm that you own or may edit the selected source video.')
    if not script or len(script)>650 or '\x00' in script:raise ValueError('Narration must be 1–650 characters.')
    if voice not in VOICES:raise ValueError('Select a supported local voice.')
    if not src.is_absolute() or src.is_symlink() or src.suffix.lower() not in {'.mp4','.mov','.m4v','.webm'}:raise ValueError('Choose an explicit local MP4, MOV, M4V or WebM file.')
    src=src.resolve(strict=True)
    if not src.is_relative_to(pathlib.Path.home().resolve()) or any(part.startswith('.') for part in src.relative_to(pathlib.Path.home().resolve()).parts):raise ValueError('Select a normal media file in your home folder.')
    if not src.is_file() or not 100<=src.stat().st_size<=1024**3:raise ValueError('Choose a real video less than 1 GB.')
    if not video_status()['ready']:raise RuntimeError('Local video tools are not installed.')
    if not LOCK.acquire(blocking=False):raise RuntimeError('Wait for the active reel to finish.')
    try:return _make(src,script,voice)
    finally:LOCK.release()
def _make(src,script,voice):
    jid=uuid.uuid4().hex;job=OUT/jid
    job.mkdir(parents=True,mode=0o700,exist_ok=False);runtime=job/'mpt';runtime.mkdir(mode=0o700)
    env=_env(runtime);raw=_metadata(src,job,env)
    if not 1<=raw['duration_seconds']<=600:raise ValueError('Select footage between one second and ten minutes.')
    if min(raw['width'],raw['height'])<480:raise ValueError('Choose footage at least 480 pixels in both dimensions.')
    normal=job/'source.mp4'
    _run([FF,'-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','file,pipe','-i',src,'-map','0:v:0','-an','-t','60','-vf','scale=540:960:force_original_aspect_ratio=increase,crop=540:960,setsar=1','-r','30','-threads','2','-c:v','libx264','-preset','fast','-crf','23','-pix_fmt','yuv420p','-n',normal],cwd=job,env=env,timeout=180)
    audio=job/'narration.wav'
    _run([VOICEPY,ROOT/'audio/speak.py',voice,audio],cwd=job,env=env,input=script,timeout=150)
    # Fresh local-only config. Blank and disable upload-post explicitly.
    cfgcode="""import pathlib,sys,toml
src,runtime,ffmpeg=map(pathlib.Path,sys.argv[1:]); cfg=toml.load(src/'config.example.toml')
cfg.update(log_level='INFO',listen_host='127.0.0.1')
cfg['app'].update(llm_provider='ollama',ollama_base_url='http://127.0.0.1:11434/v1',ollama_model_name='apple-dapple',video_source='local',script_generation_backend='local',ffmpeg_path=str(ffmpeg),upload_post_enabled=False,upload_post_auto_upload=False,upload_post_api_key='',upload_post_username='',upload_post_platforms=[])
cfg['diagnostics']['log_requests']=False
cfg['ui'].update(voice_mode='none',voice_name='no-voice',bgm_type='',subtitle_enabled=False,open_task_folder_on_completion=False)
with (runtime/'config.toml').open('x') as f: toml.dump(cfg,f)
"""
    _run([MPTPY,'-c',cfgcode,MPT,runtime,FF],cwd=job,env=env,timeout=20)
    args=[MPTPY,STAGE/'mpt_local_only.py','--video-script',script,'--video-source','local','--video-materials',normal,
          '--voice-name','no-voice','--custom-audio-file',audio,'--bgm-type','none','--no-subtitle-enabled',
          '--video-count','1','--video-aspect','9:16','--n-threads','2','--stop-at','video']
    r=subprocess.run([str(x) for x in args],cwd=MPT,env=env,timeout=300,text=True,capture_output=True)
    log=job/'mpt.log';log.write_text(r.stderr[-20000:]);log.chmod(0o600)
    if r.returncode:raise RuntimeError('MoneyPrinterTurbo could not assemble the reel; see the local job log.')
    result=json.loads(r.stdout.strip().splitlines()[-1])['result']
    if result.get('cross_post_state') is not None or result.get('cross_post_results') is not None:raise RuntimeError('Unexpected cross-post flag; local output refused.')
    if len(result.get('videos',[]))!=1:raise RuntimeError('Expected one local draft.')
    assembled=pathlib.Path(result['videos'][0]).resolve(strict=True)
    if not assembled.is_relative_to(runtime) or assembled.suffix!='.mp4':raise RuntimeError('Unexpected render output path.')
    wav=job/'transcribe.wav'
    _run([FF,'-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','file,pipe','-i',audio,'-ar','16000','-ac','1','-c:a','pcm_s16le','-n',wav],cwd=job,env=env,timeout=30)
    _run([WHISPER,'-m',WHISPER_MODEL,'-f',wav,'-osrt','-of',job/'captions','-t','2','-ng'],cwd=job,env=env,timeout=120)
    captions=job/'captions.srt'
    if not captions.is_file() or '-->' not in captions.read_text():raise RuntimeError('Local caption transcription is empty.')
    final=job/'final.mp4'
    _run([FF,'-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','file,pipe','-i',assembled,'-vf',"subtitles=captions.srt:force_style='FontName=Arial,FontSize=18,Outline=2,MarginV=30,Alignment=2'",'-c:v','libx264','-preset','fast','-threads','2','-crf','22','-c:a','copy','-movflags','+faststart','-n',final],cwd=job,env=env,timeout=180)
    qa=_metadata(final,job,env,full=True)
    qa['caption_cues']=captions.read_text().count('-->')
    qa['narration_seconds']=round(float(result.get('audio_duration',0)),2)
    qa['duration_matches_narration']=abs(qa['duration_seconds']-qa['narration_seconds'])<=0.25
    qa['portrait']=qa['width']==1080 and qa['height']==1920
    qa['no_cross_post']=True;qa['local_voice']=voice;qa['requires_review']=True
    qa['verification']='FFmpeg decoded complete video and audio; dimensions, duration and caption presence checked. Listen/read captions before publication.'
    if not (qa['portrait'] and qa['audio_present'] and qa['duration_matches_narration'] and qa['caption_cues']>0 and final.stat().st_size<=100*1024**2):raise RuntimeError('Reel QA failed; draft not approved.')
    out={'id':jid,'video':str(final),'captions':str(captions),'qa':qa,'draft_only':True}
    (job/'qa.json').write_text(json.dumps(out,indent=2));return out
def output_file(jid,name):
    if not re.fullmatch(r'[0-9a-f]{32}',jid) or name not in {'final.mp4','captions.srt'}:raise ValueError('Invalid output')
    folder=OUT/jid;p=folder/name
    if folder.is_symlink() or p.is_symlink() or not (folder/'qa.json').is_file() or not p.is_file() or p.stat().st_size>100*1024**2:raise FileNotFoundError('Draft not available')
    return p
