from pathlib import Path
import sys, soundfile as sf
from kokoro_onnx import Kokoro
d=Path(__file__).parent
k=Kokoro(str(d/'kokoro.onnx'),str(d/'voices.bin'))
v=sys.argv[1]
assert v in ['af_heart','am_michael','af_bella','bm_george']
a,r=k.create(sys.stdin.read()[:1200],voice=v,speed=1.,lang='en-gb' if v.startswith('b') else 'en-us')
sf.write(sys.argv[2],a,r)
