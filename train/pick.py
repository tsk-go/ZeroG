# which pieces of curb are free ground, and which does a car cover? Judged on the ground itself, in comma10k's masks (folder masks/)
import cv2,numpy as np,json,os
from concurrent.futures import ProcessPoolExecutor
F,W,H=910.,1164,874; CAM=1.22; D=list(range(5,21))+list(range(22,42,2))
def one(f):
  m=cv2.imread('masks/'+f)
  if m is None or m.shape[:2]!=(H,W): return None
  rng=np.random.default_rng(int(f[:4])); mov=(m==(0x66,0xff,0)).all(2); road=(m==(0x20,0x20,0x40)).all(2)|(m==(0,0,0xff)).all(2); flat=road|(m==(0x60,0x80,0x80)).all(2)
  r=np.where(road[:,480:684].mean(1)>.04)[0]
  if not len(r): return None
  v0=float(np.clip(r[0]-4,350,520)); cells=[]
  for s in(-1,1):
    for base in(2.0,2.4,2.8,3.2,3.6):
      for d in D:
        y=base+rng.uniform(-.2,.2); x=np.repeat(np.linspace(d-.35,d+.35,5),7); yy=np.tile(np.linspace(y-.4,y+.4,7),5); u=(W/2+s*F*yy/x).astype(int); v=(v0+F*CAM/x).astype(int); k=(u>=0)&(u<W)&(v<H)
        if k.sum()<24: continue
        q=mov[v[k],u[k]].mean(); g=flat[v[k],u[k]].mean(); l=1 if q>.7 else 0 if q<.1 and g>.6 else -1
        if l<0: continue
        uu=W/2+s*F*y/d; h=F*.3/d; a,b=max(0,int(uu-h)),min(W,int(uu+h)); p=mov[int(v0+F*(CAM-.9)/d):int(v0+F*(CAM-.3)/d)+1,a:b]; old=p.mean() if p.size else 0
        cells.append((s,d,l,round(y,2),int(l==0 and old>.3)))
  return f,v0,cells
if __name__=='__main__':
  with ProcessPoolExecutor(2) as ex: out=[o for o in ex.map(one,sorted(os.listdir('masks')),chunksize=40) if o]
  json.dump(out,open('pick.json','w')); A=[c for o in out for c in o[2]]; print(len(out),'pictures',len(A),'cars',sum(c[2] for c in A),'behind',sum(c[4] for c in A))
