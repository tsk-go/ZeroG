# the voice of Sweet Spot: Kokoro (Apache 2.0) with a soft ding before and after, 48 kHz mono 16 bit as ZeroG asks. Args: folder
import sys,numpy as np,soundfile as sf
from scipy.signal import resample_poly,fftconvolve,butter,sosfilt
SR=48000
def note(m,d=.9,v=1.):                           # a small soft bell: a warm tone with a little wood at the start
  t=np.arange(int(d*SR))/SR; f=440*2**((m-69)/12)
  x=np.sin(2*np.pi*f*t)*np.exp(-t/.22)+.28*np.sin(2*np.pi*2*f*t)*np.exp(-t/.12)+.16*np.sin(2*np.pi*3.93*f*t)*np.exp(-t/.035)
  return x*np.minimum(1,t/.004)*v
rng=np.random.default_rng(2); n=int(.45*SR); ROOM=sosfilt(butter(2,[300,5200],'band',fs=SR,output='sos'),rng.standard_normal(n)*np.exp(-np.arange(n)/SR/.11)); ROOM/=np.sqrt((ROOM**2).sum())
def ding(notes,step=.085,v=.3):
  out=np.zeros(int(1.25*SR))
  for i,m in enumerate(notes): a=int(i*step*SR); x=note(m); out[a:a+len(x)]+=x[:len(out)-a]
  out=out+.35*fftconvolve(out,ROOM)[:len(out)]; out*=np.clip((len(out)-np.arange(len(out)))/(.3*SR),0,1); return out/np.abs(out).max()*v
BEFORE,AFTER,DONE=ding((79,84)),ding((88,),v=.22),ding((84,79),v=.26)       # up, a small high one, and down for the end
def phrase(voice,first=BEFORE,last=AFTER,lead=.34,tail=.06):
  a=int(lead*SR); b=a+len(voice)+int(tail*SR); out=np.zeros(b+len(last)); out[:len(first)]+=first[:len(out)]; out[a:a+len(voice)]+=voice; out[b:b+len(last)]+=last
  return np.tanh(out*1.05)/1.05*.95
def speak(k,text,voice):
  a,_=k.create(text,voice=voice,speed=1.0,lang='en-gb' if voice[0]=='b' else 'en-us'); e=np.where(np.abs(a)>.012)[0]; a=resample_poly(a[max(0,e[0]-300):e[-1]+1200],2,1); return a/np.abs(a).max()*.85
LINES={f'{s}-{d}':f'{s.capitalize()} spot on the {d}. Take over.' for s in('tight','medium','large') for d in('left','right')}|{'looking':'Looking for a spot.','over':'Search over.'}
if __name__=='__main__':                         # a mix of two voices, and the piano from dings.py
  from kokoro_onnx import Kokoro
  from dings import SETS
  k=Kokoro('kokoro-v1.0.onnx','voices-v1.0.bin'); S=k.get_voice_style; A=(.65*S('af_heart')+.35*S('af_nicole')).astype(np.float32)
  _,first,last,end,lead=SETS[5]
  for name,text in LINES.items():
    a,_=k.create(text,voice=A,speed=.95,lang='en-us'); e=np.where(np.abs(a)>.01)[0]; a=a[max(0,e[0]-400):e[-1]+1800]; a=resample_poly(a,2,1); a*=np.clip(np.arange(len(a))/480,0,1)*np.clip((len(a)-np.arange(len(a)))/1900,0,1); a=a/np.abs(a).max()*.8
    x=phrase(a,first,end if name=='over' else last,lead,.05); x=x/np.abs(x).max()*.9; sf.write(f'{sys.argv[1]}/{name}.wav',x,SR,subtype='PCM_16'); print(name,round(len(x)/SR,2),end=' | ')
