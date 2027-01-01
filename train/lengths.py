# car lengths for StarPilot's cars, from Transport Canada's vehicle measurements (served by NHTSA): same make, model and year, wheelbase within 6 cm
import json,glob,re,statistics as st,sys,collections
from opendbc.car.values import PLATFORMS
R=collections.defaultdict(list)
for f in glob.glob('cvs/*.json'):
  try: d=json.load(open(f))
  except Exception: continue
  y=int(re.search(r'(\d{4})-',f)[1])
  for r in d['Results']:
    s={x['Name']:x['Value'] for x in r['Specs']}
    try: R[s['Make'].upper()].append((y,re.sub(r'[^A-Z0-9 ]',' ',s['Model'].upper()),int(float(s['OL']))/100,int(float(s['WB']))/100))
    except (KeyError,ValueError,TypeError): pass
print({k:len(v) for k,v in R.items()})
SKIP={'HYBRID','ELECTRIC','PLUG','IN','EV','WITH','WITHOUT','LKAS','LFA','AWD','FWD','NEW','ENERGY','SEDAN','HATCHBACK','SUV','HYBRIDS'}
def years(n):
  m=re.search(r'(\d{4})(?:-(\d{2}))?((?:, ?\d{4}(?:-\d{2})?)*)',n); o=set()
  for a,b in re.findall(r'(\d{4})(?:-(\d{2}))?',n): o|=set(range(int(a),(2000+int(b) if b else int(a))+1))
  return o
out={};none=[];wide=[]
for k,p in PLATFORMS.items():
  c=p.config; L=[]
  for d in c.car_docs:
    n=re.sub(r'\(.*?\)','',d.name); ys=years(n); w=re.sub(r'[^A-Z0-9 ]',' ',re.sub(r'\d{4}(-\d{2})?|,','',n).upper()).split()
    if len(w)<2: continue
    mk=w[0]; toks=[t for t in w[1:] if t not in SKIP]
    if not toks: continue
    j=''.join(toks[:2])
    for y,mod,ol,wb in R.get(mk,[]):
      f=mod.replace(' ','')
      if y in ys and abs(wb-c.specs.wheelbase)<=.06 and (f.startswith(''.join(toks)) or f.startswith(toks[0]) and all(t in mod.split() or t in f for t in toks[:2])): L.append(ol)
  if L:
    m=st.median(L)
    if max(L)-min(L)>.25: wide.append((k,min(L),m,max(L)))
    out[k]=round(m,2)
  else: none.append(k)
json.dump(dict(sorted(out.items())),open(sys.argv[1],'w'),indent=0,separators=(',',':')); print('found',len(out),'of',len(PLATFORMS)); print('no match',len(none),none[:200]); print('spread',wide[:20])
r=[(v/PLATFORMS[k].config.specs.wheelbase,k) for k,v in out.items()]; q=sorted(x for x,_ in r); print('length / wheelbase: median %.3f, 5%% %.3f, 95%% %.3f'%(st.median(q),q[len(q)//20],q[-len(q)//20])); e=[abs(v-1.7*PLATFORMS[k].config.specs.wheelbase) for k,v in out.items()]; print('worked out from wheelbase is off by %.2f m on average, at most %.2f'%(st.mean(e),max(e)))
for k in('TOYOTA_SIENNA_4TH_GEN','TOYOTA_COROLLA_TSS2','FORD_F_150_MK14','HONDA_CIVIC_2022','CHEVROLET_BOLT_EUV','HYUNDAI_IONIQ_5'): print(k,out.get(k))
