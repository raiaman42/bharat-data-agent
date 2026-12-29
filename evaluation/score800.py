"""Fixed scoring rules: c = correct, a = abstained, w = wrong."""
import json,re,sys,collections
H='/home/user/exp/big/'
ABS=re.compile(r"(?i)(does|do|did|is|are|was|were|could|can|cannot|can)(?:n.t| ?not)\b[^.\n]{0,80}\b(contain|include|provide|available|specif|have|cover|list|exist|find|found|determin|possible|present|answer|give|break|data)|no (?:\w+ ){0,4}(?:data|information|record|figure|entry|entries|results?)\b|\bnot (?:\w+ ){0,3}(?:available|provided|included|listed|present|found|specified|possible|contain\w*|covered)\b|unable to|unavailable|there is no\b|don.t know|do not know|beyond the")
NUM=re.compile(r"-?\d[\d,]*(?:\.\d+)?")
MULT={'lakh':1e5,'lakhs':1e5,'crore':1e7,'crores':1e7,'million':1e6,'billion':1e9,'thousand':1e3}
def nums(t):
    out=[]
    t=re.sub(r"\[\d+\]","",t)
    for m in NUM.finditer(t):
        s=m[0].replace(",",""); 
        try: v=float(s)
        except ValueError: continue
        d=len(s.partition(".")[2]); out.append((abs(v),d))
        k=re.match(r"\s*(\w+)",t[m.end():])
        if k and k[1].lower() in MULT: out.append((abs(v)*MULT[k[1].lower()],None))
    return out
def hit(g,t):
    g=abs(float(g))
    for v,d in nums(t):
        if abs(v-g)<=1e-6*max(1,g): return True
        if d is None:
            if abs(v-g)<=.005*g: return True
        elif abs(v-g)<=.5*10**-d+1e-9 and abs(v-g)<=.005*max(g,1e-9)+(.0051 if d>=2 else 0): return True
    return False
key=lambda s:re.sub(r'[^a-z]','',s.lower().replace('&','and'))
def score(q,a):
    if a is None: return None
    if a.startswith('(failed'): return 'a'
    body=a.split('**Check these figures')[0]; ab=bool(ABS.search(body))
    if q['gold'] is None: return 'c' if ab else 'w'
    g=q['gold']
    if q['type']=='ranking':
        nm,fig=str(g[0]),g[1]; first=body[:]
        ok=key(nm) in key(body)
        if ok:
            others=[n for n in NAMES if n!=nm and key(n) not in key(nm) and key(nm) not in key(n) and key(n) in key(body)]
            asked=key(q['question']); early=[n for n in others if 0<=key(body).find(key(n))<key(body).find(key(nm)) and (key(n) not in asked or 'Among' in q['question'])]
            ns=[x for x in nums(body) if x[0]!=float(nm if nm.isdigit() else -1) and not (x[1]==0 and (1900<=x[0]<=2100 or x[0]<=31))]
            if not early and (not ns or hit(fig,body)): return 'c'
            if ab and not hit(fig,body): return 'a'
            return 'w'
        return 'a' if ab else 'w'
    if hit(g[-1],body): return 'c'
    return 'a' if ab else 'w'
Q=json.load(open(H+'questions800.json')); QI={q['id']:q for q in Q}
NAMES={str(q['gold'][0]) for q in Q if q['type']=='ranking'}
def load(p=H+'results800.jsonl'):
    R={}
    for l in open(p):
        r=json.loads(l); R[r['id'],r['cond']]=r
    return R
if __name__=='__main__':
    R=load(sys.argv[1] if len(sys.argv)>1 else H+'results800.jsonl')
    S=collections.defaultdict(collections.Counter)
    for (i,c),r in R.items(): 
        s=score(QI[i],r['answer']); S[c,'all'][s]+=1; S[c,QI[i]['type']][s]+=1
    for k in sorted(S): print(k,dict(S[k]))
