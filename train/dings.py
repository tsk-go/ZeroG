# six soft sounds to put before and after the voice: (before, after, end)
import numpy as np
from scipy.signal import fftconvolve,butter,sosfilt
SR=48000; rng=np.random.default_rng(5); T=lambda d:np.arange(int(d*SR))/SR; hz=lambda m:440*2**((m-69)/12)
def room(d,lo,hi,s): n=int(d*SR*3); r=sosfilt(butter(2,[lo,hi],'band',fs=SR,output='sos'),rng.standard_normal(n)*np.exp(-np.arange(n)/SR/d))*np.minimum(1,np.arange(n)/(.006*SR)); return r/np.sqrt((r**2).sum())*s
HALL,SMALL=room(.28,250,6000,.5),room(.13,300,5200,.35)
def part(f,t,ps,att=.003): return sum(a*np.sin(2*np.pi*f*r*t)*np.exp(-t/d) for r,a,d in ps)*np.minimum(1,t/att)
def bell(m): t=T(1.1); return part(hz(m),t,((1,1,.24),(2,.28,.12),(3.93,.16,.035)))
def vibes(m): t=T(1.5); return part(hz(m),t,((1,1,.5),(4,.22,.09),(10,.05,.02)))*(1+.18*np.sin(2*np.pi*5.5*t))
def kalimba(m): t=T(1.0); return part(hz(m),t,((1,1,.26),(2.0,.12,.1),(5.43,.2,.028),(8.9,.06,.012)),.0015)
def glass(m): t=T(1.4); return part(hz(m),t,((1,1,.42),(2.76,.14,.16),(5.4,.07,.07)),.014)
def harp(m,d=1.2):
  p=SR/hz(m); n=int(p); b=rng.uniform(-1,1,n); b=np.convolve(np.r_[b,b,b],np.ones(7)/7,'same')[n:2*n]; out=np.empty(int(d*SR)); buf=b.copy()
  for i in range(0,len(out),n): e=min(n,len(out)-i); out[i:i+e]=buf[:e]; buf=.498*(buf+np.roll(buf,1))
  return out*np.exp(-T(d)/.38)*1.6
def piano(m): t=T(1.4); f=hz(m); return sum(np.sin(2*np.pi*f*h*np.sqrt(1+.0004*h*h)*t)*np.exp(-t/(.55/h**.7))/h**1.5 for h in range(1,7))*np.minimum(1,t/.005)*.9
def pad(ms,d=.9):
  t=T(d); return sum(np.sin(2*np.pi*hz(m)*t+rng.uniform(0,6))+.5*np.sin(2*np.pi*hz(m)*1.003*t) for m in ms)/len(ms)*np.sin(np.pi*np.minimum(1,t/d))**1.5*.5
def put(inst,notes,step,peak,hall=HALL,extra=None):
  out=np.zeros(int(1.9*SR))
  for i,m in enumerate(notes):
    a=int(i*step*SR); x=inst(m); out[a:a+len(x)]+=x[:len(out)-a]*(1 if i==len(notes)-1 else .85)
  if extra is not None: out[:len(extra)]+=extra
  out=out+fftconvolve(out,hall)[:len(out)]; out*=np.clip((len(out)-np.arange(len(out)))/(.6*SR),0,1); return out/np.abs(out).max()*peak
#      name          before, after, when the search ends, and how long before the voice comes in
SETS=[('bells',   put(bell,(79,84),.085,.30,SMALL),put(bell,(88,),.08,.20,SMALL),put(bell,(84,79),.09,.25,SMALL),.34),
      ('thumb piano',put(kalimba,(72,76,79),.075,.34,SMALL),put(kalimba,(84,),.08,.24,SMALL),put(kalimba,(79,72),.1,.28,SMALL),.40),
      ('vibraphone',put(vibes,(72,79),.12,.30),put(vibes,(76,),.1,.20),put(vibes,(79,72),.13,.26),.46),
      ('harp',    put(harp,(67,72,76,79),.05,.34),put(harp,(84,),.05,.22),put(harp,(79,76,72),.06,.28),.42),
      ('glass',   put(glass,(76,83),.11,.27,extra=pad((64,71),.8)*.5),put(glass,(88,),.1,.18),put(glass,(83,76),.12,.24),.46),
      ('piano',   put(piano,(60,67,76),.07,.32),put(piano,(72,79),.0,.20),put(piano,(67,60),.12,.26),.44)]
