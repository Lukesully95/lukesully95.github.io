"""Works out each trading day's biggest moves in company value from two daily price sources.
Prices are matched to the market close they came from; copies saved while the market was open are ignored."""
import csv,re,subprocess,datetime as dt,zoneinfo
NY=zoneinfo.ZoneInfo('America/New_York')
OFF={'2026-09-07','2026-11-26','2026-12-25','2027-01-01','2027-01-18','2027-02-15','2027-03-26','2027-05-31','2027-06-18','2027-07-05','2027-09-06','2027-11-25','2027-12-24'}
ONE=dt.timedelta(1)
num=lambda x:float(x or 0)
key=lambda s:s.replace('/','-').replace('.','-')
trading=lambda d:d.weekday()<5 and str(d) not in OFF
def prior(d):
    d-=ONE
    while not trading(d):d-=ONE
    return d
def following(d):
    d+=ONE
    while not trading(d):d+=ONE
    return d
def at(d,h):return dt.datetime(d.year,d.month,d.day,h,tzinfo=NY)
def log(repo,path):
    o=subprocess.run(['git','-C',repo,'log','--format=%H %cI','--',path],check=True,capture_output=True,text=True).stdout.split('\n')
    return [(l.split()[0],dt.datetime.fromisoformat(l.split()[1]).astimezone(NY)) for l in o if l]
def show(repo,h,path):
    r=subprocess.run(['git','-C',repo,'show',f'{h}:{path}'],capture_output=True,text=True)
    return list(csv.DictReader(r.stdout.splitlines())) if r.returncode==0 else []
def label(t):                                   # the close a copy saved at time t holds, or None if saved mid-session
    d=t.date()
    if trading(d):
        if t.hour>=17:return d
        if (t.hour,t.minute)>=(9,15):return None
    return prior(d)
def differs(a,b):
    k=[s for s in a if s in b and a[s][0] and b[s][0]]
    return len(k)>1000 and sum(a[s][0]!=b[s][0] for s in k)>.6*len(k)
def closes(main,backup,since):
    """{date: {symbol:(price,value)}} for every trading day that can be pinned down"""
    M={}
    for h,t in log(main,'universe.csv'):
        d=label(t)
        if d and d>=since:M.setdefault(d,[]).append(h)
    B=log(backup,'output/rs_stocks.csv');out={};last=None;d=since if trading(since) else following(since)
    end=max(M) if M else since
    while d<=end:
        got=None
        for h in M.get(d,[]):
            r={key(x['symbol']):(num(x['price']),num(x['market_cap'])) for x in show(main,h,'universe.csv') if x['type']=='Stock'}
            if len(r)>4000 and (not last or differs(r,last)):got=r;break
        if not got and last:
            for h,t in reversed(B):
                if not at(d,17)<=t<at(following(d),17):continue
                r={key(x['Ticker']):num(x['Price']) for x in show(backup,h,'output/rs_stocks.csv')}
                r={s:(p,last[s][1]*p/last[s][0]) for s,p in r.items() if p and s in last and last[s][0]}
                if differs(r,last):got=r;break
        if got:out[d]=got;last=got
        d=following(d)
    return out
m=lambda v:f'${v/1e12:.2f} trillion' if v>=1e12 else f'${v/1e9:.0f} billion' if v>=1e10 else f'${v/1e9:.1f} billion'
def short(n):
    if n.startswith('Space Exploration Tech'):return 'SpaceX'
    n=re.split(r',? S\.?A\.? ',n)[0]
    for _ in range(3):n=re.sub(r',?\s+(Inc|Incorporated|Corp|Corporation|PBC|Ltd|Limited|plc|LLC|L\.?P|N\.?V|S\.?A|S\.?p\.?A|SE|A/S|Tbk|Company|Co|Holdings?|Platforms|and|&)\.?$','',n,flags=re.I).strip(' ,') or n
    return n
def items(now,prev,names):
    val=[];mv=[]
    for s,(n,cap) in names.items():
        a,b=now.get(s),prev.get(s)
        if not a or not b or a[1]<1e10 or not a[0] or not b[0] or not b[1]:continue
        if cap and a[1]>10*cap:continue                         # a bad share count in the source that day
        pc=a[0]/b[0]-1;cc=a[1]/b[1]-1;c=a[1]
        if abs(pc-cc)>.03 or abs(pc)>.6:continue                 # splits, new shares or bad data
        mv.append((s,short(n),c,pc,c-c/(1+pc)))
    if len(mv)<300:return []
    used=set()
    def put(x,h,sub):used.add(x[0]);val.append({'s':x[0],'k':'value','h':h,'t':sub,'n':f"{x[3]*100:+.1f}%"})
    for sign,word in((1,'gained'),(-1,'lost')):
        x=max(mv,key=lambda x:sign*x[4])
        if sign*x[4]>0:put(x,f"{x[1]} {word} {m(abs(x[4]))} in value",f"The biggest {'gain' if sign>0 else 'drop'} of any company. It was worth {m(x[2])} at the close.")
    for sign,word in((1,'jumped'),(-1,'fell')):
        l=[x for x in mv if x[0] not in used and sign*x[3]>0]
        if l:
            x=max(l,key=lambda x:sign*x[3]);put(x,f"{x[1]} {word} {abs(x[3])*100:.1f}%",f"The biggest percentage {'jump' if sign>0 else 'fall'} among companies worth over $10 billion. It was worth {m(x[2])} at the close.")
    old=sorted(mv,key=lambda x:-(x[2]-x[4]))[:25];new=sorted(mv,key=lambda x:-x[2])[:25];pos={x[0]:i for i,x in enumerate(old)}
    for i,x in enumerate(new):
        if x[0] in pos and i<pos[x[0]] and x[0] not in used:
            o=next((y for y in new[i+1:] if pos.get(y[0],99)<pos[x[0]]),None)
            if o:put(x,f"{x[1]} passed {o[1]} in value",f"{x[1]} was worth {m(x[2])} at the close, and {o[1]} was worth {m(o[2])}.");break
    return val
