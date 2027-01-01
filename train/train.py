# python3 train.py net 24,40,64 9
import numpy as np,torch,torch.nn as nn,torch.nn.functional as F,sys,time
torch.manual_seed(0);np.random.seed(0);torch.set_num_threads(2)
class Map(nn.Module):
  def __init__(s,c):
    super().__init__(); a,b,d=c; s.c1=nn.Conv2d(1,a,3,2); s.c2=nn.Conv2d(a,b,3,2); s.c3=nn.Conv2d(b,d,3,2); s.o=nn.Linear(d*12,1)
  def forward(s,x):
    x=F.relu(s.c1(x)); x=F.relu(s.c2(x)); x=F.relu(s.c3(x)); return s.o(F.dropout(x.flatten(1),.12,s.training))[:,0]
def norm(x): return ((x-x.mean((1,2),keepdim=True))/(x.std((1,2),keepdim=True)+.06))[:,None]
yy,xx=torch.meshgrid(torch.arange(32.),torch.arange(40.),indexing='ij')
def dark(b):
  """a day picture turned into night: dim, headlights from below, lamps, grain"""
  n=len(b); k=torch.rand(n,1,1)*.35+.06; g=torch.rand(n,1,1)*.8; beam=1+g*((yy/31)[None]*2-1)*(1 if np.random.rand()<.8 else -1); y=b*k*beam
  for _ in range(np.random.randint(0,3)):
    cx,cy,r,a=torch.rand(n,1,1)*48-4,torch.rand(n,1,1)*22-4,torch.rand(n,1,1)*3+1,torch.rand(n,1,1)*.8*(torch.rand(n,1,1)<.4); y=y+a*torch.exp(-((xx[None]-cx)**2+(yy[None]-cy)**2)/(2*r*r))
  return (y+torch.randn_like(y)*(.004+.03*torch.rand(n,1,1))).clamp(0,1)
def report(name,net,xv,Y,t,sh=(5,6)):
  net.eval()
  with torch.no_grad(): q=torch.cat([torch.sigmoid(net(norm(b[:,sh[0]:sh[0]+32,sh[1]:sh[1]+40].float()/255))) for b in xv.split(4000)]).numpy()
  L,D,H,B=Y[:,0],Y[:,1],Y[:,2],Y[:,4]
  for nm,k in (('all',B>=0),('night',B<42)):
    for z,m in (('near 5-16 m',D<=16),('18-28 m',(D>16)&(D<=28)),('30-40 m',D>28)):
      c,h,e=[(x&k&m) for x in((L==1),(H==1),(L==0)&(H==0))]; print(f'{name:8} {nm:6} {z:12} cars {100*(q[c]>.5).mean():.1f}% of {c.sum()} | empty, car further on {100*(q[h]<.5).mean():.1f}% of {h.sum()} | plain {100*(q[e]<.5).mean():.1f}%',flush=True)
  return q
if __name__=='__main__':
  z=np.load('cuts.npz'); X,Y,I=z['x'],z['y'],z['i']; val=(I*2654435761%2**32)%10==0; xt=torch.tensor(X[~val]); Yt=Y[~val]; xv=torch.tensor(X[val]); Yv=Y[val]; del X
  yt=torch.tensor(Yt[:,0]).float(); ng=Yt[:,4]<42; w=np.ones(len(Yt),np.float32); w[Yt[:,0]==1]=3.0; w[Yt[:,2]==1]=1.7; w[ng]*=1.8; w[ng&(Yt[:,0]==1)]*=2.2; wt=torch.tensor(w); print(len(xt),len(xv),flush=True)
  name=sys.argv[1]; c=tuple(int(v) for v in sys.argv[2].split(',')); E=int(sys.argv[3]); net=Map(c); B=512; N=len(xt); opt=torch.optim.AdamW(net.parameters(),3e-3,weight_decay=2e-3); sch=torch.optim.lr_scheduler.OneCycleLR(opt,7e-3,total_steps=E*(N//B)); t=time.time()
  for e in range(E):
    net.train(); p=torch.randperm(N)
    for i in range(N//B):
      j=p[i*B:i*B+B]; dy,dx=np.random.randint(3,8),np.random.randint(3,10); b=xt[j][:,dy:dy+32,dx:dx+40].float()/255
      if np.random.rand()<.42: b=dark(b)
      b=norm(b)
      if np.random.rand()<.4: b=b+torch.randn_like(b)*.15*np.random.rand()
      l=(F.binary_cross_entropy_with_logits(net(b),yt[j]*.97+.015,reduction='none')*wt[j]).mean(); opt.zero_grad(); l.backward(); opt.step(); sch.step()
    print(e,round(time.time()-t),'s',flush=True)
  torch.save(net.state_dict(),name+'.pt'); print(name,sum(p.numel() for p in net.parameters()),'numbers'); report(name,net,xv,Yv,t)
