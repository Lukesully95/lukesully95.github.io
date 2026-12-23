"""What each company does and its website, for company-ownership-share/about/.
Descriptions: the opening of the company's Wikipedia page (CC BY-SA, linked), or a plain line from its industry and home town.
Websites and industries: FinanceDatabase (MIT). Redone weekly. Usage: about.py <site folder>"""
import csv,json,os,re,sys,time,glob,shutil,subprocess,collections,datetime as dt,urllib.request,urllib.parse
site=sys.argv[1];OUT=f'{site}/about';os.makedirs(OUT,exist_ok=True);csv.field_size_limit(10**8)
rows=list(csv.DictReader(open(f'{site}/companies.csv')));today=dt.date.today()
try:ix=json.load(open(OUT+'/index.json'))
except Exception:ix={}
if ix.get('v')==1 and (today-dt.date.fromisoformat(ix['updated'])).days<7 and '--force' not in sys.argv:print('about: still fresh');sys.exit()
d='/tmp/findb';shutil.rmtree(d,ignore_errors=True)
subprocess.run(['git','clone','-q','--depth','1','--filter=blob:none','--no-checkout','https://github.com/JerBouma/FinanceDatabase',d],check=True)
subprocess.run(['git','-C',d,'checkout','-q','HEAD','--']+[f'database/equities/{x}.csv' for x in('NMS','NYQ','NGM','NCM','ASE','PNK')],check=True)
F={}
for x in('NMS','NYQ','NGM','NCM','ASE','PNK'):
    for r in csv.DictReader(open(f'{d}/database/equities/{x}.csv')):F.setdefault(r['symbol'].replace('.','-'),r)
STOP={'the','inc','corp','corporation','company','co','ltd','limited','plc','group','holdings','holding','incorporated','class','sa','nv','ag','lp','llc','and','of','international','common','stock','new','de','trust','se','ab','as','spa','pbc','com'}
tok=lambda s:[w for w in re.sub(r'[^a-z0-9 ]',' ',re.sub(r"['’.]",'',s.lower())).split() if w not in STOP]
def same(a,b):
    a,b=tok(a),tok(b)
    if not a or not b:return False
    return a[0]==b[0] or ''.join(a)==''.join(b) or ''.join(a).startswith(''.join(b)) or ''.join(b).startswith(''.join(a)) or len(set(a)&set(b))>=2
host=lambda u:re.sub(r'^www\d?\.','',urllib.parse.urlparse(u if '//' in u else 'http://'+u).netloc.lower()).split(':')[0]
base=lambda u:'.'.join(host(u).split('.')[-3 if re.search(r'\.(co|com|net|org)\.[a-z]{2}$',host(u)) else -2:]) if u else ''
UA={'User-Agent':'2x AI company site (https://2xai-studio.netlify.app; lukechristophersullivan@gmail.com)','Accept':'application/json'}
def api(u,q,post=False):
    b=urllib.parse.urlencode(q)
    for i in range(6):
        try:
            r=urllib.request.Request(u if post else u+'?'+b,data=b.encode() if post else None,headers=UA)
            return json.loads(urllib.request.urlopen(r,timeout=120).read())
        except Exception as e:
            if i==5:raise
            time.sleep(float(getattr(e,'headers',None) and e.headers.get('Retry-After') or 5*(i+1)))
WP='https://en.wikipedia.org/w/api.php';WD='https://www.wikidata.org/w/api.php'
name={r['symbol']:r['name'] for r in rows};web={};info={}
for s,n in name.items():
    f=F.get(s)
    if f and same(n,f['name']):
        info[s]=f
        if f['website'].startswith('http'):web[s]=f['website'].strip()
print('companies',len(name),'in database',len(info),'websites',len(web))
page={}                                          # symbol -> Wikipedia title
# 1. Wikidata: who trades under which ticker in New York
Q='''SELECT ?t ?ex ?end ?title ?site WHERE { VALUES ?ex { wd:Q13677 wd:Q82059 wd:Q846626 } ?c p:P414 ?st . ?st ps:P414 ?ex ; pq:P249 ?t . OPTIONAL { ?st pq:P582 ?end } OPTIONAL { ?c wdt:P856 ?site }
 ?a schema:about ?c ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?title . }'''
cand=collections.defaultdict(list)
try:
    for b in api('https://query.wikidata.org/sparql',{'query':Q,'format':'json'})['results']['bindings']:
        g=lambda k:b.get(k,{}).get('value','')
        cand[g('t').upper().replace('.','-').split(':')[-1].strip()].append((g('title'),g('site'),bool(g('end'))))
except Exception as e:print('wikidata skipped',repr(e)[:120])
for s,n in name.items():
    for t,u,end in sorted(cand.get(s,[]),key=lambda x:x[2]):
        if same(n,re.sub(r'\s*\(.*\)$','',t)) or (u and s in web and base(u)==base(web[s])):page[s]=t;web.setdefault(s,u) if u else 0;break
print('matched by ticker',len(page))
# 2. The rest: a page with the company's own name, accepted only if its website or ticker agrees
clean=lambda n:re.sub(r',?\s+(Inc|Incorporated|Corp|Corporation|PBC|Ltd|Limited|plc|LLC|L\.?P|N\.?V|S\.?A|Company|Co)\.?$','',n,flags=re.I).strip(' ,')
left=[s for s in name if s not in page];ask=collections.defaultdict(list)
for s in left:
    for v in {clean(name[s]),name[s].rstrip('.'),clean(clean(name[s]))+' (company)'}:ask[v[:1].upper()+v[1:]].append(s)
names=list(ask);item={}
for i in range(0,len(names),50):
    r=api(WP,{'action':'query','titles':'|'.join(names[i:i+50]),'redirects':1,'prop':'pageprops','ppprop':'wikibase_item|disambiguation','format':'json','formatversion':2,'maxlag':5})['query']
    to={x['from']:x['to'] for x in r.get('normalized',[])+r.get('redirects',[])}
    P={p['title']:p.get('pageprops',{}) for p in r.get('pages',[]) if not p.get('missing')}
    for n in names[i:i+50]:
        t=n
        for _ in range(3):t=to.get(t,t)
        if t in P and 'wikibase_item' in P[t] and 'disambiguation' not in P[t]:
            for s in ask[n]:item.setdefault(P[t]['wikibase_item'],[]).append((s,t))
    time.sleep(.2)
ids=list(item)
for i in range(0,len(ids),50):
    r=api(WD,{'action':'wbgetentities','ids':'|'.join(ids[i:i+50]),'props':'claims','format':'json','maxlag':5})
    for q,e in r.get('entities',{}).items():
        c=e.get('claims',{});val=lambda p:[x['mainsnak']['datavalue']['value'] for x in c.get(p,[]) if x['mainsnak'].get('datavalue')]
        T={v['datavalue']['value'].upper() for x in c.get('P414',[]) for v in x.get('qualifiers',{}).get('P249',[]) if v.get('datavalue')};W={base(u) for u in val('P856')}
        for s,t in item[q]:
            if s not in page and (s in T or (s in web and base(web[s]) in W)):page[s]=t
    time.sleep(.2)
print('matched in all',len(page))
# 3. Openings
AB=re.compile(r"(?:\b(?:Inc|Corp|Co|Ltd|Cos|Bros|St|Mr|Dr|U\.S|U\.K|No|vs|Jr|Sr|N\.V|S\.A|p\.l\.c|L\.P|S\.p\.A|A\.G|D\.C|e\.g|i\.e|est|[A-Z])\.)$")
def short(x):
    x=re.sub(r'\s+',' ',x);k=0
    while k<6:                                    # drop pronunciations, tickers and other names in brackets
        y=re.sub(r'\s*\([^()]*\)','',x,count=0);k+=1
        if y==x:break
        x=y
    x=re.sub(r'\s+([,.;])',r'\1',x).replace(' ,',',').strip();S=[];cur=''
    for w in x.split(' '):
        cur+=(' ' if cur else '')+w
        if re.search(r'[.!?]["”]?$',w) and not AB.search(w):S.append(cur);cur=''
    if not S:return ''
    out=S[0]
    for z in S[1:3]:
        if len(out)+len(z)>330:break
        out+=' '+z
    return out if 40<=len(out)<=600 else ''
T=sorted(set(page.values()));text={}
for i in range(0,len(T),20):
    q={'action':'query','titles':'|'.join(T[i:i+20]),'redirects':1,'prop':'extracts','exintro':1,'explaintext':1,'exlimit':20,'format':'json','formatversion':2,'maxlag':5}
    r=api(WP,q)['query'];to={x['from']:x['to'] for x in r.get('normalized',[])+r.get('redirects',[])}
    P={p['title']:p.get('extract','') for p in r.get('pages',[])}
    for t in T[i:i+20]:
        z=t
        for _ in range(3):z=to.get(z,z)
        text[t]=short(P.get(z,''))
    time.sleep(.2)
OLD=re.compile(r'\b(was|were) (a|an|the)\b.{0,80}\b(company|corporation|bank|manufacturer|firm|retailer|business)\b|may refer to|is a (surname|given name|city|town|genus)',re.I)
DO={'Biotechnology':'a biotech company that develops new medicines','Pharmaceuticals':'a drug company that makes and sells medicines','Software':'a software company','Banks':'a bank','Oil, Gas & Fuels':'an oil and gas company','Mining & Metals':'a mining and metals company','Medical Devices & Supplies':'a company that makes medical devices and supplies','Hospitality & Leisure':'a hospitality company, in areas like restaurants, hotels or travel','Insurance':'an insurance company','Machinery':'a company that makes industrial machinery','Semiconductors & Chip Equipment':'a chip company','Electronic Components & Instruments':'a company that makes electronic parts and instruments','Professional Services':'a company that provides services to other businesses','Specialty Retail':'a retail chain','Aerospace & Defense':'an aerospace and defense company','Chemicals':'a chemicals company','Health Care Providers':'a health care provider','Electrical Equipment':'a company that makes electrical equipment','Food Products':'a food company','Consumer Lending':'a consumer lending company','Oilfield Services & Equipment':'a company that provides equipment and services to oil and gas producers','IT Services':'an IT services company','Commercial Services':'a company that provides services to other businesses','Media':'a media company','Fixed & Integrated Telecom':'a phone and internet company','Construction & Engineering':'a construction and engineering company','Networking & Communications Equipment':'a company that makes networking and communications equipment','Real Estate Development & Services':'a real estate company','Payments & Specialty Finance':'a payments and finance company','Electric Utilities':'an electric utility','Consumer Services':'a consumer services company','Shipping':'a shipping company','Internet Media & Services':'an internet company','Apparel & Luxury Goods':'a clothing and accessories company','Household Durables':'a company that makes or builds things for the home','Automobiles':'a vehicle maker','General & Online Retail':'a retailer','Auto Parts':'a company that makes auto parts','Computers & Hardware':'a computer hardware company','Entertainment':'an entertainment company','Building Products':'a company that makes building products','Health Care Technology':'a health care technology company','Beverages':'a drinks company','Mortgage REITs':'a company that invests in real estate loans','Grocery & Drug Retail':'a grocery or drugstore company','Rail & Road Transport':'a trucking or rail company','Industrial Distribution & Rental':'a company that sells or rents out industrial equipment and supplies','Diversified REITs':'a company that owns and rents out real estate','Retail REITs':'a company that owns and rents out shopping centers and stores','Freight & Logistics':'a freight and logistics company','Household Products':'a company that makes household products','Life Science Tools':'a company that makes tools for scientific research','Specialty REITs':'a company that owns and rents out specialty real estate','Leisure Products':'a company that makes toys, sports or outdoor products','Airlines':'an airline company','Personal Care':'a personal care and beauty company','Packaging':'a packaging company','Residential REITs':'a company that owns and rents out homes and apartments','Building Materials':'a building materials company','Health Care REITs':'a company that owns and rents out medical buildings','Power Producers & Renewables':'a power producer','Mortgage Finance':'a mortgage finance company','Multi-Utilities':'a utility company','Water Utilities':'a water utility','Hotel REITs':'a company that owns hotels','Office REITs':'a company that owns and rents out offices','Conglomerates':'a company that owns several different kinds of businesses','Gas Utilities':'a natural gas utility','Industrial REITs':'a company that owns and rents out warehouses','Transport Infrastructure':'a company that runs airports, ports or roads','Paper & Wood Products':'a paper and wood products company','Tobacco':'a tobacco and nicotine company','Capital Markets':'a finance and investment company','Wholesale Distributors':'a wholesale distributor','Wireless Telecom':'a wireless phone company'}
ST=dict(zip('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR'.split(),'Alabama,Alaska,Arizona,Arkansas,California,Colorado,Connecticut,Delaware,Florida,Georgia,Hawaii,Idaho,Illinois,Indiana,Iowa,Kansas,Kentucky,Louisiana,Maine,Maryland,Massachusetts,Michigan,Minnesota,Mississippi,Missouri,Montana,Nebraska,Nevada,New Hampshire,New Jersey,New Mexico,New York,North Carolina,North Dakota,Ohio,Oklahoma,Oregon,Pennsylvania,Rhode Island,South Carolina,South Dakota,Tennessee,Texas,Utah,Vermont,Virginia,Washington,West Virginia,Wisconsin,Wyoming,D.C.,Puerto Rico'.split(',')))
def plain(s):
    n=name[s];f=info.get(s)
    if re.search(r'\bacquisitions?\b|\bSPAC\b|blank check',n,re.I) and (not f or f['industry'] in('Capital Markets','')):
        return 'A blank-check company, or SPAC. It raised money from investors to go buy a private business and take it public.'
    if re.search(r'\b(fund|funds|municipal|income trust|opportunities trust)\b',n,re.I) and (not f or f['industry'] in('Capital Markets','')):
        return 'An investment fund whose shares trade like a stock. It pools money from investors and invests it for them.'
    if not f or f['industry'] not in DO:return ''
    c=f['city'].strip();r=ST.get(f['state'].strip()) if f['country']=='United States' else f['country'].strip();w=DO[f['industry']]
    where=(f' It is based in {c}, {r}.' if c and r and c.lower()!=r.lower() else f' It is based in {r}.' if r else '')
    return w[0].upper()+w[1:]+'.'+where
R=collections.defaultdict(dict);st=collections.Counter()
for r in rows:
    s=r['symbol'];t=page.get(s);x=text.get(t,'') if t else '';w=web.get(s,'')
    if x and OLD.search(x[:200]):x=''
    if x:v=[x,t];st['wikipedia']+=1
    else:
        x=plain(s);v=[x,''];st['plain' if x else 'none']+=1
    if w:w=re.sub(r'^http://','https://',w)
    st['website']+=bool(w);R[(s+'_')[:2]][s]=v+[w]
assert st['website']>4500 and st['plain']+st['wikipedia']>5000,st
for f in glob.glob(OUT+'/*.json'):
    if os.path.basename(f)[:-5] not in R and not f.endswith('index.json'):os.remove(f)
for k,v in R.items():json.dump(v,open(f'{OUT}/{k}.json','w'),ensure_ascii=False,separators=(',',':'))
json.dump({'v':1,'updated':str(today),**st},open(OUT+'/index.json','w'));print(dict(st))
