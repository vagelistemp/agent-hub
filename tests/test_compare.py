from harness import *
import harness
def allow(f): harness.policy = f
os.environ["HUB_QUIET"] = "3"; use(claude="fakeclaude", grok="fakegrok", gemini="fakeagy", codex="fakecodex"); project("cmp"); start(); from harness import ck, ok, srv
d=P+'/cmp'; time.sleep(2)
S=lambda b: req('POST','/hub/settings',b,ok); pk=lambda: st()['settings']['picks']; act=lambda:[x['id'] for x in st()['setups'] if x['active']]
# lists
L={g:[m['id'] for m in req('GET',f'/agents/{g}/v1/models',k=ck)[1]['data']] for g in ('claude','codex','grok','gemini','together')}; print(L)
check('lists are separate, no plain names',L['together']==['team','compare'] and all(g not in L[g] for g in ('claude','grok','gemini')) and all(L[g] for g in L),L)
check('old list still there','team' in str(req('GET','/agents/v1/models',k=ck))); check('unknown list refused',req('GET','/agents/foo/v1/models',k=ck)[0]>=400)
gm=[m for m in L['grok'] if 'fast' in m][0]
def via(g,model,q,eff,sess): return req('POST',f'/agents/{g}/v1/chat/completions',{"model":model,"messages":msgs(d,[U(q)]),"tools":[{}],"stream":False,"reasoning_effort":eff},ck,{'X-Hermes-Session':sess})[1]['choices'][0]['message']['content']
r=via('grok',gm,'hi','low','e1'); check('exact model and effort arrive','m-fast low' in r,r)
# setups
S({'picks':{'grok':{'solo':{'effort':'medium'}},'codex':{'team':{'use':False}}}}); before=pk(); check('none active at first',act()==[],act())
for s in ('cheap','best','second'):
    c,_=req('POST','/hub/setup',{'name':s},ok); check('setup '+s+' active',c==200 and act()==[s],(c,act()))
p=pk(); check('second opinion turns advisors on, use untouched',p['claude']['solo']['advisor_on'] and not p['codex']['team']['use'] and p['local']==before['local'],p)
req('POST','/hub/setup',{'name':'undo'},ok); strip=lambda p: json.dumps(p,sort_keys=True); check('undo after three setups brings back own choices',strip(pk())==strip(before) and not st()['settings']['picks_before'],pk())
check('unknown setup refused',req('POST','/hub/setup',{'name':'x'},ok)[0]==400); check('setup needs control key',req('POST','/hub/setup',{'name':'cheap'},ck)[0] in (401,403))
saved=json.load(open(ST+'/settings.json')); import importlib.util as iu; o=subprocess.run(['/usr/bin/python3','-Bc','import sys,json; sys.path.insert(0,%r); from core import settings; print(json.dumps(settings.d["picks"]))'%SERVICE],stdout=-1,text=True).stdout; check('choices survive a hub restart',strip(json.loads(o))==strip(before),o)
# compare, Claude off
S({'claude_on':False,'picks':{'local':{'compare':{'use':False}}}}); h=[U('what is this')]
r=chat('compare',d,h,'c1'); check('works with Claude off',r.count('\n## ')>=2 and 'Claude is switched off' in r and 'Grok' in r and 'Gemini' in r,r); check('nobody asks for an OK','Waiting for your OK' not in r and 'decline' in r,r); check('gemini read-only',' plan pid' in r,r); print(r[:1200])
r2=chat('compare','/nope',[U('what is up')],'c2'); check('no project needed',r2.count('\n## ')>=2,r2)
h+=[A(r),U('judge')]; r=chat('compare',d,h,'c1'); check('judge',' = Grok' in r and ' = Gemini' in r and 'compared them' in r,r)
open(T+'/SIGNEDOUT','w').close(); r=chat('compare',d,[U('again')],'c3'); os.remove(T+'/SIGNEDOUT'); check('failing ones are named, others still answer','Codex' in r and ('Could not' in r or 'Not taking part' in r),r)
res=[]; t=threading.Thread(target=lambda:res.append(chat('compare',d,[U('HANG')],'c4'))); t.start(); time.sleep(5); j=[x for x in st()['jobs'] if x['kind']=='compare']; [req('POST','/hub/stop',{'job':x['id']},ok) for x in j]; t.join(20); check('stop ends all',res and 'Stopped' in res[0] and not st()['jobs'],(res,st()['jobs']))
t0=time.time(); w=[]; tw=threading.Thread(target=lambda:w.append(chat('compare',d,[U('HANG')],'c6'))); tw.start(); q=[]; t=threading.Thread(target=lambda:q.append(chat('grok',d,[U('HANG')],'c7'))); t.start(); time.sleep(7); [req('POST','/hub/stop',{'job':x['id']},ok) for x in st()['jobs'] if x['kind']=='chat']; t.join(15); check('quiet is said once in a chat',q and q[0].count('Nothing from Grok')==1 and 'Stopped' in q[0],q)
tw.join(45); check('silent ones are given up on',w and w[0].count('no sign of life')==3 and time.time()-t0<42,(w,time.time()-t0))
S({'picks':{a:{'compare':{'use':False}} for a in ('claude','codex','grok','gemini')}}); r=chat('compare',d,[U('x')],'c5'); check('nobody on: explained','Nobody is switched on' in r,r)
check('nothing written',subprocess.run(['git','-C',d,'status','--short'],stdout=-1).stdout==b''); done()
