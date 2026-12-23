import time,json,sys
from selenium import webdriver
U=open('safari_url.txt').read().strip()
d=webdriver.Safari();d.set_window_size(1300,950);d.set_script_timeout(60)
print(d.capabilities.get('browserVersion'),U)
J=d.execute_script
JUMP='''const cb=arguments[arguments.length-1],n=arguments[0],st=arguments[1];let t=[],last=performance.now(),k=0;
function f(now){t.push(now-last);last=now;scrollBy(0,st);if(++k<n)requestAnimationFrame(f);else{t.sort((a,b)=>a-b);cb([t.length,+t[t.length>>1].toFixed(1),+t[Math.floor(t.length*.95)].toFixed(1),+t[t.length-1].toFixed(1),Math.round(scrollY)])}}requestAnimationFrame(f)'''
def until(js,t=20):
    a=time.time()
    while time.time()-a<t:
        if J('return '+js):return round((time.time()-a)*1000)
        time.sleep(.01)
    return None
for r in range(3):
    a=time.time();d.get(U+('&' if '?' in U else '?')+'r=%d'%(time.time()));u=until("document.querySelectorAll('#list>button').length>0");n=until("!document.querySelector('#newsWrap').hidden")
    print('load',r,'list ready ms',round((time.time()-a)*1000),'nav timing',J("const t=performance.timing;return [t.responseStart-t.navigationStart,t.domInteractive-t.navigationStart,t.loadEventEnd-t.navigationStart]"))
    print('  files',J("return performance.getEntriesByType('resource').map(e=>[e.name.split('/').pop().slice(0,30),Math.round(e.startTime),Math.round(e.duration)])"))
J("window.E=[];addEventListener('error',e=>E.push(e.message))")
d.save_screenshot('s1.png')
for s in ['GOOGL','META','JPM','V']:
    a=time.time();J("document.querySelector('#list>[data-s=\"%s\"]').click()"%s);x=until("document.querySelectorAll('.own b').length>0 && document.querySelector('#list>[data-s=\"%s\"]').getAttribute('aria-expanded')=='true'"%s);print('open',s,x,'ms',J("return document.querySelectorAll('.own b').length"))
d.save_screenshot('s2.png')
J("scrollTo(0,0)");time.sleep(.5)
print('scroll slow [frames,median,p95,max,y]',d.execute_async_script(JUMP,240,14))
d.save_screenshot('s3.png')
print('scroll fast',d.execute_async_script(JUMP,240,120));d.save_screenshot('s4.png')
print('blank rows on screen',J("return [...document.querySelectorAll('#list>button')].filter(b=>{const r=b.getBoundingClientRect();return r.bottom>0&&r.top<innerHeight&&!b.innerText.trim()}).length"),'rows',J("return document.querySelectorAll('#list>button').length"))
q=time.time();J("const q=document.querySelector('#q');q.value='hub';q.dispatchEvent(new Event('input',{bubbles:true}))");print('search',until("document.querySelector('#list>[data-s=HUBS]')!=null"),'ms')
J("scrollTo(0,0);const s=document.querySelector('#dSel');s.value='2026-12-15';s.dispatchEvent(new Event('change'))");print('pick day',until("document.querySelector('#newsDay').textContent.includes('December 15')"),'ms');time.sleep(.5);d.save_screenshot('s5.png')
print('errors',J('return E'));d.quit()
