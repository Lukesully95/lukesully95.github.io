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
for rnd in range(2):
  for v in ['va','vb','vc']:
    d.get('http://localhost:8123/%s.html?%d'%(v,time.time()));until("document.querySelectorAll('#list [data-s]').length>20");time.sleep(1.5)
    a=d.execute_async_script(JUMP,240,14);J("scrollTo(0,0)");time.sleep(.4)
    b=d.execute_async_script(JUMP,240,120);y=J("return document.querySelectorAll('#list [data-s]').length");c=d.execute_async_script(JUMP,240,300)
    t0=time.time();J("document.querySelector('#list [data-s=JPM]').click()");x=until("document.querySelectorAll('.own b').length>0")
    print(rnd,v,'slow',a,'fast',b,y,'very fast',c,J("return document.querySelectorAll('#list [data-s]').length"),'open',x)
    d.save_screenshot('s%d.png'%(['va','vb','vc'].index(v)+1))
d.quit()
