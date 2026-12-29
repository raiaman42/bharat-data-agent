import sys,os,json,zlib,sqlite3,shutil,subprocess,time,array
R='/home/user/raiaman42/bharat-data-agent'; sys.path[:0]=[R,'/home/user/exp/big']
from app import config,llm,store
from added import A
from pathlib import Path
DB=Path('/home/user/exp/big/corpus.db'); shutil.copy(R+'/data/rag.db',DB); config.DB=DB
B="/home/user/exp/llama.cpp/build/bin/llama-server"
p=subprocess.Popen([B,"-m",R+"/models/all-MiniLM-L6-v2-Q8_0.gguf","--embeddings","--pooling","mean","-c","8192","-b","2048","-ub","2048","--host","127.0.0.1","--port",str(config.EMBED_PORT)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={**os.environ,"LLAMA_API_KEY":config.MODEL_KEY})
while not llm.healthy(config.EMBED_PORT): time.sleep(.3)
L=sqlite3.connect(f'file:{R}/data/library.db?mode=ro',uri=True); info={}
for n in A:
    t,org,b=L.execute('select title,org,body from sets where n=?',(n,)).fetchone(); d=json.loads(zlib.decompress(b))
    cols=d['columns']; main,tot=d['data']
    names={c['name'] for c in cols}; assert all(c in names for c,_ in A[n]),(n,names)
    tb=store.add_dataset({"id":d['id'],"title":t,"org":org,"description":t,"url":d['url'],"total":d['total'],"updated":d.get('updated','')},[(c['name'],c['label']) for c in cols],[dict(zip([c['name'] for c in cols],r)) for r in [*main,*tot]])
    info[n]=dict(table=tb,title=t,cols=[c['name'] for c in store.datasets() if 0] )
c=sqlite3.connect(DB)
import re
S={'assam','bihar','goa','gujarat','kerala','odisha','punjab','rajasthan'}
for n,i in info.items():
    cs=[x[1] for x in c.execute(f'pragma table_info("{i["table"]}")')]; i['cols']=cs
    rows=c.execute(f'select * from "{i["table"]}"').fetchall()
    i['place']=max(cs,key=lambda k:sum(str(r[cs.index(k)]).strip().lower() in S for r in rows)); i['n']=len(rows)
    i['places']=[r[cs.index(i['place'])] for r in rows]
json.dump(info,open('info.json','w'),indent=0); p.terminate()
print(len(info),c.execute('select count(*),sum(rows) from datasets').fetchone(),c.execute('select count(*) from chunks').fetchone())
import collections
print(collections.Counter(x for i in info.values() for x in i['places']).most_common()[34:])
