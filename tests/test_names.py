from harness import *
use(claude='fakeclaude'); d=project('names'); sys.path.insert(0,SERVICE); harness_use=use
import types; from core import *; import team, gitwork as gw; from agents import Gone
ck=check
settings.update({'picks':{'claude':{'team':{'use':True,'model':'haiku','effort':'low'}},**{a:{'team':{'use':a in('grok','codex')}} for a in('grok','codex','gemini','local')}}})
team.reviewer=lambda lead: None; real=team.use; seen={}
def use(who,cwd,mode,text,job,emit,grants=None,effort=None):
    t=text.split('Task: ')[1].split('\n')[0]; seen.setdefault(t,[]).append((who,text))
    if who=='grok': raise Gone("Rate limited: usage limit")
    if who=='codex': open(cwd+'/index.md','w').write('x\n'); return 'ok'
    return real(who,cwd,mode,text,job,emit,grants,effort)
team.use=use
brief='Create ch2.md. Line 1 exactly: `Written by grok`. Line 3: one sentence on what add() in m.py does. The last line starts with "How I read this:" and says in the first person, with your name, which model you are and what you read. Change nothing else; do not run anything.'
p={'name':'names','test':'','tasks':[{'id':'1','title':'Chapter two','who':'grok','files':['ch2.md'],'after':[],'brief':brief},{'id':'2','title':'Index','who':'codex','files':['index.md'],'after':['1'],'brief':'Make index.md listing the author of ch2.md (grok).'}]}
approvals.tick=lambda a: approvals.answer(a['id'],'deny')
live=types.SimpleNamespace(extra={'phase':'planned','plan':p},cwd=d); job=Job('team','claude','go',d); out=[]; team.run(live,job,'claude',live.extra,gw.main_copy(d),lambda k,t: out.append(t) if k=='text' else None); job.end('done')
f=open(live.extra['copy']+'/ch2.md').read(); print('   ',repr(f)); r=''.join(out)
ck('stand-in signs with its own name',f.startswith('Written by Claude') and 'grok' not in f.lower().replace('written by claude',''),f); ck('chat says who did it','**Chapter two**: done by Claude' in r,r)
ck('Grok was told it is Grok, Claude that it stands in',seen['Chapter two'][0][1].startswith('You are Grok,') and 'could not' not in seen['Chapter two'][0][1] and 'You are Claude,' in seen['Chapter two'][1][1] and 'Grok was to do this but could not' in seen['Chapter two'][1][1],seen)
ck('the next worker knows the real author','Chapter two: Claude' in seen['Index'][0][1],seen['Index']); ck('history has the real name',db.run("select agent from jobs where title='Chapter two'")==[{'agent':'claude'}],db.run('select agent,title from jobs'))
live.extra['copy']; import tools; logd=[]; tools.project_log=lambda j,t: logd.append(t); o=[]; team.turn(live,Job('team','claude','merge',d),'claude','merge','merge',lambda k,t:o.append(t)); ck('merge log has the real name',logd and 'Chapter two: Claude' in logd[0] and 'Index: Codex' in logd[0],(logd,o)); done()
