import {makeAI} from './ai.js';
import * as E from './engine.js';
const {clip,plain,LEVEL,LVL}=E;
const no=(code,say)=>Object.assign(new Error(code),{code,say});
const SAY={rate_limited:'Too many people are using it right now. Wait a minute and try again.',day_limit:'The site has used up its free AI for today. Everything already built still opens. New plans and lessons work again tomorrow.',mine:"You've hit today's limit for one person. Everything already built still opens, and you can make more tomorrow.",
  bad:'The research came back incomplete, so nothing is shown. Try again.',slow:'That took too long. Try again.',no_key:"The site isn't finished setting up yet.",no_search:"Web search isn't switched on yet, and this site won't guess."};
const STARTS=['Total beginner','Know the basics','Pretty advanced'],DAY_CALLS=90;
const OK=/^(plans|courses|units|majors)\/[a-z0-9-]{3,190}$/;
// store: {get(path)->object|null, set(path,object)}   schoolsText: ()->the schools.json text
export function makeHandler({env,store,seed,schoolsText,log=()=>{}}){
  const load=async p=>OK.test(p)?await store.get(p).catch(()=>null)||await seed(p).catch(()=>null):null;
  async function school(b){
    const name=plain(b.school,120),dom=String(b.domain||'').toLowerCase();if(name.length<2)throw no('bad_request');
    if(!/^[a-z0-9.-]{3,80}$/.test(dom))return{school:name,domain:''};
    const t=await schoolsText(),hits=[];let i=-1;while((i=t.indexOf(`,"${dom}"]`,i+1))>=0&&hits.length<9){try{hits.push(JSON.parse(t.slice(t.lastIndexOf('["',i),i+dom.length+4))[0])}catch(e){}}
    return hits.length?{school:hits.find(x=>x===String(b.school))||hits[0],domain:dom}:{school:name,domain:''}}
  const level=b=>LEVEL[b.level]?b.level:'bachelors';
  const getPlan=async k=>await load('plans/'+k);
  async function getCourse(ck){const c=await load('courses/'+String(ck));if(c?.v!==2)throw no('gone','Open the course again first.');return c}
  const num=(v,n)=>{v=Math.floor(+v);if(!(v>=0&&v<n))throw no('bad_request');return v};

  const ops={
    async majors(b,x){const q={...await school(b),level:level(b)};if(!q.domain)throw no('bad_request');const k='majors/'+E.key(q.domain,70)+'-'+q.level+'-v2';
      return await load(k)||await x.save(k,await E.majors(x.ai,q))},
    async plan(b,x){const q={...await school(b),level:level(b),campus:plain(b.campus,50)},m=v=>plain(v,90);
      if(b.parts){q.parts={major:m(b.parts.major),second:m(b.parts.second),minor:m(b.parts.minor)};const y=q.parts;if(y.major.length<2||!(y.second||y.minor))throw no('bad_request');q.major=y.major+(y.second?' and '+y.second:'')+(y.minor?`${y.second?',':''} with a minor in ${y.minor}`:'')}
      else{q.major=m(b.major);if(q.major.length<2)throw no('bad_request')}
      const k='plans/'+E.planKey(q),p=await load(k);if(p)return p;
      const n=await x.save(k,await E.plan(x.ai,q,x.step));
      if(n.official&&n.named)try{const r=await store.get('recent')||[];await store.set('recent',[[k.slice(6),n.major+' at '+n.school],...r.filter(z=>z[0]!==k.slice(6))].slice(0,30))}catch(e){}
      return n},
    async course(b,x){let q,ck;
      if(b.from){const p=await getPlan(String(b.from));if(!p)throw no('gone','Open the plan again first.');const i=num(b.i,p.courses.length),c=p.courses[i];ck=E.classKey(String(b.from),c,i);
        q={ck,cls:true,code:c[2],title:c[3],desc:c[5],school:p.school,major:p.major,level:LVL[p.level]||LVL.bachelors,from:String(b.from)}}
      else{q={title:plain(b.title,140),goal:plain(b.goal,160),level:STARTS.includes(b.level)?b.level:STARTS[0]};if(q.title.length<2)throw no('bad_request');ck=E.topicKey(q);q.ck=ck}
      const k='courses/'+ck,c=await load(k);return c?.v===2?c:x.save(k,await E.course(x.ai,q,x.step))},
    async unit(b,x){const c=await getCourse(b.ck),i=num(b.i,c.units.length),k='units/'+c.q.ck+'-w'+(i+1);return await load(k)||await x.save(k,await E.unit(x.ai,c,i))},
    async check(b,x){const c=await getCourse(b.ck),i=num(b.i,c.units.length),k='units/'+c.q.ck+'-w'+(i+1),u=await load(k);if(!u)throw no('gone','Open the unit again first.');if(u.ok&&u.fc)return u;return x.save(k,await E.check(x.ai,c,u,i,false))},
    async quiz(b,x){const c=await getCourse(b.ck),i=num(b.i,c.units.length),u=await load('units/'+c.q.ck+'-w'+(i+1));if(!u)throw no('gone','Open the unit again first.');return{quiz:(await E.check(x.ai,c,u,i,true)).quiz}},
    async ask(b,x){const c=await getCourse(b.ck),i=num(b.i,c.units.length),u=await load('units/'+c.q.ck+'-w'+(i+1)),q=clip(b.q,2000);if(!u||!q)throw no('gone','Open the unit again first.');
      return E.teach(x.ai,c,u,i,q,(Array.isArray(b.log)?b.log:[]).slice(-4).map(z=>[clip(z?.[0],600),clip(z?.[1],1500)]))},
    async grade(b,x){const c=await getCourse(b.ck),t=clip(b.t,14000);if(t.length<20)throw no('bad_request');if(b.i==='p')return E.grade(x.ai,c,null,0,t);
      const i=num(b.i,c.units.length),u=await load('units/'+c.q.ck+'-w'+(i+1));if(!u)throw no('gone','Open the unit again first.');return E.grade(x.ai,c,u,i,t)}
  };
  const json=(o,s=200,h={})=>new Response(JSON.stringify(o),{status:s,headers:{'content-type':'application/json','cache-control':'no-store',...h}});
  return async function handle(req,{ip='',waitUntil}={}){
    const url=new URL(req.url);
    if(req.method==='GET'){const p=url.searchParams.get('p')||'';if(p==='recent')return json(await store.get('recent').catch(()=>null)||[]);const o=await load(p);return o?json(o):json(null,404)}
    if(req.method!=='POST')return json({error:'method'},405);
    const site=req.headers.get('sec-fetch-site');if(site&&site!=='same-origin')return json({error:'origin'},403);
    const text=await req.text();if(text.length>60000)return json({error:'too_big'},413);
    let b;try{b=JSON.parse(text)}catch(e){return json({error:'bad_request'},400)}
    if(!b||typeof b!=='object'||!Object.hasOwn(ops,b.op))return json({error:'bad_request'},400);
    // The answer can take minutes, so the reply stays open: blank lines while working, {step} notes, then {ok} or {error}
    const enc=new TextEncoder(),{readable,writable}=new TransformStream(),w=writable.getWriter();let open=true;
    const put=s=>open&&w.write(enc.encode(s+'\n')).catch(()=>{open=false});
    const day=new Date().toISOString().slice(0,10);let who='';
    const onCall=async()=>{who||=[...new Uint8Array(await crypto.subtle.digest('SHA-256',enc.encode(day+ip)))].slice(0,8).map(x=>x.toString(16).padStart(2,'0')).join('');
      const k=`use/${day}/${who}`,n=(await store.get(k).catch(()=>null))?.n||0;if(n>=DAY_CALLS)throw no('mine');await store.set(k,{n:n+1}).catch(()=>{})};
    const x={ai:makeAI(env,{onCall,log}),step:s=>put(JSON.stringify({step:s})),save:async(k,o)=>{await store.set(k,o).catch(e=>log('save failed',k,e?.message));return o}};
    const job=(async()=>{const beat=setInterval(()=>put(''),4000);put('');
      try{put(JSON.stringify({ok:await ops[b.op](b,x)}))}
      catch(e){log('failed',b.op,e?.code||e?.message,e?.detail||'');put(JSON.stringify({error:e?.code||'error',say:e?.say||SAY[e?.code]||'Something went wrong. Try again.'}))}
      clearInterval(beat);await w.close().catch(()=>{})})();
    waitUntil?.(job);
    return new Response(readable,{headers:{'content-type':'application/x-ndjson','cache-control':'no-store','x-content-type-options':'nosniff'}});
  }
}
