"""Lists the people (directors, executives, big individual holders) who reported owning each company's stock (SEC Forms 3, 4, 5).
Usage: people.py <site folder>. Skips itself when the newest SEC data set is already loaded."""
import csv,io,json,re,sys,os,zipfile,collections,datetime as dt,urllib.request,urllib.parse,time
site=sys.argv[1];out=f'{site}/people';csv.field_size_limit(10**8)
UA={'User-Agent':'2x AI Ownership Tracker lukechristophersullivan@gmail.com','Accept-Encoding':'identity'}
def get(u):
    for i in range(4):
        try:time.sleep(.2);return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=300).read()
        except Exception as x:
            if i==3:raise
            print('retry',u,x);time.sleep(5*(i+1))
def links(page,pat):
    l=[]
    for x in re.findall(r'href="([^"]+\.zip)"',get(page).decode('utf-8','replace')):
        if re.search(pat,x,re.I) and x not in l:l.append(x)
    return [urllib.parse.urljoin('https://www.sec.gov/',x) for x in l]
sets=sorted(links('https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets','form345'),key=lambda u:re.search(r'(\d{4}q\d)',u)[1],reverse=True)[:6]
print('sets',[u.rsplit('/',1)[-1] for u in sets]);idx=f'{out}/index.json'
if os.path.exists(idx) and json.load(open(idx)).get('src')==sets[0]:print('already loaded');sys.exit()
rows=list(csv.DictReader(open(f'{site}/companies.csv')));cap={r['symbol']:float(r['market_cap'] or 0) for r in rows};price=json.load(open('/tmp/prices.json'))
key=lambda s:re.sub(r'[^A-Z]','',s.upper());bykey={key(s):s for s in cap}
tick={v['ticker']:int(v['cik_str']) for v in json.loads(get('https://www.sec.gov/files/company_tickers.json')).values()}
cik={}
for s in cap:
    c=tick.get(s) or tick.get(s.replace('-',''))
    if c:cik.setdefault(c,s)
# stock splits: share counts filed before one are not comparable, so those filings are left out
px=collections.defaultdict(list)
for u in links('https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data','cnsfails')[:36]:
    z=zipfile.ZipFile(io.BytesIO(get(u)))
    for l in z.read(z.namelist()[0]).decode('latin-1').splitlines()[1:]:
        p=l.split('|');s=bykey.get(key(p[2])) if len(p)>5 else None
        if s:
            try:px[s].append((p[0],float(p[5])))
            except ValueError:pass
split={}
for s,l in px.items():
    l=sorted(set(l))
    for (d0,a),(d1,b) in zip(l,l[1:]):
        if a<=0 or b<=0 or (dt.datetime.strptime(d1,'%Y%m%d')-dt.datetime.strptime(d0,'%Y%m%d')).days>10:continue
        x=max(a/b,b/a)
        if (x>1.8 and abs(x/round(x)-1)<.05) or abs(x/1.5-1)<.02:split[s]=d1
print('possible splits',len(split))
D=lambda s:dt.datetime.strptime(s,'%d-%b-%Y').strftime('%Y%m%d')
best={}
for u in sets:
    z=zipfile.ZipFile(io.BytesIO(get(u)));nm={n.rsplit('/',1)[-1].upper():n for n in z.namelist()}
    tsv=lambda n:csv.DictReader(io.TextIOWrapper(z.open(nm[n]),'utf-8','replace'),delimiter='\t',quoting=csv.QUOTE_NONE)
    sub={}
    for r in tsv('SUBMISSION.TSV'):
        s=cik.get(int(r['ISSUERCIK'] or 0))
        if s:
            d=D(r['FILING_DATE'])
            if d>split.get(s,'0'):sub[r['ACCESSION_NUMBER']]=(s,d)
    who=collections.defaultdict(list)
    for r in tsv('REPORTINGOWNER.TSV'):
        if r['ACCESSION_NUMBER'] in sub:who[r['ACCESSION_NUMBER']].append(r)
    hold=collections.defaultdict(dict)
    for n in('NONDERIV_HOLDING.TSV','NONDERIV_TRANS.TSV'):
        k0='NONDERIV_TRANS_SK' if 'TRANS' in n else 'NONDERIV_HOLDING_SK'
        for r in tsv(n):
            a=r['ACCESSION_NUMBER']
            if a not in sub:continue
            q=r.get('SHRS_OWND_FOLWNG_TRANS') or ''
            if not q or re.search(r'preferred|warrant|note|right',r['SECURITY_TITLE'],re.I):continue
            g=(re.sub(r'[^a-z]','',r['SECURITY_TITLE'].lower()),r['DIRECT_INDIRECT_OWNERSHIP'],re.sub(r'[^a-z0-9]','',(r.get('NATURE_OF_OWNERSHIP') or '').lower()))
            o=((r.get('TRANS_DATE') and D(r['TRANS_DATE'])) or '0',int(r.get(k0) or 0))
            if g not in hold[a] or o>=hold[a][g][0]:hold[a][g]=(o,float(q))
    # founder shares (Class B and the like) sit in the table for convertible securities
    for n in('DERIV_HOLDING.TSV','DERIV_TRANS.TSV'):
        k0='DERIV_TRANS_SK' if 'TRANS' in n else 'DERIV_HOLDING_SK'
        for r in tsv(n):
            a=r['ACCESSION_NUMBER'];tt=r['SECURITY_TITLE']
            if a not in sub or not re.search(r'(class|series) [b-z]\b.*(common|ordinary|share|stock)|^common (stock|shares), (class|series) [b-z]\b',tt,re.I) or re.search(r'option|unit|rsu|right|warrant|preferred|phantom|note|ltip|award',tt,re.I):continue
            q=r.get('SHRS_OWND_FOLWNG_TRANS') or r.get('UNDLYNG_SEC_SHARES') or ''
            if not q:continue
            g=('d'+re.sub(r'[^a-z]','',tt.lower()),r['DIRECT_INDIRECT_OWNERSHIP'],re.sub(r'[^a-z0-9]','',(r.get('NATURE_OF_OWNERSHIP') or '').lower()))
            o=((r.get('TRANS_DATE') and D(r['TRANS_DATE'])) or '0',int(r.get(k0) or 0))
            if g not in hold[a] or o>=hold[a][g][0]:hold[a][g]=(o,float(q))
    for a,l in who.items():
        if a not in hold:continue
        s,d=sub[a];r=l[0];k=(s,r['RPTOWNERCIK'])
        if k not in best or (d,a)>(best[k][0],best[k][1]):best[k]=(d,a,sum(v for _,v in hold[a].values()),r['RPTOWNERNAME'],r.get('RPTOWNER_RELATIONSHIP') or '',r.get('RPTOWNER_TITLE') or '')
CORP=re.compile(r"\b(inc|corp|llc|l\.?l\.?c|lp|l\.p|ltd|limited|group|capital|management|trust|funds?|partners|partnership|advis\w+|co|company|bank|holdings?|plc|invest\w*|associates|foundation|s\.?a|ag|asset|financial|enterprises?|equity|ventures?|n\.?v|gmbh|ab|corporation|international|services|securities|global|master|opportunit\w+|biotech\w*|health\w*|technolog\w+|energy|resources|the|of|and)\b|[&\d/]",re.I)
SUF=re.compile(r'(JR|SR|II|III|IV|MD|PHD)\.?$',re.I)
def nice(s):
    w=[x for x in re.sub(r'[,]',' ',s).split() if x];suf=[x for x in w if SUF.fullmatch(x)];w=[x for x in w if x not in suf]
    pre=2 if len(w)>2 and w[0].lower() in('van','de','von','la','le','di','del','st','el') else 1
    w=w[pre:]+w[:pre];cap1=lambda x:x if not x.isupper() or len(x)<2 else re.sub(r"(^|[-'])([a-z])",lambda m:m[1]+m[2].upper(),x.lower())
    w=[re.sub(r'^Mc([a-z])',lambda m:'Mc'+m[1].upper(),cap1(x)) for x in w]
    w=[x+'.' if len(x)==1 else x for x in w]
    return ' '.join(w+[x if x.upper() in('II','III','IV') else x.capitalize() for x in suf])
def role(rel,t):
    t=re.sub(r'\s+',' ',t).strip();t='' if re.search(r'see remarks|^\W*$',t,re.I) else t
    if t and t.isupper() and len(t)>5:t=t.title()
    t=t[:1].upper()+t[1:];t=re.sub(r'\b(ceo|cfo|coo|cto|evp|svp)\b',lambda m:m[1].upper(),t,flags=re.I)
    return (t or ('Director' if 'Director' in rel else 'Executive' if 'Officer' in rel else 'Large owner'))[:60]
res=collections.defaultdict(list);corp=0
for (s,c),(d,a,q,n,rel,t) in best.items():
    if CORP.search(n) or len(n.split())<2:corp+=1;continue
    if q<=0 or not cap.get(s) or not price.get(s):continue
    total=cap[s]/price[s]
    if q>total*.95:continue
    res[s].append([nice(n),role(rel,t),int(q),round(q/total*100,2),f'{d[:4]}-{d[4:6]}-{d[6:]}',f"{c.lstrip('0')}/{a.replace('-','')}"])
os.makedirs(out,exist_ok=True);shard=collections.defaultdict(dict)
for s,l in res.items():
    l.sort(key=lambda x:-x[2]);shard[(s+'_')[:2]][s]=[len(l),l[:25]]
for k,v in shard.items():json.dump(v,open(f'{out}/{k}.json','w'),separators=(',',':'))
json.dump({'src':sets[0],'companies':len(res)},open(idx,'w'))
print('companies',len(res),'people',sum(map(len,res.values())),'not people',corp)
for s in('AAPL','HUBS','NVDA','TSLA','META','NET','WMT','SBUX','AMZN','GOOGL','COIN','PLTR','SPCX','ABNB','DELL','F','SNAP'):
    v=shard[(s+'_')[:2]].get(s);print(s,v and (v[0],[x[:5] for x in v[1][:4]]))
