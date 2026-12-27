"""Apple Enterprises HQ: read-only OBS and Stream Deck preflight. Never starts or alters a stream."""
import json
from stream_effects import client, status, IMAGE, AUDIO
from streamdeck_status import status as deck_status

def preflight():
    checks=[]
    def add(label, state, evidence, next_step=None):
        row={'check': label, 'state': state, 'evidence': evidence}
        if next_step: row['next_step']=next_step
        checks.append(row)
    c=None
    try:
        c=client()
        info=status(c)
        add('Authenticated local OBS', 'pass', 'Connected via authenticated local WebSocket.')
        add('Stream state', 'pass' if not info['live'] else 'review',
            'Live now; no changes performed.' if info['live'] else 'Not broadcasting.')
        add('Recording state', 'review' if info['recording'] else 'pass',
            'Recording now; no changes performed.' if info['recording'] else 'Not recording.')
        v=c.get_video_settings()
        size=(v.base_width,v.base_height,v.output_width,v.output_height)
        fps=v.fps_numerator/v.fps_denominator if v.fps_denominator else 0
        ok=size==(1080,1920,1080,1920) and fps==30
        add('Vertical video profile', 'pass' if ok else 'review',
            f'Canvas {size[0]}×{size[1]}, output {size[2]}×{size[3]}, {fps:g} fps.',
            None if ok else 'Review OBS Settings > Video before streaming.')
        scene=info['scene']
        items=c.get_scene_item_list(scene).scene_items
        enabled={i.get('sourceName') for i in items if i.get('sceneItemEnabled')}
        add('Program scene', 'pass' if scene else 'review', f'Selected scene: {scene or "none"}.')
        cams=[i.get('sourceName') for i in items if i.get('sceneItemEnabled') and ('capture' in str(i.get('inputKind','')).lower()) and 'audio' not in str(i.get('inputKind','')).lower()]
        showing=[]
        for name in cams:
            try:
                s=c.get_source_active(name)
                if s.video_active and s.video_showing: showing.append(name)
            except Exception: pass
        add('Camera/capture source', 'pass' if showing else 'review',
            'Active capture: '+', '.join(showing) if showing else 'No verified active capture source.',
            'Inspect the camera picture in OBS; this check does not capture images or test lens framing.')
        inputs=c.get_input_list().inputs
        audio=[]
        for i in inputs:
            if 'audio' not in str(i.get('inputKind','')).lower():continue
            n=i['inputName']
            try:
                if not c.get_input_mute(n).input_muted:
                    audio.append(n)
            except Exception: pass
        add('Microphone/audio source', 'review',
            'Unmuted sources: '+', '.join(audio) if audio else 'No unmuted audio capture source verified.',
            'Speak into your mic and watch OBS Audio Mixer bars; confirm no echo/doubled audio. Actual physical signal was not measured.')
        add('GIF and soundboard sources', 'pass' if IMAGE in enabled and AUDIO in enabled else 'review',
            'Both FX sources enabled in active scene.' if IMAGE in enabled and AUDIO in enabled else 'FX sources not both enabled in active scene.',
            'Optional: preview a licensed effect locally; no effect was triggered.')
        svc=c.get_stream_service_settings()
        cfg=svc.stream_service_settings
        has_endpoint=bool(cfg.get('server'))
        explicit_auth=any(bool(cfg.get(k)) for k in ('key','bearer_token','password','token'))
        add('Whatnot destination', 'review',
            f'OBS service {svc.stream_service_type}; endpoint configured: {has_endpoint}; separate auth field populated: {explicit_auth}. Credentials not disclosed.',
            'Open your selected Whatnot show and confirm the current broadcast destination; saved endpoint/token is not a verified live connection.')
    except Exception:
        add('OBS connection / remaining checks','review','Local connection or diagnostic unavailable.','Open OBS and confirm authenticated WebSocket is enabled, then retry.')
    finally:
        if c:
            try:c.disconnect()
            except Exception:pass
    try:
        sd=deck_status()
        add('Stream Deck XL', 'review',
            'Elgato local control app connected: '+str(bool(sd.get('connected')))+'; configured AI actions: '+str(sd.get('configured_ai_actions',0))+'.',
            'Connect the physical XL and verify the selected profile/button mapping; no button was pressed.')
    except Exception:
        add('Stream Deck XL','review','Unable to query local Elgato controls.','Connect XL, open Stream Deck, retry.')
    counts={s:sum(row['state']==s for row in checks) for s in ('pass','review')}
    return {'status':'needs_owner_review' if counts['review'] else 'pass','checks':checks,'counts':counts,
            'independent_check':'Deterministic OBS/Elgato state inspection; credentials, video, audio and physical buttons are never captured or altered.',
            'safety':'Read-only diagnostic. No broadcast, recording, effects, device setting, or power state was changed.'}

if __name__=='__main__':
    print(json.dumps(preflight(),ensure_ascii=False))
