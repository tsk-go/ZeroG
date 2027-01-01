# the trained net as text a module may carry: names, shapes and 16-bit numbers
import torch,json,base64,numpy as np,sys
s=torch.load('medium.pt'); out={k:[list(v.shape),base64.b64encode(v.numpy().astype('<f2').tobytes()).decode()] for k,v in s.items()}
json.dump(out,open(sys.argv[1],'w'),separators=(',',':')); print({k:v[0] for k,v in out.items()})
