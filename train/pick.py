import cv2,numpy as np,json,os
F,W,H=910.,1164,874; D=[6,7,8,9,10,11,12,13,14,16,18]; Y=3.1; CAM=1.22
out=[];cnt=np.zeros((2,len(D)),int);hz=[]
for n,f in enumerate(sorted(os.listdir('masks'))):
  m=cv2.imread('masks/'+f)
  if m is None or m.shape[:2]!=(H,W): continue
  mov=(m==(0x66,0xff,0)).all(2); road=(m==(0x20,0x20,0x40)).all(2)|(m==(0,0,0xff)).all(2)
  r=np.where(road[:,480:684].mean(1)>.04)[0]
  if not len(r): continue
  v0=float(np.clip(r[0]-4,350,520)); hz.append(v0); it=mov.astype(np.float32); it=cv2.integral(it)
  cells=[]
  for s in(-1,1):
    for k,d in enumerate(D):
      u=W/2+s*F*Y/d; h=F*.3/d; a,b=int(u-h),int(u+h); c,e=int(v0+F*(CAM-.9)/d),int(v0+F*(CAM-.3)/d)
      a=max(0,a); b=min(W,b)
      if b-a<h or e>=H: continue
      q=(it[e,b]-it[c,b]-it[e,a]+it[c,a])/((b-a)*(e-c)); l=1 if q>.6 else 0 if q<.08 else -1
      if l>=0: cells.append((s,d,l)); cnt[l,k]+=1
  out.append((f,v0,cells))
done=set(o[0] for o in json.load(open('sel.json')));out=[o for o in out if o[0] not in done];json.dump(out,open('sel2.json','w')); print(len(out),'pictures'); print('distance',D); print('empty',cnt[0]); print('car  ',cnt[1]); print('horizon',np.percentile(hz,[5,50,95]))
p=[o for o in out if sum(c[2] for c in o[2])>=1]; print('with a car at the side',len(p),'| with two or more',len([o for o in out if sum(c[2] for c in o[2])>=3]))
