"""Saves each trading day's big moves to news/<date>.json, finds a news story for each one, and lists the days in news/index.json."""
import json,os,re,sys,time,glob,datetime as dt,urllib.request,urllib.parse,email.utils,xml.etree.ElementTree as X
site=sys.argv[1];D=os.path.join(site,'news');os.makedirs(D,exist_ok=True)
ALIAS={'GOOGL':['Google','Alphabet'],'GOOG':['Google','Alphabet'],'SPCX':['SpaceX'],'TSM':['TSMC','Taiwan Semiconductor'],'BRK-A':['Berkshire'],'JPM':['JPMorgan','JP Morgan'],'META':['Meta'],'MU':['Micron'],'AMD':['AMD'],'LLY':['Eli Lilly','Lilly'],'SKHY':['SK hynix'],'AMZN':['Amazon'],'XOM':['Exxon'],'KEP':['KEPCO','Korea Electric'],'BBD':['Bradesco'],'PANW':['Palo Alto'],'V':['Visa'],'WMT':['Walmart'],'NVO':['Novo'],'JNJ':['J&J','Johnson & Johnson']}
GENERIC={'american','united','general','first','global','national','advanced','applied','international','bank','royal','grupo','banco','texas','southern','western','new','the','capital','digital','energy','standard','public','home','take','johnson','palo','charter','freedom'}
UP=re.compile(r'\b(jump|soar|surg|rall|ris(e|es|ing)|rose|gain|climb|pop(s|ped)|up\b|record|high|rocket|leap|spike|boost|top(s|ped)|beat|rebound|advance|skyrocket)',re.I)
DN=re.compile(r'\b(fall|fell|drop|plung|sink|sank|slid|slump|tumbl|down\b|los(e|es|t|ing)\b|crash|declin|crater|plummet|div(e|es|ed)\b|low(er)?\b|sell-?off|cut|miss|tank)',re.I)
STOCK=re.compile(r'\b(stock|shares?|market|investors?|wall street|earnings|valu|nasdaq|s&p|trillion|billion|stake|analyst|results|guidance|deal|fda)',re.I)
GOOD=re.compile(r'reuters|cnbc|bloomberg|wall street journal|wsj|barron|marketwatch|yahoo|investopedia|investor.s business|financial times|associated press|ap news|business insider|fortune|forbes|cnn|motley fool|axios|techcrunch|new york times|the verge|quartz|fierce|stat news|biospace|benzinga|investing\.com|seeking alpha|morningstar',re.I)
JUNK=re.compile(r'marketbeat|defense world|etf daily|simply wall|tipranks|stock ?titan|trading ?view|kalkine|zacks|gurufocus|moomoo|law|globenewswire|pr newswire|business wire|ad.hoc|stocktwits|intellectia|ainvest|aol',re.I)
JT=re.compile(r'class action|investigation|deadline|shareholder alert|sold by|acquired by|shares (bought|sold)|position (in|cut|raised)|price prediction|should you buy|live updates|\bvs\.?\b|technical analysis|put options|call options',re.I)
def feed(u):
    r=urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36'})
    with urllib.request.urlopen(r,timeout=20) as f:root=X.fromstring(f.read())
    out=[]
    for i in root.iter('item'):
        t=i.findtext('title') or '';l=i.findtext('link') or '';s=i.findtext('source') or i.findtext('{https://www.bing.com/news/search?q=&format=rss}Source') or ''
        for c in i:
            if c.tag.endswith('Source') and not s:s=c.text or ''
        if s and t.endswith(' - '+s):t=t[:-len(s)-3]
        q=urllib.parse.parse_qs(urllib.parse.urlparse(l).query)
        if 'bing.com' in l and q.get('url'):l=q['url'][0]
        try:p=email.utils.parsedate_to_datetime(i.findtext('pubDate'))
        except Exception:continue
        t=re.sub(r'\s*(- [^-]{2,40})?\((NASDAQ|NYSE|NYSEARCA|OTC)[^)]*\)\s*$|\s*\([A-Z.]+:(NASDAQ|NYSE)\)\s*$','',t)
        if l.startswith('http'):out.append((t.strip(),s.strip(),l,p if p.tzinfo else p.replace(tzinfo=dt.timezone.utc)))
    return out
def subject(x):
    h=x['h'];n=re.split(r' (?:gained|lost|jumped|fell|passed) ',h)[0] if x['k']=='value' else ''
    if x['k']!='value':
        r=re.match(r'(.+?) (?:reported a new [\d.]+% stake in (.+)|raised its (.+) stake to|cut its (.+) stake to)',h)
        if not r:return None
        return r[1],next(g for g in r.groups()[1:] if g)
    return None,n
def words(s,n):
    w=ALIAS.get(s) or [n]
    f=re.split(r'[\s,]+',n)[0]
    if s not in ALIAS and len(f)>=4 and f.lower() not in GENERIC:w=w+[f]
    return w
def has(t,s,n):                                  # the headline has to name the company early on, as a name and not a plain word
    for w in words(s,n):
        if re.search(re.escape(w)+r"(-(backed|owned|led|linked)|.s .*exposure)",t,re.I):continue
        for m in re.finditer(r'(?<!\w)'+re.escape(w)+r'(?!\w)',t[:75],re.I if len(w)>4 else 0):
            if m[0][0].isupper() or w[0].islower():return True
    return len(s)>=3 and bool(re.search(r'(?<!\w)'+re.escape(s)+r'(?!\w)',t[:75]))
def pick(x,close):
    sub=subject(x)
    if not sub:return None
    who,n=sub;d=dt.date.fromisoformat(close);s=x['s'];main=words(s,n)[0];up=not x['n'].startswith('-')
    q=f'{main} {who} stake' if who else f'{main} stock'
    a=d-dt.timedelta(5 if who else 0);b=d+dt.timedelta(3)
    urls=['https://news.google.com/rss/search?'+urllib.parse.urlencode({'q':f'{q} after:{a} before:{b}','hl':'en-US','gl':'US','ceid':'US:en'})]
    if (dt.date.today()-d).days<7:urls.append('https://www.bing.com/news/search?'+urllib.parse.urlencode({'q':q,'format':'rss','setlang':'en-US','cc':'US'}))
    best=None
    for u in urls:
        try:L=feed(u)
        except Exception as e:print('  feed',repr(e)[:90]);fails.append(1);continue
        for i,(t,src,l,p) in enumerate(L):
            age=(p.date()-d).days
            if not has(t,s,n) or JUNK.search(src) or JT.search(t) or not(-5 if who else 0)<=age<=(5 if who else 1):continue
            good,wrong=(UP,DN) if up else (DN,UP)
            if who:
                if not re.search(r'(?<!\w)'+re.escape(re.split(r'[\s,]+',who)[-1 if re.fullmatch(r"[\w.'-]+( [\w.'-]+){1,2}",who) else 0])+r'(?!\w)',t,re.I):continue
                k=3
            else:
                g,w=bool(good.search(t)),bool(wrong.search(t))
                if not g or not src.isascii():continue
                k=3*g-2*w+(1 if STOCK.search(t) else -1)
                if k<1:continue
            k+=2*bool(GOOD.search(src))-i*.03-.5*abs(age)
            if not best or k>best[0]:best=(k,t,src,l)
    return [best[1][:180],best[2],best[3]] if best else None
fails=[]
save=lambda f,o:json.dump(o,open(f,'w'),ensure_ascii=False)
def ok(x):
    s=subject(x);t,src,_=x['a']
    return bool(s) and has(t,x['s'],s[1]) and src.isascii() and bool((DN if x['n'].startswith('-') else UP).search(t) or s[0])
def main():
    cur=json.load(open(f'{site}/news.json'))
    if cur.get('close') and cur.get('items'):
        f=f"{D}/{cur['close']}.json";old={(x['s'],x['h']):x for x in json.load(open(f))['items']} if os.path.exists(f) else {}
        for x in cur['items']:
            o=old.get((x['s'],x['h']),{})
            for k in('a','z'):
                if k in o:x[k]=o[k]
        save(f,{'close':cur['close'],'items':cur['items']})
    F=sorted(glob.glob(D+'/2*.json'),reverse=True);got=tot=0
    for i,f in enumerate(F):
        o=json.load(open(f));ch=False
        for x in o['items']:
            tot+=1
            if x.get('a') and not ok(x):x.pop('a');ch=True
            if not x.get('a') and x.get('z',0)<(8 if i<3 else 2) and len(fails)<12:      # z counts tries, recent days get more
                n=len(fails);a=pick(x,o['close'])
                if a:x['a']=a;x.pop('z',None);ch=True
                elif len(fails)==n:x['z']=x.get('z',0)+1;ch=True
                time.sleep(1)
            got+=bool(x.get('a'))
        if ch:save(f,o)
    json.dump([os.path.basename(f)[:-5] for f in F],open(D+'/index.json','w'))
    print('NEWS DAYS',len(F),'| stories',got,'of',tot,'| feed errors',len(fails))
main()
