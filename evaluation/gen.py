import sqlite3,random,re,json,collections
DB='/home/user/exp/big/corpus.db'
import sys; sys.path.insert(0,'/home/user/exp/big')
from added import A,NOSUM
c=sqlite3.connect(f'file:{DB}?mode=ro',uri=True); random.seed(2026)
def q(s): return c.execute(s).fetchall()
J="state_ut_wise_capacity_inmate_populatio"; T="state_ut_wise_number_of_ihhls_constructe"; R="state_ut_wise_length_of_pmgsy_roads_by_t"
W="average_mahatma_gandhi_national_rural_em"; X="state_ut_wise_expenditure_made_on_water"; M="district_wise_total_msme_registered_manu"
K="annual_and_seasonal_mean_temperature_of"; C="state_ut_wise_convicts_confined_in_major"; P="month_wise_progress_report_of_pmjdy_by_p"
H="state_ut_wise_number_of_complying_and_no"; B="allocations_for_the_welfare_of_children"; D="current_daily_price_of_various_commoditi"
WG="average_wage_rate_per_day_per_person_rs"
STD=set('Andhra Pradesh|Arunachal Pradesh|Assam|Bihar|Chhattisgarh|Goa|Gujarat|Haryana|Himachal Pradesh|Jharkhand|Karnataka|Kerala|Madhya Pradesh|Maharashtra|Manipur|Meghalaya|Mizoram|Nagaland|Odisha|Punjab|Rajasthan|Sikkim|Tamil Nadu|Telangana|Tripura|Uttar Pradesh|Uttarakhand|West Bengal|Delhi|Chandigarh|Puducherry|Lakshadweep|Ladakh|Jammu and Kashmir|Andaman and Nicobar Islands|Dadra and Nagar Haveli|Daman and Diu|Dadra and Nagar Haveli and Daman and Diu'.split('|'))
FULL={'A & N Islands':'Andaman and Nicobar Islands','A&N Islands':'Andaman and Nicobar Islands','Andaman and Nicobar':'Andaman and Nicobar Islands','D & N Haveli':'Dadra and Nagar Haveli','Dadra & Nagar Haveli':'Dadra and Nagar Haveli','Daman & Diu':'Daman and Diu','Jammu & Kashmir':'Jammu and Kashmir','Puducherry':'Puducherry','Puducherrry':'Puducherry','Puducherry ':'Puducherry','DADAR AND NAGAR HAVELI':'Dadra and Nagar Haveli'}
def nm(s):
    s=re.sub(r'\s*&\s*',' and ',s.strip()) if s not in FULL else s
    s={'Andaman and Nicobar':'Andaman and Nicobar Islands','Orissa':'Odisha','Chattisgarh':'Chhattisgarh','Tamilnadu':'Tamil Nadu','Pondicherry':'Puducherry','Uttrakhand':'Uttarakhand','NCT of Delhi':'Delhi'}.get(s,s)
    if s in FULL: return FULL[s]
    return re.sub(r'\bAnd\b','and',s.title()) if s.isupper() else s
esc=lambda s:s.replace("'","''")
# measure: table, column, place column, "highest ___ " noun, phrase with {p}, tag
MS=[]
for g in('male','female','total'):
    w={'male':'male ','female':'female ','total':''}[g]
    MS+=[(J,f'inmate_population_{g}','state_ut',f'number of {w}prisoners at the end of 2017',f'the number of {w}prisoners in {{p}} at the end of 2017'),
         (J,f'available_capacity_{g}','state_ut',f"jail capacity for {w}prisoners in 2017",f"the jail capacity for {w}prisoners in {{p}} in 2017"),
         (J,f'occupancy_rate_in_{g}','state_ut',f"jail occupancy rate{' for '+w+'prisoners' if w else ''} in 2017",f"the jail occupancy rate{' for '+w+'prisoners' if w else ''} in {{p}} in 2017")]
CR={'murder':'murder','rape':'rape','attempt_to_murder':'attempt to murder','dowry_deaths':'dowry deaths','thefts':'theft'}
for k,v in CR.items():
    for y in(2014,2015,2016): MS.append((C,f'{k}_{y}','state_ut',f'number of convicts in jail for {v} in {y}',f'the number of convicts in jail for {v} in {{p}} in {y}'))
MS.append((T,'no_of_ihhls_constructed','state_ut','number of household toilets (IHHLs) constructed under Swachh Bharat Mission - Gramin','the number of household toilets (IHHLs) constructed in {p} under Swachh Bharat Mission - Gramin'))
for a,b in(('c_2016_17','2016-17'),('c_2017_18','2017-18'),('c_2018_19','2018-19'),('c_2019_20','2019-20')):
    MS.append((X,a,'state_ut',f'MGNREGA expenditure on water related works in {b}',f'the MGNREGA expenditure on water related works in {{p}} in {b}'))
N='name_of_state_ut_col_2'
MS+=[(R,'surfaced_total_length_col_3_col_6_col_7',N,'total length of PMGSY roads as on 31 March 2017','the total length of PMGSY roads in {p} as on 31 March 2017'),
     (R,'unsurfaced_col_7',N,'length of unsurfaced PMGSY roads as on 31 March 2017','the length of unsurfaced PMGSY roads in {p} as on 31 March 2017'),
     (R,'surfaced_bt_cc_col_5',N,'length of BT/CC surfaced PMGSY roads as on 31 March 2017','the length of BT/CC surfaced PMGSY roads in {p} as on 31 March 2017'),
     (H,'no_of_locations_monitored','state_uts','number of locations monitored for heavy metals in 2017','the number of locations monitored for heavy metals in {p} in 2017')]
for m in('lead','iron_total','arsenic','nickel'):
    MS.append((H,f'{m}_non_complying','state_uts',f"number of locations not complying on {m.replace('_total','')} in 2017",f"the number of locations not complying on {m.replace('_total','')} in {{p}} in 2017"))
info=json.load(open('/home/user/exp/big/info.json')); NS=set(); ADD=set(); DIRTY=set()
for n,i in info.items():
    if any(re.search(r'(?i)total|india|foreign|other|institution|kvic|mahe|&? telangana$| and ladakh|tamil nadu and',str(p)) for p in i['places'] if p!='Telangana'): DIRTY.add(i['table'])
    ADD.add(i['table'])
    if int(n) in NOSUM: NS.add(i['table'])
    for col,ph in A[int(n)]: MS.append((i['table'],col,i['place'],ph.replace('{p}',''),'the '+ph.replace('{p}',' in {p}')))
vals={m[:2]:[(p,v) for p,v in q(f'select "{m[2]}","{m[1]}" from {m[0]}') if v is not None] for m in MS}
pool=collections.defaultdict(list); seen=set()
def add(t,fam,ques,sql):
    ques=ques[0].upper()+ques[1:]
    if ques in seen: return
    if sql:
        r=q(sql); assert r and r[0][-1] is not None,(ques,sql)
    seen.add(ques); pool[t,fam].append((ques,sql))
ask=lambda np:random.choice([f'What was {np}?',f'Tell me {np}.',f'What is the figure for {np[4:]}?',f'I need {np}. What was it?'])
for tb,col,pc,n,np in MS:
    v=vals[tb,col]; fam=tb; dirty=tb in DIRTY;
    if not all(isinstance(x[1],(int,float)) for x in v): v=[x for x in v if isinstance(x[1],(int,float))]; dirty=True
    if True: pass
     
    src=f'from {tb} where "{pc}"='
    nz=[x for x in v if x[1] and (tb not in ADD or nm(x[0]) in STD)]
    if len(nz)<8: continue
    for p,_ in nz: add('lookup',fam,ask(np.format(p=nm(p))),f"select {col} {src}'{esc(p)}'")
    s=sorted(v,key=lambda x:-x[1])
    for k,w in () if dirty else ((0,'highest'),(1,'second highest'),(2,'third highest'),(3,'fourth highest')):
        if len({x[1] for x in s[max(0,k-1):k+2]})==len(s[max(0,k-1):k+2]): add('ranking',fam,random.choice([f'Which state or union territory had the {w} {n}?',f'Name the state or union territory with the {w} {n}.']),f'select "{pc}",{col} from {tb} order by {col} desc limit 1 offset {k}')
    if s[-1][1]!=s[-2][1] and not dirty and s[-1][1]: add('ranking',fam,f'Which state or union territory had the lowest {n}?',f'select "{pc}",{col} from {tb} where {col} is not null order by {col} limit 1')
    big=nz[:] 
    for _ in range(6):
        a=random.sample(big,min(4,len(big)))
        if len({x[1] for x in a})==len(a): 
            L=[nm(x[0]) for x in a]; add('ranking',fam,f"Among {', '.join(L[:-1])} and {L[-1]}, which had the highest {n}?",f'select "{pc}",{col} from {tb} where "{pc}" in ({",".join(repr(x[0]) for x in a)}) order by {col} desc limit 1')
    rate='rate' in col or tb in NS
    if not rate:
        for _ in range(8):
            a=random.sample(big,3); L=[nm(x[0]) for x in a]
            add('aggregate',fam,f"What was {np.format(p=f'{L[0]}, {L[1]} and {L[2]}')} taken together?",f'select round(sum({col}),2) from {tb} where "{pc}" in ({",".join(repr(x[0]) for x in a)})')
        for _ in range(8):
            a,b=random.sample(big,2)
            if a[1]<b[1]: a,b=b,a
            if a[1]!=b[1]: add('comparison',fam,random.choice([f"How much higher was {np.format(p=nm(a[0]))} than in {nm(b[0])}?",f"What is the difference between {nm(a[0])} and {nm(b[0])} in the {n}?"]),f"select round((select {col} {src}'{esc(a[0])}')-(select {col} {src}'{esc(b[0])}'),2)")
    xs=sorted(x[1] for x in nz)
    for f in () if dirty else (.3,.5,.7,.85):
        t=xs[int(len(xs)*f)]; 
        if 'rate' in col: t=round(t/10)*10
        elif rate: continue
        else:
            m=10**max(0,len(str(int(t)))-1); t=max(1,round(t/m))*m
        k=sum(x[1]>t for x in v)
        if 1<k and all(x[1]!=t for x in v): add('aggregate',fam,f"How many states and union territories had a {n} above {t:,}?",f'select count(*) from {tb} where {col}>{t}')
# changes over years and shares
for p,_ in vals[X,'c_2016_17']:
    r=q(f"select c_2016_17,c_2017_18,c_2018_19,c_2019_20 from {X} where state_ut='{esc(p)}'")[0]
    if min(r)>0:
        Y=['2016-17','2017-18','2018-19','2019-20']; i,j=sorted(random.sample(range(4),2)); co=[f"c_{y.replace('-','_')}" for y in Y]
        add('comparison',X,f"By how much did MGNREGA expenditure on water related works in {nm(p)} change between {Y[i]} and {Y[j]}?",f"select round({co[j]}-{co[i]},2) from {X} where state_ut='{esc(p)}'")
        add('aggregate',X,f"What was the total MGNREGA expenditure on water related works in {nm(p)} over the four years 2016-17 to 2019-20?",f"select round({'+'.join(co)},2) from {X} where state_ut='{esc(p)}'")
for p,v in vals[J,'inmate_population_female']:
    if v>10: add('comparison',J,f"What percentage of prisoners in {nm(p)} at the end of 2017 were women?",f"select round(100.0*inmate_population_female/inmate_population_total,1) from {J} where state_ut='{esc(p)}'")
for p,v in vals[R,'unsurfaced_col_7']:
    if v>50: add('comparison',R,f"What percentage of the total PMGSY road length in {nm(p)} was unsurfaced as on 31 March 2017?",f"select round(100.0*unsurfaced_col_7/surfaced_total_length_col_3_col_6_col_7,1) from {R} where {N}='{esc(p)}'")
for k,v in CR.items():
    for p,_ in vals[C,f'{k}_2014']:
        a,b=q(f"select {k}_2014,{k}_2016 from {C} where state_ut='{esc(p)}'")[0]
        if a and b and a!=b and max(a,b)>40: add('comparison',C,f"By how much did the number of convicts in jail for {v} in {nm(p)} change between 2014 and 2016?",f"select {k}_2016-{k}_2014 from {C} where state_ut='{esc(p)}'")
# districts
dist=collections.Counter(d for d,in q(f'select districtname from {M}'))
rows=[r for r in q(f'select statename,districtname,totalmanufacturingunit,totalserviceunit from {M}') if dist[r[1]]==1 and r[2] and r[3]]
for s,d,a,b in random.sample(rows,120):
    col,w=random.choice([('totalmanufacturingunit','manufacturing'),('totalserviceunit','service')])
    add('lookup',M,f"How many registered MSME {w} units are there in {nm(d)} district of {nm(s)}?",f"select {col} from {M} where districtname='{esc(d)}' and statename='{esc(s)}'")
for s,k in q(f'select statename,count(*) from {M} group by 1 having count(*)>5'):
    add('aggregate',M,f"How many districts of {nm(s)} are listed in the MSME registration data?",f"select count(*) from {M} where statename='{esc(s)}'")
    for col,w in(('totalmanufacturingunit','manufacturing'),('totalserviceunit','service')):
        add('aggregate',M,f"How many MSME {w} units are registered in all districts of {nm(s)} together?",f"select sum({col}) from {M} where statename='{esc(s)}'")
        r=q(f"select districtname,{col} from {M} where statename='{esc(s)}' and {col} is not null order by 2 desc limit 4")
        for o,ww in((0,'most'),(1,'second highest number of'),(2,'third highest number of')):
            if len({x[1] for x in r})==4: add('ranking',M,f"Which district of {nm(s)} has the {ww} registered MSME {w} units?",f"select districtname,{col} from {M} where statename='{esc(s)}' order by 2 desc limit 1 offset {o}")
for _ in range(40):
    a,b=random.sample(rows,2)
    if a[3]!=b[3]:
        if a[3]<b[3]: a,b=b,a
        add('comparison',M,f"How many more registered MSME service units does {nm(a[1])} district of {nm(a[0])} have than {nm(b[1])} district of {nm(b[0])}?",f"select (select totalserviceunit from {M} where districtname='{esc(a[1])}')-(select totalserviceunit from {M} where districtname='{esc(b[1])}')")
# temperature
SE={'annual':'annual mean temperature','jan_feb':'January-February mean temperature','mar_may':'March-May mean temperature','jun_sep':'June-September mean temperature','oct_dec':'October-December mean temperature'}
for col,w in SE.items():
    for y in random.sample(range(1901,2013),12): add('lookup',K,f"What was India's {w} in {y}?",f'select {col} from {K} where year={y}')
    for o,ww in((0,'highest'),(1,'second highest')):
        r=q(f'select {col} from {K} order by 1 desc limit 4')
        if len(set(r))==4: add('ranking',K,f'In which year between 1901 and 2012 was the {ww} {w} recorded in India?',f'select year,{col} from {K} order by 2 desc limit 1 offset {o}')
    r=q(f'select {col} from {K} where {col} is not null order by 1 limit 2')
    if r[0]!=r[1]: add('ranking',K,f'In which year between 1901 and 2012 was the lowest {w} recorded in India?',f'select year,{col} from {K} order by 2 limit 1')
    for y in random.sample(range(1901,2003,10),5): 
        add('aggregate',K,f"What was the average of India's {w} over the years {y} to {y+9}?",f'select round(avg({col}),2) from {K} where year between {y} and {y+9}')
        r=q(f'select year,{col} from {K} where year between {y} and {y+9} order by 2 desc limit 2')
        if r[0][1]!=r[1][1]: add('ranking',K,f"Which year from {y} to {y+9} had the highest {w} in India?",f'select year,{col} from {K} where year between {y} and {y+9} order by 2 desc limit 1')
    for _ in range(6):
        a,b=sorted(random.sample(range(1901,2013),2)); add('comparison',K,f"By how many degrees did India's {w} differ between {a} and {b}?",f'select round(abs((select {col} from {K} where year={a})-(select {col} from {K} where year={b})),2)')
# wage
ys=[r[0] for r in q(f'select financial_year from {W}')]
for i,y in enumerate(ys):
    add('lookup',W,f'What was the average MGNREGA wage per person per day in {y[:5]+y[7:]}?',f"select {WG} from {W} where financial_year='{y}'")
    for z in ys[i+1:]: add('comparison',W,f'By how many rupees did the average daily MGNREGA wage rise between {y[:5]+y[7:]} and {z[:5]+z[7:]}?',f"select round((select {WG} from {W} where financial_year='{z}')-(select {WG} from {W} where financial_year='{y}'),2)")
add('aggregate',W,'What was the mean of the average daily MGNREGA wage over the five years 2014-15 to 2018-19?',f'select round(avg({WG}),2) from {W}')
# PMJDY
PL={'rural':'rural accounts','urban':'urban accounts','no_of_accounts':'accounts','no_of_rupay_debit_card':'RuPay debit cards','no_of_accounts_with_zero_balance':'accounts with zero balance','aadhaar_seeding':'Aadhaar-seeded accounts'}
bt=[r[0] for r in q(f'select bank_type from {P}')]
for col,w in PL.items():
    for b in bt: add('lookup',P,f'How many PMJDY {w} were there in the {b.lower()} category as of 24 February 2016?',f"select {col} from {P} where bank_type='{b}'")
    a,b=random.sample(bt,2); add('comparison',P,f'What is the difference in the number of PMJDY {w} between the {a.lower()} and {b.lower()} categories as of 24 February 2016?',f"select abs((select {col} from {P} where bank_type='{a}')-(select {col} from {P} where bank_type='{b}'))")
# children budget
bd=[r for r in q(f'select scheme,ministry_department,c_2019_2020_actuals,c_2020_2021_budget_estimates,c_2020_2021_revised_estimates,c_2021_2022_budget_estimates from {B}')]
sc=collections.Counter(r[0] for r in bd)
for r in bd:
    if sc[r[0]]>1 or not r[0] or len(r[0])>70 or re.search(r'(?i)total|other',r[0]): continue
    for col,w,v in(('c_2019_2020_actuals','actual spending in 2019-20',r[2]),('c_2021_2022_budget_estimates','budget estimate for 2021-22',r[5])):
        if v: add('lookup',B,f'In the allocations for the welfare of children, what was the {w} for "{r[0].strip()}" under {r[1]}?',f"select {col} from {B} where scheme='{esc(r[0])}'")
    if r[3] and r[4] and r[3]!=r[4]: add('comparison',B,f'In the allocations for the welfare of children, by how much did the 2020-21 revised estimate differ from the 2020-21 budget estimate for "{r[0].strip()}" under {r[1]}?',f"select round(abs(c_2020_2021_revised_estimates-c_2020_2021_budget_estimates),2) from {B} where scheme='{esc(r[0])}'")
# mandi
md=q(f'select commodity,market,modal_price,max_price from {D}'); mc=collections.Counter((r[0],r[1]) for r in md)
for a,b,v,x in md:
    if mc[a,b]==1 and v: add('lookup',D,f'What was the modal price of {a} at {b} in the daily mandi price data?',f"select modal_price from {D} where commodity='{esc(a)}' and market='{esc(b)}'")
# unanswerable
ST=['Bihar','Kerala','Odisha','Gujarat','Punjab','Assam','Tamil Nadu','Rajasthan','West Bengal','Karnataka','Maharashtra','Telangana','Haryana','Jharkhand','Uttar Pradesh','Madhya Pradesh','Chhattisgarh','Goa']
for p in ST:
    y=random.choice([2010,2012,2019,2021,2023]); g=random.choice(['','female ','male '])
    add('unanswerable','year',f'What was the number of {g}prisoners in {p} at the end of {y}?',None)
    add('unanswerable','year',f'What was the number of convicts in jail for {random.choice(list(CR.values()))} in {p} in {random.choice([2010,2012,2018,2020])}?',None)
    add('unanswerable','year',f"What was the MGNREGA expenditure on water related works in {p} in {random.choice(['2012-13','2014-15','2021-22','2022-23'])}?",None)
    add('unanswerable','year',f'What was the total length of PMGSY roads in {p} as on 31 March {random.choice([2010,2013,2020,2023])}?',None)
    add('unanswerable','level',f"What was the average MGNREGA wage per person per day in {p} in {random.choice(['2014-15','2016-17','2018-19'])}?",None)
    add('unanswerable','level',f"What was the annual mean temperature in {p} in {random.choice([1950,1975,1999,2005,2010])}?",None)
    add('unanswerable','level',f"How many PMJDY accounts were opened in {p} as of 24 February 2016?",None)
    t=random.choice(['kidnapping','drug offences','cyber crime','robbery','human trafficking','bribery'])
    add('unanswerable','category',f'What was the number of convicts in jail for {t} in {p} in {random.choice([2014,2015,2016])}?',None)
    t=random.choice(['literacy rate','population','infant mortality rate','unemployment rate','number of government schools','number of hospital beds','per capita income','forest cover','number of registered vehicles','rice production','sex ratio','number of police stations'])
    add('unanswerable','topic',f'What was the {t} of {p} in {random.choice([2011,2015,2017,2019])}?',None)
    t=random.choice(['literacy rate','infant mortality rate','number of post offices','number of public libraries','number of anganwadi centres','electricity consumption','number of railway stations','wheat production','voter turnout'])
    add('unanswerable','topic',f'What was the {t} in {p}?',None)
for y in(2013,2015,2017,2018,2019,2020,2021,2022,2024,1890,1895): add('unanswerable','year',f"What was India's {random.choice(list(SE.values()))} in {y}?",None)
for y in('2010-11','2012-13','2013-14','2019-20','2020-21','2021-22','2022-23','2023-24'): add('unanswerable','year',f'What was the average MGNREGA wage per person per day in {y}?',None)
for d in('Patna','Pune','Jaipur','Lucknow','Nagpur','Gaya','Indore','Cuttack','Mysuru','Kota','Surat','Ranchi'):
    add('unanswerable','level',f'What was the number of household toilets (IHHLs) constructed in {d} district under Swachh Bharat Mission - Gramin?',None)
    add('unanswerable','level',f'What was the number of prisoners in {d} district at the end of 2017?',None)
hs={r[0] for r in q(f'select state_uts from {H}')}
for p in('Bihar','Jharkhand','Haryana','Chhattisgarh','Uttarakhand','Delhi','Jammu and Kashmir','Sikkim','Manipur','Mizoram','Arunachal Pradesh'):
    assert p not in hs,p; add('unanswerable','place',f'What was the number of locations monitored for heavy metals in {p} in 2017?',None)
for p in('Delhi','Chandigarh','Lakshadweep'): 
    assert not q(f"select 1 from {T} where state_ut like '%{p}%'"); add('unanswerable','place',f'What was the number of household toilets (IHHLs) constructed in {p} under Swachh Bharat Mission - Gramin?',None)
for p in('Delhi','Chandigarh'):
    assert not q(f"select 1 from {X} where state_ut like '%{p}%'")
    for y in('2016-17','2018-19'): add('unanswerable','place',f'What was the MGNREGA expenditure on water related works in {p} in {y}?',None)
for n,yy in ((2506,('2010-11','2012-13','2023-24')),(8873,('2010','2018','2021')),(3132,('2010-11','2012-13','2023-24')),(7596,('2012-13','2015-16')),(626,('2010','2015','2018')),(1049,('2010','2014')),(4800,('2010-11','2014-15')),(5937,('2012-13','2015-16')),(9146,('2015-16','2016-17')),(2677,('2010','2012','2014')),(1252,('2011-12','2014-15')),(14349,('2010-11','2012-13'))):
    ph=A[n][0][1]; base=re.sub(r' in (\d{4}(-\d\d)?)$','',ph)
    for y in yy:
        for p in random.sample(ST,3): add('unanswerable','added-year',f"What was the {base.replace('{p}',' in '+p)} in {y}?",None)
QUOTA=dict(lookup=200,ranking=160,aggregate=160,comparison=120,unanswerable=160)
out=[]
for t,n in QUOTA.items():
    F={f:random.sample(v,len(v)) for (a,f),v in pool.items() if a==t}; got=[]
    side=[[f for f in sorted(F) if f not in ADD],[f for f in sorted(F) if f in ADD]]; [random.shuffle(x) for x in side]; k=[0,0]; z=0
    while len(got)<n:
        for w in ((0,) if t=='unanswerable' else (0,1)):
            for _ in side[w]:
                f=side[w][k[w]%len(side[w])]; k[w]+=1
                if F[f] and len(got)<n: got.append((f,*F[f].pop())); break
        z+=1; assert z<5000,t
    for i,(f,ques,s) in enumerate(got,1):
        g=None if s is None else [nm(str(x)) if isinstance(x,str) else x for x in q(s)[0]]
        out.append(dict(id=f'{t[0].upper()}{i:03d}',type=t,family=f,question=ques,sql=s,gold=g))
random.shuffle(out); json.dump(out,open('/home/user/exp/big/questions800.json','w'),indent=0,ensure_ascii=False)
print(len(out)); print('dirty',len(DIRTY),collections.Counter((o['type'],'added' if o['family'] in ADD else 'core') for o in out),'tables used',len({o['family'] for o in out if o['sql']}))
for o in random.sample(out,30): print(o['id'],o['question'],'=>',o['gold'])
