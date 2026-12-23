"""Keeps the people lists current: reads new SEC Forms 3, 4 and 5 filed since the last quarterly data set.
Usage: people_daily.py <site folder> <cache file> <max minutes>"""
import csv,json,re,sys,os,time,threading,collections,datetime as dt,urllib.request,urllib.error,xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
site,cachef,mins=sys.argv[1],sys.argv[2],float(sys.argv[3]);P=f'{site}/people'
UA={'User-Agent':'2x AI Ownership Tracker lukechristophersullivan@gmail.com','Accept-Encoding':'identity'};lock=threading.Lock();nxt=[0.0]
def get(u):
    for i in range(4):
        with lock:w=max(0,nxt[0]-time.time());nxt[0]=max(nxt[0],time.time())+.14
        time.sleep(w)
        try:return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=60).read()
        except Exception as e:
            if i==3 or getattr(e,'code',0)==404:raise
            time.sleep(3*(i+1))
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'people.py')).read()
exec(src[src.index('CORP=re.compile'):src.index('res=collections')])       # same name and title clean-up as the quarterly list
ix=json.load(open(P+'/index.json'));yq=re.search(r'(\d{4})q(\d)',ix['src']);y,q=int(yq[1]),int(yq[2])
rows=list(csv.DictReader(open(f'{site}/companies.csv')));cap={r['symbol']:float(r['market_cap'] or 0) for r in rows};price=json.load(open('/tmp/prices.json'))
classes=set(json.load(open(f'{site}/meta.json')).get('classes',[]))
tick={v['ticker']:int(v['cik_str']) for v in json.loads(get('https://www.sec.gov/files/company_tickers.json')).values()}
cik={}
for s in cap:
    c=tick.get(s) or tick.get(s.replace('-',''))
    if c:cik.setdefault(c,s)
rank={c:i for i,c in enumerate(cik)}
box=json.load(open(cachef)) if os.path.exists(cachef) else {};st=box.get('_people2') or {}
if st.get('src')!=ix['src']:st={'src':ix['src'],'done':{}}
done=st['done'];today=dt.date.today();acc={}
q+=1
if q>4:y,q=y+1,1
while (y,q)<=(today.year,(today.month+2)//3):
    try:t=get(f'https://www.sec.gov/Archives/edgar/full-index/{y}/QTR{q}/master.idx').decode('latin-1')
    except urllib.error.HTTPError:t=''
    for l in t.splitlines():
        p=l.split('|')
        if len(p)==5 and p[2] in('3','4','5','3/A','4/A','5/A'):
            a=acc.setdefault(p[4].rsplit('/',1)[-1][:-4],[set(),p[3],p[4]]);a[0].add(int(p[0]))
    q+=1
    if q>4:y,q=y+1,1
new={}
for a,(c,d,p) in acc.items():
    for s in c:
        if s in cik:
            for o in c-{s}:
                k=f'{s}-{o}'
                if k not in new or (d,a)>new[k][:2]:new[k]=(d,a,p,s)
todo={}
for k,(d,a,p,s) in new.items():
    if done.get(k)!=a:todo.setdefault(a,[rank[s],d,p,[]])[3].append(k)
todo=sorted(((v[0],a,v[1],v[2],v[3]) for a,v in todo.items()));print('people and companies since the data set',len(new),'filings to read',len(todo),flush=True)
def val(e,path):
    x=e.find(path);return (x.text or '').strip() if x is not None else ''
def one(j):
    _,a,d,p,ks=j
    try:
        t=get('https://www.sec.gov/Archives/'+p).decode('utf-8','replace');m=re.search(r'<ownershipDocument>.*?</ownershipDocument>',t,re.S)
        r=ET.fromstring(m[0]);h={}
        for tag,dv in(('nonDerivativeHolding',0),('nonDerivativeTransaction',0),('derivativeHolding',1),('derivativeTransaction',1)):
            for e in r.iter(tag):
                tt=val(e,'securityTitle/value');q=val(e,'postTransactionAmounts/sharesOwnedFollowingTransaction/value')
                if dv:
                    if not re.search(r'(class|series) [b-z]\b.*(common|ordinary|share|stock)|^common (stock|shares), (class|series) [b-z]\b',tt,re.I) or re.search(r'option|unit|rsu|right|warrant|preferred|phantom|note|ltip|award',tt,re.I):continue
                    q=q or val(e,'underlyingSecurity/underlyingSecurityShares/value')
                elif re.search(r'preferred|warrant|note|right',tt,re.I):continue
                if q:h[(dv,re.sub(r'[^a-z]','',tt.lower()),val(e,'ownershipNature/directOrIndirectOwnership/value'),re.sub(r'[^a-z0-9]','',val(e,'ownershipNature/natureOfOwnership/value').lower()))]=(tag,float(q.replace(',','')))
        o=r.find('reportingOwner');rel=o.find('reportingOwnerRelationship');g=lambda n:val(rel,n) in('1','true') if rel is not None else False
        return j,{'i':int(val(r,'issuer/issuerCik') or 0),'c':val(o,'reportingOwnerId/rptOwnerCik').lstrip('0'),'n':val(o,'reportingOwnerId/rptOwnerName'),'r':('Director ' if g('isDirector') else '')+('Officer' if g('isOfficer') else ''),'t':val(rel,'officerTitle') if rel is not None else '','q':sum(v for _,v in h.values()),'h':len(h),'b':any(k[0] for k in h)}
    except Exception as x:return j,{'err':str(x)[:60]}
shards={}
def shard(s):
    k=(s+'_')[:2]
    if k not in shards:
        f=f'{P}/{k}.json';shards[k]=json.load(open(f)) if os.path.exists(f) else {}
    return shards[k]
t0=time.time();stat=collections.Counter();show=[]
with ThreadPoolExecutor(10) as ex:
    for i in range(0,len(todo),200):
        if time.time()-t0>mins*60:print('time is up, the rest waits for the next run');break
        for (_,a,d,p,ks),v in ex.map(one,todo[i:i+200]):
            if 'err' in v:stat['error']+=1;show.append(v['err']) if len(show)<3 else 0;continue
            for k in ks:done[k]=a
            s=cik.get(v['i'])
            if not s or not v['h'] or not cap.get(s) or not price.get(s):stat['nothing to use']+=1;continue
            if CORP.search(v['n']) or len(v['n'].split())<2:stat['not a person']+=1;continue
            sh=shard(s);e=sh.get(s) or [0,[]];l=e[1];old=next((x for x in l if x[5].split('/')[0]==v['c']),None);total=cap[s]/price[s];n=v['q']
            if old and old[4]>d:stat['already newer']+=1;continue
            if n>total*.95:stat['too big']+=1;continue
            if old and s in classes and not v['b'] and n<old[2]*.6:stat['kept, one class only']+=1;continue
            if old:l.remove(old)
            if n>0:l.append([nice(v['n']),role(v['r'],v['t']),int(n),round(n/total*100,2),d,f"{v['c']}/{a.replace('-','')}"])
            e[0]=max(len(l),e[0]+(n>0)-(old is not None));l.sort(key=lambda x:-x[2]);e[1]=l[:25];sh[s]=e;stat['updated' if old else 'added']+=1
for k,v in shards.items():json.dump(v,open(f'{P}/{k}.json','w'),separators=(',',':'))
ix['updated']=str(today);json.dump(ix,open(P+'/index.json','w'));box.pop('_people',None);box['_people2']=st;json.dump(box,open(cachef,'w'))
print(dict(stat),show,round(time.time()-t0),'s')
for s in('AAPL','NVDA','META','AMZN','SPCX','ANT','MSFT'):
    v=shard(s).get(s);print(s,v and (v[0],[x[:5] for x in v[1][:4]]))
