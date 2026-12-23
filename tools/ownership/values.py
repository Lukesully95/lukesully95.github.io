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
    if b and c>20*b:c=b                              # bad share count in the main list
    add(r['symbol'],r['name'],r['exchange'],b if (use_rs or not c) and b else c)
if not any(r[0]=='ET' for r in best.values()) and 'ET' in rs:add('ET','Energy Transfer LP','NYSE',num(rs['ET']['MarketCap'])) # missing from the main list
rows=sorted(best.values(),key=lambda x:(-x[3],x[1].lower()))
assert len(rows)>4000 and rows[0][3]>1e12,'source looks broken'
with open(os.path.join(out,'companies.csv'),'w',newline='') as f:
    w=csv.writer(f);w.writerow(['symbol','name','exchange','market_cap']);w.writerows(rows)
json.dump({'updated':str(day),'classes':sorted(v[0] for k,v in best.items() if k in cls)},open(os.path.join(out,'meta.json'),'w'))
print('UPDATED',day,'| companies',len(rows),'| with value',sum(r[3]>0 for r in rows),'| top',[r[0] for r in rows[:5]])

# ---- value half of the daily "5 big moves" (owners.py adds the ownership half, news.py saves each day) ----
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)));import moves
now={moves.key(r['symbol']):r for r in U if r['type']=='Stock'};names={r[0]:(r[1],r[3]) for r in rows}
os.makedirs(os.path.join(out,'news'),exist_ok=True);val=[];close=None
C=moves.closes('/tmp/src_ravidn1224','/tmp/src_lssee003',dt.date.today()-dt.timedelta(19))
for d in sorted(C):                             # also fills in any day an earlier run missed
    v=moves.items(C[d],C[moves.prior(d)],names) if moves.prior(d) in C else []
    if len(v)<4:continue
    val,close=v,d;f=os.path.join(out,'news',f'{d}.json')
    if not os.path.exists(f):json.dump({'close':str(d),'items':v},open(f,'w'))
if close:json.dump({'updated':str(day),'close':str(close),'items':val},open(os.path.join(out,'news.json'),'w'))
px={s:num(r['price']) for s,r in now.items()}
for s,*_ in rows:                               # companies only the backup source has
    if not px.get(s) and num(rs.get(s,{}).get('Price')):px[s]=num(rs[s]['Price'])
json.dump(px,open('/tmp/prices.json','w'))
print('NEWS',close,[v['h'] for v in val])
