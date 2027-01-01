import numpy as np,torch,torch.nn as nn,torch.nn.functional as F,sys,time
torch.manual_seed(0);torch.set_num_threads(2)
X=[];Y=[];D=[];I=[]
for k in(1,2):
  z=np.load(f'p{k}.npz');X.append(z['x']);Y.append(z['y'][:,0]);D.append(z['y'][:,1]);I.append(z['i']+k*100000)
X,Y,D,I=map(np.concatenate,(X,Y,D,I)); val=(I*2654435761%2**32)%10==0   # whole pictures are held back, never parts of one
print(len(X),'cuts from',len(set(I)),'pictures,',int(Y.sum()),'cars, held back',int(val.sum()))
xt,yt=torch.tensor(X[~val]),torch.tensor(Y[~val]).float(); xv,yv=torch.tensor(X[val]),Y[val]; dv=D[val]
def norm(x): x=x.float()/255; return ((x-x.mean((1,2),keepdim=True))/(x.std((1,2),keepdim=True)+.06))[:,None]
class Net(nn.Module):
  def __init__(s,c): 
    super().__init__(); a,b,d=c; s.c1=nn.Conv2d(1,a,3,2); s.c2=nn.Conv2d(a,b,3,2); s.c3=nn.Conv2d(b,d,3,2); s.o=nn.Linear(d*6,1)
  def forward(s,x):
    x=F.relu(s.c1(x)); x=F.relu(s.c2(x)); x=F.relu(s.c3(x))      # 32x40 -> 15x19 -> 7x9 -> 3x4
    x=torch.cat([x[:,:,i].amax(-1) for i in range(3)]+[x[:,:,i].mean(-1) for i in range(3)],1); return s.o(F.dropout(x,.1,s.training))[:,0]
def auc(p,y): o=np.argsort(p); r=np.empty(len(p)); r[o]=np.arange(len(p)); n=y.sum(); return (r[y==1].sum()-n*(n-1)/2)/(n*(len(y)-n))
def test(net):
  net.eval()
  with torch.no_grad(): return torch.cat([torch.sigmoid(net(norm(b[:,5:37,6:46]))) for b in xv.split(2000)]).numpy()
for name,c in (('small',(8,16,24)),('medium',(16,32,48))):
  net=Net(c); E=14; B=256; opt=torch.optim.AdamW(net.parameters(),3e-3,weight_decay=1e-3); N=len(xt); sch=torch.optim.lr_scheduler.OneCycleLR(opt,6e-3,total_steps=E*(N//B)); w=((1-yt.mean())/yt.mean()).sqrt(); t=time.time()
  for e in range(E):
    net.train(); p=torch.randperm(N)
    for i in range(N//B):
      j=p[i*B:i*B+B]; b=xt[j]; dy,dx=np.random.randint(0,11),np.random.randint(0,13); b=norm(b[:,dy:dy+32,dx:dx+40])
      if np.random.rand()<.5: b=b+torch.randn_like(b)*.15*np.random.rand()
      l=F.binary_cross_entropy_with_logits(net(b),yt[j]*.96+.02,pos_weight=w); opt.zero_grad(); l.backward(); opt.step(); sch.step()
  q=test(net); print(name,sum(p.numel() for p in net.parameters()),'numbers, %.0f s'%(time.time()-t),'| ranking %.4f'%auc(q,yv),'| right %.1f%%'%(100*((q>.5)==yv).mean()),'| cars found %.1f%%, empty called car %.1f%%'%(100*(q[yv==1]>.5).mean(),100*(q[yv==0]>.5).mean()),'| by distance',[(int(d),round(100*((q[dv==d]>.5)==yv[dv==d]).mean(),1)) for d in sorted(set(dv))],flush=True)
  torch.save(net.state_dict(),f'{name}.pt'); np.savez('val_'+name,q=q,y=yv,x=xv.numpy(),d=dv)
