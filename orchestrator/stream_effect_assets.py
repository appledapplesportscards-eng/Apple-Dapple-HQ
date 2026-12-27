"""Original animated deal reaction GIFs and short non-musical synthesized SFX."""
from pathlib import Path
import math,random,wave,array,json
from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parents[1]; D=ROOT/'obs_assets/effects'
D.mkdir(exist_ok=True,parents=True)
PRESETS={
 'fuuuk':('FUUUK!','#f85446','impact'),
 'hellno':('OH HELL NO!','#ff8154','buzz'),
 'steal':("THAT’S A STEAL!",'#baff55','ding'),
 'yeahbaby':('YEAH BABY!','#ffd852','groovy'),
 'groovy':('GROOVY DEAL!','#f9aee7','groovy'),
 'whome':('WHO, ME?!','#7eddf7','pop'),
 'wtf':('BRO, WTF?!','#ff6565','impact'),
 'sheesh':('SHEEESH!','#a3eeff','swoosh'),
 'wallet':('MY WALLET HURTS','#faaf55','buzz'),
 'bigw':('BIG W!','#80f779','ding'),
 'sold':('SOLD!','#b4ff63','ding'),
 'giveaway':('GIVEAWAY!','#ed9cff','pop'),
 'cook':('WHO LET HIM COOK?','#ffdd70','impact'),
 'math':('THE MATH AIN’T MATHING','#ff8be1','buzz'),
}
fontpath='/System/Library/Fonts/Supplemental/Arial Bold.ttf'
def font(sz):return ImageFont.truetype(fontpath,max(10,int(sz)))
def render(name,label,color,style):
 w,h=600,420;frames=[]
 words=label.split();lines=[label]
 if len(label)>16:
  split=min(range(1,len(words)),key=lambda i:abs(len(' '.join(words[:i]))-len(' '.join(words[i:]))));lines=[' '.join(words[:split]),' '.join(words[split:])]
 for i in range(21):
  phase=i/20;x=Image.new('RGBA',(w,h),(0,0,0,0));d=ImageDraw.Draw(x)
  scale=min(1,0.35+phase*4) if i<5 else 1+(math.sin(i*.7)*.04 if i<14 else 0)
  cx=w//2;cy=h//2;rad=155*scale
  # comic impact burst / vintage spy concentric badges, transparent around graphic
  if style=='groovy':
   for j,col in enumerate(['#fa9a43','#df3670','#40d3bf','#7147ad']):
    r=rad+29-j*17;d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=col,outline='#101010',width=3)
  else:
   pts=[]
   for j in range(28):
    a=j*math.pi/14+0.07*math.sin(i*.4);r=rad*(1.27 if j%2==0 else .83)
    pts.append((cx+math.cos(a)*r*1.22,cy+math.sin(a)*r*.87))
   d.polygon(pts,fill=color,outline='#161719',width=5)
  for j in range(12):
   a=j*math.pi/6+phase*1.3;r=rad+35+i%4*4;px=cx+math.cos(a)*r*1.1;py=cy+math.sin(a)*r*.9
   d.ellipse((px-5,py-5,px+5,py+5),fill='#ffffff' if j%2 else color)
  bw=int(510*scale);bh=int((105 if len(lines)==1 else 148)*scale)
  d.rounded_rectangle((cx-bw/2,cy-bh/2,cx+bw/2,cy+bh/2),radius=20,fill='#10151a',outline='white',width=5)
  f=font(63*scale)
  while max(d.textlength(line,font=f) for line in lines)>bw-30 and f.size>14:f=font(f.size-1)
  for j,line in enumerate(lines):
   d.text((cx,cy+(j-(len(lines)-1)/2)*(f.size+3)),line,fill='white',font=f,anchor='mm',stroke_width=1,stroke_fill='#101010')
  pal=x.convert('RGB').quantize(colors=255);mask=x.getchannel('A').point(lambda v:255 if v==0 else 0);pal.paste(255,mask=mask);pal.info['transparency']=255
  frames.append(pal)
 frames[0].save(D/(name+'.gif'),save_all=True,append_images=frames[1:],duration=95,loop=0,transparency=255,disposal=2,optimize=False)
def audio(name,kind):
 r=random.Random(name);sr=48000;n=int(sr*.85);samples=array.array('h')
 for j in range(n):
  t=j/sr;env=min(1,t/.012)*math.exp(-6*t)
  if kind=='ding':v=.52*math.sin(2*math.pi*1080*t)+.20*math.sin(2*math.pi*1550*t)
  elif kind=='buzz':v=.48*math.sin(2*math.pi*110*t)*math.sin(2*math.pi*35*t)
  elif kind=='swoosh':v=(r.random()*2-1)*(.5+.5*math.sin(math.pi*t/.85))*0.45
  elif kind=='groovy':v=.50*math.sin(2*math.pi*(230*t+270*t*t))*math.exp(-2*t)
  elif kind=='pop':v=.30*math.sin(2*math.pi*(690*t-280*t*t))+.16*(r.random()*2-1)
  else:v=.60*math.sin(2*math.pi*(75*t-28*t*t))+.18*(r.random()*2-1)
  samples.append(int(max(-.8,min(.8,v*env))*32767))
 with wave.open(str(D/(name+'.wav')),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(sr);f.writeframes(samples.tobytes())
if __name__=='__main__':
 for name,(label,color,kind) in PRESETS.items():render(name,label,color,kind);audio(name,kind)
 with wave.open(str(D/'silence.wav'),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(48000);f.writeframes(b'\0'*9600)
 (D/'manifest.json').write_text(json.dumps({k:{'label':v[0],'gif':k+'.gif','sound':k+'.wav','duration_ms':2000,'origin':'Original local text animation and nonmusical synthetic sound effect'} for k,v in PRESETS.items()},indent=2))
 for k in PRESETS:
  im=Image.open(D/(k+'.gif'));assert im.is_animated and im.n_frames>=10 and 'transparency' in im.info
  with wave.open(str(D/(k+'.wav'))) as f:assert f.getframerate()==48000 and f.getnframes()>0
 print(f'{len(PRESETS)} original animated GIFs + WAV effects verified; silent initial media.')
