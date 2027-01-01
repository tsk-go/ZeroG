import cv2,numpy as np,json,os,random,urllib.request,concurrent.futures as cf,time,sys
F,W=910.,1164; Y=3.1; CAM=1.22; S=json.load(open(sys.argv[1])); random.seed(1)
car=[o for o in S if sum(c[2] for c in o[2])>=1]; no=[o for o in S if o not in car]; random.shuffle(no); S=car+no[:len(car)*2//3]; random.shuffle(S)
def one(o):
  f,v0,cells=o
  try: b=urllib.request.urlopen('https://raw.githubusercontent.com/commaai/comma10k/master/imgs/'+f,timeout=60).read()
  except Exception as e: return None
  g=cv2.imdecode(np.frombuffer(b,np.uint8),0)
  if g is None: return None
  P=[];L=[]
  for s,d,l in cells:
    if not l and sum(c[2] for c in cells)==0 and random.random()<.45: continue
    k=F/d/16.; u=W/2+s*F*Y/d; v=v0+F*(CAM-.75)/d     # 16 pixels a meter
    M=np.array([[k*s,0,u-26*k*s],[0,k,v-21*k]],np.float64) # the left side is mirrored, so one net reads both
    im=g if k<1.6 else cv2.GaussianBlur(g,(0,0),k*.38)
    p=cv2.warpAffine(im,M,(52,42),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE); P.append(p);L.append((l,d))
  return (np.array(P,np.uint8),np.array(L,np.uint8)) if P else None
t=time.time();A=[];B=[];I=[]
with cf.ThreadPoolExecutor(5) as ex:
  for n,r in enumerate(ex.map(one,S)):
    if r: A.append(r[0]);B.append(r[1]);I+= [n]*len(r[0])
    if n%500==0: print(n,len(S),round(time.time()-t),flush=True)
np.savez_compressed(sys.argv[2],x=np.concatenate(A),y=np.concatenate(B),i=np.array(I)); print('saved',sum(map(len,A)),np.concatenate(B)[:,0].mean(),flush=True)
