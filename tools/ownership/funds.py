"""Lists the funds that reported holding each company (SEC Form 13F), under 5% included.
Usage: funds.py <site folder>. Skips itself when the newest SEC data set is already loaded."""
import csv,io,json,re,sys,os,zipfile,collections,datetime as dt,urllib.request,urllib.parse,time
site=sys.argv[1];out=f'{site}/funds';csv.field_size_limit(10**8)
UA={'User-Agent':'2x AI Ownership Tracker lukechristophersullivan@gmail.com','Accept-Encoding':'identity'}
def get(u):
    for i in range(4):
        try:time.sleep(.2);return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=300).read()
        except Exception as x:
            if i==3:raise
            print('retry',u,x);time.sleep(5*(i+1))
def links(page,pat):
    h=get(page).decode('utf-8','replace');l=[]
    for x in re.findall(r'href="([^"]+\.zip)"',h):
        if re.search(pat,x,re.I) and x not in l:l.append(x)
    return [urllib.parse.urljoin('https://www.sec.gov/',x) for x in l]
sets=links('https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets','13f')
def end(u):
    m=re.findall(r'(\d{2})([a-z]{3})(\d{4})',u.lower());return dt.datetime.strptime(''.join(m[-1]),'%d%b%Y') if m else dt.datetime(2000,1,1)
src=max(sets,key=end);print('newest 13F set',src,'of',len(sets))
idx=f'{out}/index.json'
if os.path.exists(idx) and json.load(open(idx)).get('src')==src:print('already loaded');sys.exit()
rows=list(csv.DictReader(open(f'{site}/companies.csv')))
import subprocess
price=json.load(open('/tmp/prices.json'));cap={r['symbol']:float(r['market_cap'] or 0) for r in rows}
# CUSIP -> ticker, from the SEC's fails-to-deliver files
cu=collections.defaultdict(collections.Counter)
for u in links('https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data','cnsfails')[:14]:
    z=zipfile.ZipFile(io.BytesIO(get(u)))
    for l in z.read(z.namelist()[0]).decode('latin-1').splitlines()[1:]:
        p=l.split('|')
        if len(p)>3:cu[p[1].upper()][p[2].strip().upper()]+=1
key=lambda s:re.sub(r'[^A-Z]','',s);bykey={key(s):s for s in cap}
sym={}
for c,t in cu.items():
    s=bykey.get(key(t.most_common(1)[0][0]))
    if s:sym[c]=s
print('cusips matched',len(sym),'companies',len(set(sym.values())))
z=zipfile.ZipFile(io.BytesIO(get(src)));nm={n.rsplit('/',1)[-1].upper():n for n in z.namelist()}
def tsv(n):return csv.DictReader(io.TextIOWrapper(z.open(nm[n]),'utf-8','replace'),delimiter='\t',quoting=csv.QUOTE_NONE)
D=lambda s:dt.datetime.strptime(s,'%d-%b-%Y')
sub={r['ACCESSION_NUMBER']:r for r in tsv('SUBMISSION.TSV') if r['SUBMISSIONTYPE'].startswith('13F-HR')}
period=collections.Counter(r['PERIODOFREPORT'] for r in sub.values()).most_common(1)[0][0]
cov={r['ACCESSION_NUMBER']:r for r in tsv('COVERPAGE.TSV')}
bymgr=collections.defaultdict(list)
for a,r in sub.items():
    if r['PERIODOFREPORT']==period and a in cov:bymgr[r['CIK']].append((D(r['FILING_DATE']),a))
use={}
for c,l in bymgr.items():
    l.sort();full=[i for i,(d,a) in enumerate(l) if 'NEW' not in (cov[a].get('AMENDMENTTYPE') or '').upper()]
    for d,a in l[full[-1] if full else 0:]:use[a]=c                # latest full report, plus any later add-ons
print('period',period,'managers',len(bymgr),'reports used',len(use))
own=collections.defaultdict(lambda:collections.defaultdict(int))
for r in tsv('INFOTABLE.TSV'):
    a=r['ACCESSION_NUMBER']
    if a not in use or r['SSHPRNAMTTYPE']!='SH' or (r.get('PUTCALL') or '').strip():continue
    s=sym.get(r['CUSIP'].upper().zfill(9))
    if s:own[s][use[a]]+=int(float(r['SSHPRNAMT'] or 0))
name={use[a]:cov[a]['FILINGMANAGER_NAME'] for a in use};acc={use[a]:a for a in use}
KEEP={'LLC','LP','LLP','FMR','UBS','USA','NA','PLC','AG','SA','II','III','IV','TIAA','BNP','ING','AQR','BNY','DE'}
def tidy(s):
    s=re.sub(r'\s+',' ',s.replace('\\','')).strip(' .,')
    if s.isupper():s=' '.join(w if w.strip('.,') in KEEP else w.lower() if w in('OF','AND','THE') else w.capitalize() for w in s.split())
    return s[:1].upper()+s[1:]
os.makedirs(out,exist_ok=True);shard=collections.defaultdict(dict);n=bad=0
for s,h in own.items():
    if not cap.get(s) or not price.get(s):continue
    total=cap[s]/price[s];l=sorted(((q,c) for c,q in h.items() if q>0 and q<=total*.9),reverse=True)
    if not l:bad+=1;continue
    shard[(s+'_')[:2]][s]=[len(l),[[tidy(name[c]),q,round(q/total*100,2),c.lstrip('0')+'/'+acc[c].replace('-','')] for q,c in l[:40]]];n+=1
for k,v in shard.items():json.dump(v,open(f'{out}/{k}.json','w'),separators=(',',':'))
json.dump({'src':src,'period':D(period).strftime('%Y-%m-%d'),'companies':n},open(idx,'w'))
print('companies with funds',n,'dropped',bad);
for s in('AAPL','HUBS','NVDA','NET','SBUX'):
    v=shard[(s+'_')[:2]].get(s);print(s,v and (v[0],v[1][:6],round(sum(x[2] for x in v[1]),1)))
