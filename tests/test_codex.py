from harness import *
import harness
def allow(f): harness.policy = f
use(codex="fakecodex"); project("codex"); start(); from harness import ck, ok, srv
d=P+'/codex'
check('no key',req('GET','/hub/state')[0]==401); check('client key cannot approve',req('POST','/hub/approve',{},ck)[0]==401); check('control key not for chat',req('POST','/agents/v1/chat/completions',{},ok)[0]==401)
check('web page refused',req('GET','/v1/models',h={'Origin':'http://x'})[0]==403); check('other host refused',req('GET','/v1/models',h={'Host':'evil.com'})[0]==403)
check('home folder refused','Which project' in chat('codex',os.path.expanduser('~'),[U('hi')],'h'))
check('background jobs refused',req('POST','/agents/v1/chat/completions',{"model":"codex","messages":[U('Title?')]},ck)[0]==400)
check('memory review free',chat('codex',d,[U('Review the conversation above and consider saving')],'r')=='Nothing to save.')
r=chat('codex',d,[U('go')]); check('ask mode: edit and command asked','file accept, command accept' in r and [l[0] for l in log]==['edit','command'],(r,log)); pid=r.split('pid ')[1]
h=[U('go'),A(r),U('again')]; allow(lambda a:'session'); log.clear(); r2=chat('codex',d,h); check('same program kept',pid in r2,r2); 
log.clear(); h+=[A(r2),U('third')]; r3=chat('codex',d,h); check('session grant remembered',log==[],log)
r3b=chat('codex',d,h); check('repeat request replayed',r3b==r3 and len(req('GET','/hub/history',k=ok)[1]['jobs'])==3)
log.clear(); h+=[A(r3),U('DELETE it')]; allow(lambda a:'deny'); r4=chat('codex',d,h); check('delete always asks, can be refused','file decline' in r4 and log[0][0]=='delete' and log[0][3],(r4,log))
req('POST','/hub/mode',{'key':'s1:codex','mode':'edits'},ok); allow(lambda a:'once'); log.clear(); h+=[A(r4),U('five')]; r5=chat('codex',d,h); check('edit mode: only command asks','file accept' in r5 and [l[0] for l in log] in([],['command']),(r5,log))
log.clear(); h+=[A(r5),U('GITDIR')]; allow(lambda a:'deny'); r5=chat('codex',d,h); allow(lambda a:'once'); check('edit mode: git folder still asks',log[:1] and log[0][0]=='outside' and 'file decline' in r5,(r5,log))
h+=[A(r5),U('HANG')]; b={"model":"codex","messages":msgs(d,h),"tools":[{}],"stream":True}; c,resp=req('POST','/agents/v1/chat/completions',b,ck,{'X-Hermes-Session':'s1'},raw=True); resp.fp.readline(); time.sleep(1); run=len(st()['jobs']); resp.close(); c.close(); time.sleep(6.5)
check('Stop in Hermes stops it',run==1 and st()['jobs']==[] and st()['recent'][0]['status']=='stopped',st()['recent'][:1])
s,a=req('POST','/hub/ask',{'agent':'codex','folder':d,'brief':'fix'},ck); check('handoff works',a['ok'] and 'command accept' in a['text'],a)
req('POST','/hub/settings',{'cutoff':10},ok); s,a=req('POST','/hub/ask',{'agent':'codex','folder':d,'brief':'fix2'},ck); check('cutoff blocks handoff',not a['ok'] and '12%' in a['text'],a)
req('POST','/hub/settings',{'profile':'save'},ok); check('switched off','switched off' in chat('codex',d,[U('x')],'z')); check('bad setting refused',req('POST','/hub/settings',{'cutoff':'x'},ok)[0]==400)
check('files recorded',any('m.py' in j['files'] for j in req('GET','/hub/history',k=ok)[1]['jobs'])); check('tokens recorded',req('GET','/hub/history',k=ok)[1]['jobs'][-1]['tokens_cached']==40)
srv.terminate(); srv.wait(20); check('no program left behind',subprocess.run(['pgrep','-f',S+'/fakecodex'],stdout=-3).returncode!=0); print(open(T+'/hub.log').read()[-600:]); done()
