import json,collections,glob,statistics as st
from math import comb,sqrt
from score800 import *
R=load(); K=json.load(open('mask_key.json')); J={};N={}
for f in sorted(glob.glob('/home/user/verify/labels/labels*.json')):
    for m,v in json.load(open(f)).items(): J[tuple(K[m])]=v['label'];N[tuple(K[m])]=v['note']
for k in(('A007','fast'),('A119','fast')): J[k]='w'   # gave a trend instead of the average: an answer to another question, not a refusal
ids=sorted({k[0] for k in R}); S={}
for i in ids:
    for c in('closed','rag','sql'): S[i,c]=J[i,c]
    S[i,'full']=J[i,'fast'] if (i,'fast') in J else J[i,'sql']
def mc(a,b,I):
    x=sum(S[i,a]=='c'!=S[i,b] for i in I);y=sum(S[i,b]=='c'!=S[i,a] for i in I);n=x+y
    return x,y,min(1,2*sum(comb(n,k) for k in range(min(x,y)+1))/2**n)
def wil(k,n,z=1.96):
    p=k/n;d=1+z*z/n;m=(p+z*z/2/n)/d;h=z*sqrt(p*(1-p)/n+z*z/4/n/n)/d;return round(100*(m-h),1),round(100*(m+h),1)
if __name__=='__main__':
    T=['lookup','ranking','aggregate','comparison','unanswerable']
    print('n',len(ids))
    for c in('closed','rag','sql','full'):
        C=collections.Counter(S[i,c] for i in ids);n=len(ids);print(c,dict(C),f"{C['c']/n:.3f}",wil(C['c'],n),'rel',round((C['c']-C['w'])/n,3))
        for t in T:
            I=[i for i in ids if QI[i]['type']==t];C=collections.Counter(S[i,c] for i in I);print('   ',t,len(I),dict(C))
    ans=[i for i in ids if QI[i]['gold'] is not None];un=[i for i in ids if i not in ans]
    for a,b in(('sql','rag'),('full','sql'),('full','rag')):
        for nm,I in(('all',ids),('answerable',ans),('unans',un)): print(a,b,nm,mc(a,b,I))
    F=[i for i in ids if (i,'fast') in J];print('fast',len(F),collections.Counter(J[i,'fast'] for i in F),[i for i in F if J[i,'fast']!='c'],'unans',sum(i in un for i in F))
    print(' sql on same',collections.Counter(J[i,'sql'] for i in F),'fixed',[i for i in F if J[i,'fast']=='c'!=J[i,'sql']],'broke',[i for i in F if J[i,'sql']=='c'!=J[i,'fast']])
    W=[i for i in ids if 'Check these figures' in R[i,'sql']['answer']];print('warn',len(W),collections.Counter(J[i,'sql'] for i in W))
    print('warned wrong',[i for i in W if J[i,'sql']=='w'])
    for c in('closed','rag','sql','fast'): print(c,'median s',st.median(R[i,c]['sec'] for i in ids if R[i,c]['answer'] is not None))
    core=lambda i:not False
    print('sql wrong',[i for i in ids if S[i,'sql']=='w'])
