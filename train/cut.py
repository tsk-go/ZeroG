# cuts those pieces out of comma10k's pictures (folder imgs/)
import cv2,numpy as np,json,random,time
from concurrent.futures import ProcessPoolExecutor
F,W=910.,1164; CAM=1.22; cv2.setNumThreads(1)
def one(a):
  n,(f,v0,cells)=a; random.seed(n); g=cv2.imread('imgs/'+f,0)
  if g is None or not cells: return None
  br=float(g[200:700].mean()); night=br<42; P=[];L=[]; cars=sum(c[2] for c in cells); hard=sum(c[4] for c in cells); busy=cars+hard>4
  for s,d,l,y,h in cells:
    keep=1. if (l and (night or d<9)) else .75 if l else (.9 if night else .55) if h else (.35 if busy else .07)*(2.2 if night else 1)
    if random.random()>keep: continue
    k=F/d/16.; u=W/2+s*F*y/d; v=v0+F*(CAM-.75)/d; M=np.array([[k*s,0,u-26*k*s],[0,k,v-21*k]],np.float64); im=g if k<1.6 else cv2.GaussianBlur(g,(0,0),k*.38)
    P.append(cv2.warpAffine(im,M,(52,42),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)); L.append((l,d,h,round(y*10),min(255,int(br))))
  return n,np.array(P,np.uint8),np.array(L,np.uint8)
if __name__=='__main__':
  S=json.load(open('pick.json')); t=time.time(); A=[];B=[];I=[]
  with ProcessPoolExecutor(2) as ex:
    for r in ex.map(one,list(enumerate(S)),chunksize=30):
      if r and len(r[1]): A.append(r[1]);B.append(r[2]);I+=[r[0]]*len(r[1])
  B=np.concatenate(B); np.savez('cuts.npz',x=np.concatenate(A),y=B,i=np.array(I)); print('saved',len(B),'cars',B[:,0].sum(),'further on',B[:,2].sum(),'night',(B[:,4]<42).sum(),'night cars',(B[:,0]*(B[:,4]<42)).sum(),'%.0f s'%(time.time()-t))
