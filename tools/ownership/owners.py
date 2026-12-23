"""Reads who owns 5%+ of each listed company from SEC Schedule 13D/13G filings.
Usage: owners.py <site folder> <cache file> [max companies] [max minutes of reading]"""
import csv,json,re,sys,os,time,threading,datetime as dt,html,collections
import urllib.request,urllib.error,xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
site,cachef=sys.argv[1:3];limit=int(sys.argv[3]) if len(sys.argv)>3 else 10**9
mins=float(sys.argv[4]) if len(sys.argv)>4 else 300
UA={'User-Agent':'2x AI Ownership Tracker lukechristophersullivan@gmail.com','Accept-Encoding':'identity'}
lock=threading.Lock();nxt=[0.0]
def get(u,tries=4):
    for i in range(tries):
        with lock:
            w=max(0,nxt[0]-time.time());nxt[0]=max(nxt[0],time.time())+.14   # about 7 a second; the SEC allows 10
        time.sleep(w)
        try:return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code in(403,404):
                if e.code==404 or i==tries-1:raise
            time.sleep(3*(i+1))
        except Exception:
            if i==tries-1:raise
            time.sleep(3*(i+1))
rows=list(csv.DictReader(open(f'{site}/companies.csv')))[:limit]
tick={v['ticker']:int(v['cik_str']) for v in json.loads(get('https://www.sec.gov/files/company_tickers.json')).values()}
cik={}
for r in rows:
    c=tick.get(r['symbol']) or tick.get(r['symbol'].replace('-',''))
    if c:cik.setdefault(c,r['symbol'])
print('companies',len(rows),'matched to SEC',len(cik),flush=True)
today=dt.date.today();y,q=2024,1;acc=collections.defaultdict(lambda:{'c':{},'f':'','d':'','p':''})
while (y,q)<=(today.year,(today.month+2)//3):
    try:t=get(f'https://www.sec.gov/Archives/edgar/full-index/{y}/QTR{q}/master.idx').decode('latin-1')
    except urllib.error.HTTPError as e:print('index',y,q,e.code);t=''
    for l in t.splitlines():
        p=l.split('|')
        if len(p)==5 and re.match(r'(SC|SCHEDULE) 13[DG]',p[2]):
            a=acc[p[4].rsplit('/',1)[-1][:-4]];a['c'][int(p[0])]=p[1];a['f']=p[2];a['d']=p[3];a['p']=p[4]
    q+=1
    if q>4:y,q=y+1,1
# Banks and fund managers file about thousands of other companies. For their own page, only look at other big filers.
seen_in=collections.Counter(c for v in acc.values() for c in v['c'])
big={c for c,n in seen_in.items() if n>150}
rank={c:i for i,c in enumerate(cik)}
# newest filing for each (company, filer) pair
new={}
for a,v in acc.items():
    for s in v['c']:
        if s not in cik:continue
        for f in ([x for x in v['c'] if x!=s] or [s]):
            if s in big and (f not in big or v['p'].split('/')[2]==str(f) and f in cik and seen_in[f]<seen_in[s]):continue
            k=(s,f);o=new.get(k)
            if not o or (v['d'],a)>(acc[o]['d'],o):new[k]=a
need={}
for (s,f),a in new.items():need[a]=min(need.get(a,9e9),rank[s])
cache=json.load(open(cachef)) if os.path.exists(cachef) else {}
cache.pop('_people',None);people=cache.pop('_people2',None)          # people_daily.py keeps its place in the same file
save=lambda c:json.dump({**c,**({'_people2':people} if people else {})},open(cachef,'w'))
todo=sorted((a for a in need if a not in cache or 'err' in cache[a]),key=lambda a:need[a]);print('filings needed',len(need),'to fetch',len(todo),flush=True)
ln=lambda e:e.tag.rsplit('}',1)[-1]
def txt(e,pat):
    for x in e.iter():
        if re.search(pat,ln(x),re.I) and (x.text or '').strip():return x.text.strip()
    return ''
fl=lambda s:float(re.sub(r'[^\d.]','',s) or 0)
def one(a):
    v=acc[a];base=v['p'].rsplit('/',1)[0]+'/'+a.replace('-','')
    try:
        if v['f'].startswith('SCHEDULE'):
            r=ET.fromstring(get(f'https://www.sec.gov/Archives/{base}/primary_doc.xml'))
            out=[]
            for e in r.iter():
                kids={ln(c).lower() for c in e}
                if any(re.search('classpercent|percentofclass',k) for k in kids) and any('reportingpersonname' in k for k in kids):
                    out.append([txt(e,'^reportingPersonName'),fl(txt(e,'aggregate')),fl(txt(e,'classPercent|percentOfClass')),txt(e,'^typeOfReportingPerson')])
            return a,{'i':int(txt(r,'^issuerCik$') or 0),'e':txt(r,'eventDate|dateOfEvent'),'t':txt(r,'securitiesClassTitle|classTitle'),'o':out,'x':1}
        t=get(f'https://www.sec.gov/Archives/{v["p"]}').decode('latin-1')
        m=re.search(r'SUBJECT COMPANY:.*?CENTRAL INDEX KEY:\s*(\d+)',t,re.S);nm=re.search(r'FILED BY:.*?COMPANY CONFORMED NAME:\s*(.+)',t,re.S)
        b=re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',t[t.find('<TEXT>'):][:400000])))
        pc=[float(x) for x in re.findall(r'percent of class[^%]{0,120}?(\d{1,2}\.\d+|\d{1,3}) ?%',b,re.I)]
        sh=[fl(x) for x in re.findall(r'(?:aggregate amount beneficially owned|amount beneficially owned)[^0-9]{0,90}(\d[\d,]{4,})',b,re.I)]
        ev=re.search(r'((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, ?\d{4}|\d{1,2}/\d{1,2}/\d{4})\s*\(?\s*\(?date of event',b,re.I)
        return a,{'i':int(m[1]) if m else 0,'e':ev[1] if ev else '','t':'','o':[[nm[1].split('\n')[0].strip() if nm else '',max(sh),max(pc),'']] if pc and sh else [],'x':0}
    except Exception as x:
        return a,{'err':str(x)[:80]}
t0=time.time();n=0
with ThreadPoolExecutor(10) as ex:
    for i in range(0,len(todo),200):
        if time.time()-t0>mins*60:print('time is up, the rest waits for the next run');break
        for a,d in ex.map(one,todo[i:i+200]):cache[a]=d;n+=1
        if n%2000==0:save(cache)
        print(n,round(time.time()-t0),'s',flush=True)
errs=collections.Counter(d['err'][:40] for d in cache.values() if 'err' in d);print('errors',errs.most_common(5))
pend=collections.Counter(s for (s,f),a in new.items() if a not in cache)
save({a:d for a,d in cache.items() if a in need and 'err' not in d})
def day(s):
    for f in('%m/%d/%Y','%Y-%m-%d','%B %d, %Y','%B %d,%Y'):
        try:return dt.datetime.strptime(s,f).date().isoformat()
        except ValueError:pass
    return ''
SMALL={'Llc':'LLC','Lp':'LP','L.p.':'L.P.','Plc':'PLC','Ii':'II','Iii':'III','Iv':'IV','Fmr':'FMR','Ubs':'UBS','Usa':'USA','Na':'NA','Ag':'AG','Sa':'SA','Us':'US','Jpmorgan':'JPMorgan','Blackrock':'BlackRock','And':'and','Of':'of','The':'the'}
CORP=re.compile(r"\b(inc|corp|llc|l\.?l\.?c|lp|l\.p|ltd|limited|group|capital|management|trust|funds?|partners|partnership|advis\w+|co|company|bank|holdings?|plc|invest\w*|associates|foundation|s\.?a|ag|asset|financial|enterprises?|equity|ventures?|family|estate|n\.?v|gmbh|ab|asa|se|corporation|international|services|securities|global|systems?|government|ministry|republic|authority|office|the|of|and)\b|[&\d/]",re.I)
def tidy(s,flip=False):
    s=re.sub(r'\s*/[A-Z]{2,3}/?\s*$','',s)
    if flip and not CORP.search(s) and 2<=len(s.split())<=4:          # SEC writes people as Last First
        w=s.split();suf=[x for x in w if re.fullmatch(r'(JR|SR|II|III|IV)\.?',x,re.I)];w=[x for x in w if x not in suf];s=' '.join(w[1:]+w[:1]+suf)
    s=re.sub(r'\s+',' ',s).strip(' .,')
    if s.isupper():s=' '.join(SMALL.get(w.capitalize(),w.capitalize()) for w in s.split());s=s[:1].upper()+s[1:]
    return s
classes=set(json.load(open(f'{site}/meta.json')).get('classes',[]));res=collections.defaultdict(list);HAND={'TSLA','NVDA','AAPL','AMZN','MSFT','WMT','HUBS','ANT'};hand=collections.defaultdict(list)
stat=collections.Counter()
for (s,f),a in new.items():
    d=cache.get(a) or {}
    if 'err' in d or not d:stat['unread']+=1;continue
    if d['i']!=s:stat['other issuer']+=1;continue
    if cik[s] in HAND and d['x'] and d['o']:                       # the page merges these into its hand-checked rows, exits included
        z=max(d['o'],key=lambda x:(x[2],x[1]));hand[cik[s]].append([tidy(z[0] or acc[a]['c'].get(f,'')),int(z[1]),round(z[2],2),day(d['e']) or acc[a]['d'],f"{s}/{a.replace('-','')}/{a}-index.htm"])
    o=[x for x in d['o'] if 0<x[2]<=100]
    if not o:stat['no numbers' if not d['o'] else 'zero']+=1;continue
    top=max(o,key=lambda x:(x[2],x[1]))
    if top[2]<5:stat['under 5']+=1;continue
    if not d['x'] and not top[1]:stat['old no shares']+=1;continue
    v=acc[a];who=top[0] or v['c'].get(f,'')
    res[s].append({'n':tidy(who,not d['x']),'s':int(top[1]),'p':round(top[2],2),'d':day(d['e']) or v['d'],'h':int(bool(day(d['e']))),'c':d['t'][:60],'g':len({x[0] for x in d['o']}),'x':d['x'],'u':f"{s}/{a.replace('-','')}/{a}-index.htm"})
    stat['kept structured' if d['x'] else 'kept older']+=1
out={}
for s,l in res.items():
    ref=sorted(x['s']/x['p'] for x in l if x['x'] and x['s'])          # shares per 1%, from the exact filings
    if ref:
        r=ref[len(ref)//2];l=[x for x in l if x['x'] or .6<x['s']/x['p']/r<1.7]
    seen={};
    for x in sorted(l,key=lambda x:x['d'],reverse=True):
        k=re.sub(r'[^a-z0-9]','',x['n'].lower());dup=any(x['s'] and x['s']==z['s'] for z in seen.values())
        if k not in seen and not dup:seen[k]=x
    l=sorted(seen.values(),key=lambda x:-x['p'])[:12]
    multi=int(cik[s] in classes or any(re.search(r'class\s+[a-z]\b|series\s+[a-z]\b',x['c'],re.I) for x in l) or sum(x['p'] for x in l)>100)
    if l:out[cik[s]]=[multi,[[x['n'],x['s'],x['p'],x['d'],x['u'],x['g'],x['c'] if multi else '',x['h']] for x in l]]
ck={v:k for k,v in cik.items()}
json.dump({'updated':str(today),'none':sorted(s for s in ck if s not in out and not pend[ck[s]]),'nocik':[r['symbol'] for r in rows if r['symbol'] not in ck],'hand':hand,'o':out},open(f'{site}/owners.json','w'),separators=(',',':'))
sh=collections.defaultdict(lambda:{'o':{},'hand':{}})                  # small files, so the page only loads the one it needs
for r in rows:sh[(r['symbol']+'_')[:2]]
for k,v in out.items():sh[(k+'_')[:2]]['o'][k]=v
for k,v in hand.items():sh[(k+'_')[:2]]['hand'][k]=v
os.makedirs(f'{site}/owners',exist_ok=True)
for f in os.listdir(f'{site}/owners'):
    if f[:-5] not in sh:os.remove(f'{site}/owners/{f}')
for k,v in sh.items():json.dump(v,open(f'{site}/owners/{k}.json','w'),separators=(',',':'))
print(dict(stat),'| companies with owners',len(out),'| none reported',len(ck)-len(out),'| top 60 covered',sum(r['symbol'] in out for r in rows[:60]))

# ---- ownership half of the daily "5 big moves" ----
try:
    news=json.load(open(f'{site}/news.json'));price=json.load(open('/tmp/prices.json')) if os.path.exists('/tmp/prices.json') else {}
    short=lambda n:re.sub(r',?\s+(Inc|Incorporated|Corp|Corporation|PBC|Ltd|Limited|plc|LLC|L\.?P|N\.?V|S\.?A|Company|Co|Holdings|Platforms)\.?$','',n,flags=re.I).strip(' ,') or n
    name={r['symbol']:short(r['name']) for r in rows};cap={r['symbol']:float(r['market_cap'] or 0) for r in rows}
    days=sorted({acc[a]['d'] for a in new.values()})[-2:]          # the two newest filing days
    hist=collections.defaultdict(list)
    for a,v in acc.items():
        for s in v['c']:
            for f in v['c']:
                if s!=f and (s,f) in new:hist[(s,f)].append((v['d'],a))
    cand=[]
    for (s,f),a in new.items():
        d=cache.get(a) or {}
        if acc[a]['d'] not in days or d.get('i')!=s or not d.get('x') or not d.get('o') or not price.get(cik[s]):continue
        z=max(d['o'],key=lambda x:(x[2],x[1]));cand.append((z[1]*price[cik[s]],s,f,a,z))
    moves=[]
    for v,s,f,a,z in sorted(cand,reverse=True)[:60]:
        before=[x for x in sorted(hist[(s,f)]) if x[1]!=a and x<(acc[a]['d'],a)]
        q=None
        if before:
            b=before[-1][1];bd=cache.get(b) or one(b)[1]
            if 'err' in bd or not bd.get('o') or bd.get('i')!=s:continue
            q=max(bd['o'],key=lambda x:(x[2],x[1]))
        elif z[2]<5:continue
        p=price[cik[s]];chg=(z[1]-(q[1] if q else 0))*p
        if q and (abs(z[2]-q[2])<.3 or not q[1] or not .1<(z[1]/z[2] if z[2] else 1)/(q[1]/q[2] if q[2] else 1)*1<10):continue
        if (z[2]-(q[2] if q else 0))*chg<=0 or abs(chg)>cap[cik[s]]:continue
        moves.append((abs(chg),s,f,a,z,q))
    big=lambda v:f'${v/1e9:.1f} billion' if v>=1e9 else f'${v/1e6:.0f} million'
    own=[];seen=set()
    for chg,s,f,a,z,q in sorted(moves,key=lambda x:-x[0]):
        y=cik[s];w=tidy(z[0] or acc[a]['c'].get(f,''))
        if y in seen or w in seen or chg<2e7:continue
        seen|={y,w};up=not q or z[2]>q[2];gone=z[2]<5
        h=(f"{w} reported a new {z[2]:g}% stake in {name[y]}" if not q or q[2]==0 else f"{w} raised its {name[y]} stake to {z[2]:g}%" if up else f"{w} cut its {name[y]} stake to {z[2]:g}%")
        own.append({'s':y,'k':'owner','h':h,'t':(f"It was {q[2]:g}% in its last filing. " if q and q[2] else '')+f"The {'new stake' if not q or q[2]==0 else 'change'} is worth about {big(chg)}. Filed {dt.date.fromisoformat(acc[a]['d']).strftime('%B %-d')}.",'n':f"{z[2]-(q[2] if q else 0):+.1f} pts",'u':f"{s}/{a.replace('-','')}/{a}-index.htm"})
        if len(own)==3:break
    v=news['items'];k=min(len(own),max(2,5-len(v)));news['items']=v[:5-k]+own[:k]
    json.dump(news,open(f'{site}/news.json','w'));print('NEWS',[x['h'] for x in news['items']])
except Exception as x:print('news ownership part skipped:',repr(x))
