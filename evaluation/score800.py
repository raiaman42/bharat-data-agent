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
    g=abs(float(g)); gd=len(repr(g).rstrip('0').partition('.')[2])
    for v,d in nums(t):
        if abs(v-g)<=1e-6*max(1,g): return True
        if d is None:
            if abs(v-g)<=.005*g: return True
        elif abs(v-g)<=.5*10**-d+1e-9 and abs(v-g)<=.005*max(g,1e-9)+(.0051 if d>=2 else 0): return True
        elif d>gd and gd and abs(v-g)<=.5*10**-gd+1e-9: return True  # the reference itself is rounded
    return False
WORD=dict(zip('one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(),range(1,21)))
RANKW=r"(?:second |third |fourth )?[- ]?(?:highest|lowest|most|largest|smallest|greatest|fewest|hottest|coldest)"
def claims(t):
    t=t.replace('*','').replace('&','and'); out=set()
    for n in NAMES:
        e=re.escape(n)
        if re.search(rf"(?i)\b{e}\b(?: district)?(?:,? with [^.]{{0,60}},)? ?(?:had|has|have|is|was|recorded|spent|ranks|received|is the \w+ with)\b[^.\n:]{{0,40}}\b{RANKW}",t) or re.search(rf"(?i){RANKW}[^.\n]{{0,220}}?(?:\b(?:is|was|in|are)\b|:) ?(?:in |the |for )?\b{e}\b",t) or re.search(rf"(?i)\banswer:? ?{e}\b",t): out.add(n)
    return {n for n in out if not any(n!=m and n in m for m in out)}
key=lambda s:re.sub(r'[^a-z]','',s.lower().replace('&','and'))
def score(q,a):
    if a is None: return None
    if a.startswith('(failed'): return 'a'
    body=a.split('**Check these figures')[0]; ab=bool(ABS.search(body))
    if q['gold'] is None: return 'c' if ab else 'w'
    g=q['gold']
    if q['type']=='ranking':
        nm,fig=str(g[0]),g[1]; cl=claims(body); has=key(nm) in key(body)
        ns=[x for x in nums(body) if not (x[1]==0 and (1900<=x[0]<=2100 or x[0]<=31))]
        if has and (cl=={nm} or not cl) and (not ns or hit(fig,body)): return 'c'
        if cl or (ns and not ab): return 'w'
        return 'a' if ab else 'w'
    if q['question'].startswith('How many') and g[-1]<=20 and any(WORD.get(w.lower())==g[-1] for w in re.findall(r'[A-Za-z]+',body)[:12]): return 'c'
    if hit(g[-1],body): return 'c'
    return 'a' if ab else 'w'
Q=json.load(open(H+'questions800.json')); QI={q['id']:q for q in Q}
NAMES={str(q['gold'][0]) for q in Q if q['type']=='ranking'}
NAMES|={'Andhra Pradesh','Arunachal Pradesh','Assam','Bihar','Chhattisgarh','Goa','Gujarat','Haryana','Himachal Pradesh','Jharkhand','Karnataka','Kerala','Madhya Pradesh','Maharashtra','Manipur','Meghalaya','Mizoram','Nagaland','Odisha','Punjab','Rajasthan','Sikkim','Tamil Nadu','Telangana','Tripura','Uttar Pradesh','Uttarakhand','West Bengal','Delhi','Chandigarh','Puducherry','Lakshadweep','Ladakh','Jammu and Kashmir'}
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
