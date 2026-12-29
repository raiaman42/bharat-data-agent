import sys,os,json,time,threading,subprocess,queue
from pathlib import Path
os.environ.update(BHARAT_RECORD="0",BHARAT_CTX="16384")
H=str(Path(__file__).resolve().parent)+"/"; R=str(Path(H).parent); sys.path[:0]=[R]
from app import config,llm,agent,store,quick,analyse,misses
import start
os.makedirs(H+"out",exist_ok=True); config.DB=Path(H+"corpus.db"); config.SESSIONS=Path(H+"sessions"); config.SESSIONS.mkdir(exist_ok=True)
NP=int(os.environ.get("NP","4")); LIMIT=int(os.environ.get("LIMIT","800")); CONDS=os.environ.get("CONDS","fast,sql,rag,closed").split(",")
PART=int(os.environ.get("PART","0")); PARTS=int(os.environ.get("PARTS","1")); OUT=H+f"out/part-{PART}.jsonl"; B=start.llama_server()
Q=json.load(open(H+"questions800.json"))[:LIMIT][PART::PARTS]
def launch(a,port,n):
    subprocess.Popen([B,*map(str,a),"--host","127.0.0.1","--port",str(port)],stdout=open(H+"out/"+n+".log","w"),stderr=subprocess.STDOUT,env={**os.environ,"LLAMA_API_KEY":config.MODEL_KEY})
    while not llm.healthy(port): time.sleep(.5)
launch(["-m",R+"/models/all-MiniLM-L6-v2-Q8_0.gguf","--embeddings","--pooling","mean","-c",8192,"-b",2048,"-ub",2048,"-t",1],config.EMBED_PORT,"embed")
launch(["-m",R+"/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf","--jinja","-c",57344 if NP==4 else 14336*NP,"-np",NP,"-kvu","--cache-ram",0,"-t",os.environ.get("T","4")],config.CHAT_PORT,"chat")
done={(json.loads(l)["id"],json.loads(l)["cond"]) for l in open(OUT)} if os.path.exists(OUT) else set()
lk=threading.Lock()
def put(**r):
    with lk:
        with open(OUT,"a") as f: f.write(json.dumps(r,ensure_ascii=False)+"\n")
RAG=("You answer questions about Indian government open data. Use only the figures in the rows below. If they do not contain "
     "the answer, say that the data does not contain it. Be brief and give the figure.")
def closed(q): return llm.chat([{"role":"system","content":"You answer questions about Indian government statistics. Be brief and give the figure. If you do not know it, say so."},{"role":"user","content":q}],max_tokens=200)["content"],None
def rag(q):
    hits=store.search(q,8); ctx="\n".join(f"[{i}] {h['text']}" for i,h in enumerate(hits,1))
    return llm.chat([{"role":"system","content":RAG},{"role":"user","content":f"Rows:\n{ctx}\n\nQuestion: {q}"}],max_tokens=400)["content"],[h['text'] for h in hits]
def sql(q):
    s=agent.Session()
    def send(ev):
        if ev["type"]=="approval":
            w=agent.runs[s.id].waiting[ev["id"]]; w["decision"]="deny"; w["event"].set()
    agent.turn(s,"/model "+q,"ask",send); m=s.messages[-1]
    return m["content"],[{k:x[k] for k in("type","name","args","text") if k in x} for x in m["steps"] if x["type"] in("tool_call","tool_result","notice")]
def fast(q):
    h=quick.answer(q) or analyse.answer(q); return (h[0] if h else None),None
fn=dict(closed=closed,rag=rag,sql=sql,fast=fast); jobs=queue.Queue()
for c in CONDS:
    for q in Q:
        if (q["id"],c) not in done: jobs.put((c,q))
def work(k):
    while True:
        try: c,q=jobs.get_nowait()
        except queue.Empty: return
        b=time.time()
        try: a,x=fn[c](q["question"])
        except Exception as e: a,x=f"(failed: {e!r})",None
        put(id=q["id"],cond=c,answer=a,steps=x,sec=round(time.time()-b,2))
ts=[threading.Thread(target=work,args=(k,)) for k in range(NP)]
[t.start() for t in ts]; [t.join() for t in ts]; print("ALL DONE",flush=True)
subprocess.run(["pkill","-P",str(os.getpid())])
