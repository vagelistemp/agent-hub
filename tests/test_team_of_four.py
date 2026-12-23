from harness import *
import harness
use(codex="fakecodex", grok="fakegrok", gemini="fakeagy", hermes="fakehermes"); os.environ["FAKE_FOUR"] = "1"; start(); from harness import ck, ok, srv
import glob; d=P+'/team4proj'; os.makedirs(d); open(d+'/m.py','w').write('A=1\n')
g=lambda *a: subprocess.run(['git','-C',d,*a],stdout=-1,text=True).stdout; g('init','-qb','main'); g('add','-A'); g('commit','-qm','first'); time.sleep(2)
use=lambda **k: req('POST','/hub/settings',{'picks':{a:{'team':v} for a,v in k.items()}},ok)
req('POST','/hub/settings',{'lead':'codex','reviewer':'gemini'},ok); use(grok={'use':True,'model':'m-fast','effort':'low','advisor_on':True,'advisor':'gemini:m-big'},gemini={'use':True},claude={'use':False},local={'use':False})
h=[U('build')]; r=chat('team',d,h); lead=open(T+'/lead.txt').read(); check('lead told about exactly who is on',all(f'- "{a}"' in lead for a in('grok','gemini','codex')) and '- "claude"' not in lead and '- "local"' not in lead and 'grok|gemini' in lead or 'codex|grok|gemini' in lead,lead[:900]); check('plan uses them; unknown worker goes to the lead',all(x in r for x in('Part grok | Grok','Part gemini | Gemini','Part martian | Codex')),r)
h+=[A(r),U('go')]; r=chat('team',d,h); check('all did their part',r.count('done by')==4 and 'done by Grok' in r and 'done by Gemini' in r,r); js=req('GET','/hub/history',k=ok)[1]['jobs']; check('a team worker asked its advisor',any(j['kind']=='advisor' and j['agent']=='gemini' and j['status']=='done' for j in js) and 'ADVICE' in open(glob.glob(R+'/worktrees/*/four/wg.txt')[0]).read(),js[:3]); check('chosen reviewer reviews','Gemini is reviewing' in r,r)
L=[json.loads(l) for l in open(T+'/acp.log')]; check('team model and effort used',['model','m-fast'] in [x[1].get('set') for x in L if x[0]=='grok'] and ['reasoning_effort','low'] in [x[1].get('set') for x in L if x[0]=='grok'])
h+=[A(r),U('merge')]; r=chat('team',d,h); import glob; check('merged and in the project log','Merged' in r and 'Part grok: Grok' in open(glob.glob(V+'/Agent-Hub/Projects/*/Log.md')[0]).read(),r)
use(grok={'use':False},gemini={'use':False},codex={'use':False}); r=chat('team',d,[U('x')],'n'); check('nobody on: explained','No provider is switched on' in r,r); done()
