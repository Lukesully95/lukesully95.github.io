import json,csv,re,subprocess,datetime as dt,zoneinfo,sys,os,shutil,statistics
out=sys.argv[1];NY=zoneinfo.ZoneInfo('America/New_York')
g=lambda *a:subprocess.run(['git',*a],check=True,capture_output=True,text=True).stdout
def get(repo,path):
    d='/tmp/src_'+repo.split('/')[0];shutil.rmtree(d,ignore_errors=True)
    g('clone','-q','--shallow-since='+str(dt.date.today()-dt.timedelta(21)),'--filter=blob:none','--no-checkout','https://github.com/'+repo,d);g('-C',d,'checkout','HEAD','--',path)
    t=dt.datetime.fromisoformat(g('-C',d,'log','-1','--format=%cI','--',path).strip()).astimezone(NY).date()
    return list(csv.DictReader(open(f'{d}/{path}'))),t
num=lambda x:float(x or 0)
U,day=get('ravidn1224/finance-universe-data','universe.csv')
R,rday=get('lssee003/relative-strength','output/rs_stocks.csv');rs={r['Ticker']:r for r in R}
gap=statistics.median(abs(num(rs[r['symbol']]['Price'])/num(r['price'])-1) for r in U if r['symbol'] in rs and num(r['price']))
print('MAIN',day,'| BACKUP',rday,'| median price gap %.4f'%gap)
assert gap<.1,'the two sources disagree'
use_rs=(rday-day).days>=2          # main source stalled: take values from the backup
if use_rs:day=rday
bad=re.compile(r'\bwarrants?\b|\brights?\b|preferred|preference|\bnotes?\b|debenture|\bdue 20|\bETFs?\b|\bETNs?\b|depository shares|\bstrats\b|\bcertificates?\b|\bzones\b|collateral trust|mortgage bond|\btr ctf\b|gold trust|silver trust|tennessee valley|\d%|1/\d+(th|st|nd)? (interest|of a share)|(?<!common )(?<!partnership )(?<!partner )\bunits?\b(?! (of|representing) (limited|beneficial))',re.I)
dep=re.compile(r'(?<!american )depositary shares?',re.I)
def nice(n):
    n=re.split(r'\s+(?:-\s+)?(?:Class [A-Z]\b|Common\b|Ordinary\b|American Depos|ADS\b|Series [A-Z]\b|Capital Stock|Sponsored|Depositary|New York Registry|Registered|Subordinate|Shares of|\(each)',n,maxsplit=1,flags=re.I)[0]
    return re.sub(r'\s+',' ',re.sub(r'(?:\s*\((?:The|DE|MD|new)\)|\s+New)\s*$','',n,flags=re.I)).strip(' ,-') or n
cls=set()
EX={'AMEX':'NYSE American','NYSEAMERICAN':'NYSE American'};best={}
def add(s0,n,e,c):
    s=s0.replace('/','-').replace('.','-')
    if not re.fullmatch(r'[A-Z]{1,5}(-[A-Z])?',s) or bad.search(n) or dep.search(n):return
    n2=nice(n);k=re.sub(r'[^a-z0-9]','',n2.lower());c=int(c)
    if re.search(r'\b(class|series) [a-z]\b',n,re.I):cls.add(k)
    if k not in best or c>best[k][3]:best[k]=(s,n2,EX.get(e,e),c)
for r in U:
    if r['type']!='Stock':continue
    c=num(r['market_cap']);b=num(rs.get(r['symbol'],{}).get('MarketCap'))
    add(r['symbol'],r['name'],r['exchange'],b if (use_rs or not c) and b else c)
if not any(r[0]=='ET' for r in best.values()) and 'ET' in rs:add('ET','Energy Transfer LP','NYSE',num(rs['ET']['MarketCap'])) # missing from the main list
rows=sorted(best.values(),key=lambda x:(-x[3],x[1].lower()))
assert len(rows)>4000 and rows[0][3]>1e12,'source looks broken'
with open(os.path.join(out,'companies.csv'),'w',newline='') as f:
    w=csv.writer(f);w.writerow(['symbol','name','exchange','market_cap']);w.writerows(rows)
json.dump({'updated':str(day),'classes':sorted(v[0] for k,v in best.items() if k in cls)},open(os.path.join(out,'meta.json'),'w'))
print('UPDATED',day,'| companies',len(rows),'| with value',sum(r[3]>0 for r in rows),'| top',[r[0] for r in rows[:5]])

# ---- value half of the daily "5 big moves" (owners.py adds the ownership half) ----
D='/tmp/src_ravidn1224';now={r['symbol'].replace('/','-').replace('.','-'):r for r in U if r['type']=='Stock'};prev=None
if not use_rs:
    for h in g('-C',D,'log','--format=%H','--','universe.csv').split()[1:]:
        try:old={r['symbol'].replace('/','-').replace('.','-'):r for r in csv.DictReader(g('-C',D,'show',h+':universe.csv').splitlines())}
        except Exception:break
        both=[s for s in now if s in old and num(now[s]['price']) and num(old[s]['price'])]
        if sum(num(now[s]['price'])!=num(old[s]['price']) for s in both)>.6*len(both):prev=old;break   # the trading day before
m=lambda v:f'${v/1e12:.2f} trillion' if v>=1e12 else f'${v/1e9:.0f} billion' if v>=1e10 else f'${v/1e9:.1f} billion'
short=lambda n:re.sub(r',?\s+(Inc|Incorporated|Corp|Corporation|PBC|Ltd|Limited|plc|LLC|L\.?P|N\.?V|S\.?A|Company|Co|Holdings|Platforms)\.?$','',n,flags=re.I).strip(' ,') or n
val=[]
if prev:
    mv=[]
    for i,(s,n,e,c) in enumerate(rows):
        a,b=now.get(s),prev.get(s)
        if c<1e10 or not a or not b or not num(b['price']) or not num(b['market_cap']):continue
        pc=num(a['price'])/num(b['price'])-1;cc=num(a['market_cap'])/num(b['market_cap'])-1
        if abs(pc-cc)>.03 or abs(pc)>.6:continue                 # splits, new shares or bad data
        mv.append((s,short(n),c,pc,c-c/(1+pc)))
    used=set()
    def put(x,h,sub):
        used.add(x[0]);val.append({'s':x[0],'k':'value','h':h,'t':sub,'n':f"{x[3]*100:+.1f}%"})
    for sign,word in((1,'gained'),(-1,'lost')):
        x=max(mv,key=lambda x:sign*x[4])
        if sign*x[4]>0:put(x,f"{x[1]} {word} {m(abs(x[4]))} in value",f"The biggest {'gain' if sign>0 else 'drop'} of any company. It's now worth {m(x[2])}.")
    for sign,word in((1,'jumped'),(-1,'fell')):
        l=[x for x in mv if x[0] not in used and sign*x[3]>0]
        if l:
            x=max(l,key=lambda x:sign*x[3]);put(x,f"{x[1]} {word} {abs(x[3])*100:.1f}%",f"The biggest percentage {'jump' if sign>0 else 'fall'} among companies worth over $10 billion. It's now worth {m(x[2])}.")
    old=sorted(mv,key=lambda x:-(x[2]-x[4]))[:25];new=sorted(mv,key=lambda x:-x[2])[:25];pos={x[0]:i for i,x in enumerate(old)}
    for i,x in enumerate(new):
        if x[0] in pos and i<pos[x[0]] and x[0] not in used:
            o=next((y for y in new[i+1:] if pos.get(y[0],99)<pos[x[0]]),None)
            if o:put(x,f"{x[1]} passed {o[1]} in value",f"{x[1]} is now worth {m(x[2])}, and {o[1]} is worth {m(o[2])}.");break
# which market close the prices are from
OFF={'2026-12-25','2027-01-01','2027-01-18','2027-02-15','2027-03-26','2027-05-31','2027-06-18','2027-07-05','2027-09-06','2027-11-25','2027-12-24'}
ct=dt.datetime.fromisoformat(g('-C',D,'log','-1','--format=%cI','--','universe.csv').strip()).astimezone(NY);close=ct.date()
if ct.hour<17:close-=dt.timedelta(1)
while close.weekday()>4 or str(close) in OFF:close-=dt.timedelta(1)
json.dump({'updated':str(day),'close':str(close),'items':val},open(os.path.join(out,'news.json'),'w'))
px={s:num(r['price']) for s,r in now.items()}
for s,*_ in rows:                               # companies only the backup source has
    if not px.get(s) and num(rs.get(s,{}).get('Price')):px[s]=num(rs[s]['Price'])
json.dump(px,open('/tmp/prices.json','w'))
print('NEWS',[v['h'] for v in val])
