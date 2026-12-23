from harness import *
import sys,os,tempfile,shutil,subprocess,types
B=T
os.makedirs(P+'/Old One/.git'); os.makedirs(P+'/Two/.git'); os.makedirs(R+'/talk')
sys.path.insert(0,SERVICE)
from core import *; import gitwork as gw, team, sessions, agents, tools; from agents import Gone
ck=check
def w(p,t='x\n'): os.makedirs(os.path.dirname(p),exist_ok=True); open(p,'w').write(t)
G=lambda d,*a: subprocess.run(['git','-C',d,*a],stdout=-1,stderr=-2,text=True).stdout
# ---- folders
d=B+'/essay'; w(d+'/draft.md'); w(d+'/.env','KEY=1'); w(d+'/sub/My Cert.PEM'); w(d+'/node_modules/a/b.js'); w(d+'/.env.example'); out=gw.prepare(d); f=G(d,'ls-files')
ck('folder with files: set up, secrets and junk left out','draft.md' in f and '.env.example' in f and '.env\n' not in f and 'PEM' not in f and 'node_modules' not in f and '.env' in out and any('PEM' in x for x in out) and not G(d,'status','--porcelain'),(f,out,G(d,'status','--porcelain')))
ck('files unchanged',open(d+'/.env').read()=='KEY=1' and sorted(os.listdir(d))==['.env','.env.example','.git','draft.md','node_modules','sub']); ck('a second time does nothing',gw.prepare(d) is None and G(d,'log','--oneline').count('\n')==1)
d=B+'/holds'; w(d+'/x.md'); os.makedirs(d+'/inner/.git')
try: gw.prepare(d); ok=False
except gw.Stop as e: ok='another git project' in str(e)
ck('folder that holds a project: refused, nothing left behind',ok and not os.path.exists(d+'/.git'))
d=B+'/big'; [w(f'{d}/{i}.txt') for i in range(30)]; ck('very big: refused','very big' in gw.trouble(d,files=20)); d=B+'/nocommit'; w(d+'/a.md'); G(d,'init','-q'); gw.prepare(d); ck('git without a first version: gets one',gw.is_ready(d))
ck('a shelf of projects is seen',gw.shelf(P) and not gw.shelf(B+'/essay')); a,b=gw.new(P,'My Essay'),gw.new(P,'My Essay'); ck('new project never reuses a folder',a!=b and gw.is_ready(b),(a,b))
# ---- bypass
class J: pass
def permits(mode,kind,title,detail,cmd=None,job='chat',easy=False):
    a=agents.Agent(B+'/essay',None,mode); asked=[]; j=Job(job,'claude','t',B); old=approvals.ask; approvals.ask=lambda *x,**k: asked.append(x) or 'deny'
    try: r=a.permit(j,lambda *_:None,kind,title,detail,cmd,easy)
    finally: approvals.ask=old; j.end('done')
    return r and not asked
c=lambda x,mode='ask',job='chat': permits(mode,'command','run a command',x,x,job)
ck('off by default: asks',not settings['bypass'] and not c('npm run build')); settings.update({'bypass':True})
ck('on: normal work is silent',all(c(x) for x in ('npm run build','for f in *.py; do cat $f; done','python3 build.py && ls','cat '+R+'/worktrees/a-123456/x/notes.md | wc -l','ls ~/Projects/agent-hub/tests')) and permits('ask','edit','change a.md','x') and permits('ask','tool:WebFetch','use WebFetch','{"url":"https://x.y"}') and permits('ask','network','use the internet','{}') and permits('ask','tool:open x','open a web page','https://x.y',None,'chat',True))
for x in ('rm -rf build','git push','sudo ls','cat ../control.key','cat ~/.ssh/id_rsa','curl http://127.0.0.1:%d/hub/settings'%PORT,'cat '+ST+'/hub.db','cat '+R+'/program/service/core.py','cat ~/.agent-hub/state/hub.db','echo x > $HOME/.config/agent-hub/config.json','agent-hub uninstall --yes --all','python3 ./manage.py uninstall','security find-generic-password -w x'): ck('on: still asks: '+x,not c(x))
ck('on: still asks outside, delete, plan, apps, connected tools',not any((permits('ask','outside','change ~/x','x'),permits('ask','delete','delete x','x'),permits('ask','plan','Start working on this plan','x'),permits('ask','tool:computer-use:Allow','use the app Notes','x'),permits('ask','tool:mcp__gmail__send','use gmail','x'),permits('ask','tool:Read','use Read','{"file_path":"/Users/x/.ssh/id_rsa"}'))))
ck('on: read-only mode stays read-only',not c('python3 build.py','plan') and not permits('plan','edit','change a.md','x') and not permits('plan','network','n','x') and c('cat draft.md','plan')); ck('on: handoffs from a local model still ask',not c('npm test','ask','handoff'))
settings.update({'bypass':False}); r=[]; j=Job('task','claude','t',B); ts=[threading.Thread(target=lambda k=k,e=e,g=g:r.append((k,approvals.ask(j,'command','run',k,g,e)))) for k,e,g in (('npm test',True,False),('rm x',False,True))]; [t.start() for t in ts]; time.sleep(.4); before=list(r); settings.update({'bypass':True}); approvals.wake(); time.sleep(.6)
ck('switched on while waiting: frees the normal one only',not before and r==[('npm test','once')] and len(approvals.list())==1,(before,r)); j.stop(); [t.join(3) for t in ts]; settings.update({'bypass':False})
# ---- the team's lead
settings.update({'picks':{a:{'team':{'use':a in('claude','codex')}} for a in PICKS}}); limits.blocked=lambda a: BL.get(a,''); BL={}; team.refresh_codex=lambda *_:None; team.catalog.recheck=lambda *_:None; told=[]; answers=[]
class Lead:
    def __init__(s,who,cwd,native,mode): s.who,s.cwd,s.native,s.mode=who,cwd,native,mode
    def run(s,job,text,images,emit):
        told.append((s.who,s.cwd,s.native,s.mode,text,images)); a=answers.pop(0)
        if a=='LOST' : raise Gone('No conversation found')
        s.native='N1'; [emit('text',a[i:i+7]) for i in range(0,len(a),7)]
    def close(s): pass
team.make=lambda who,cwd,native,mode,*a,**k: Lead(who,cwd,native,mode)
PL='Here is the plan.\n```json\n'+json.dumps({'name':'Trip Guide','test':'','tasks':[{'id':'1','title':'Write','who':'codex','files':['guide.md'],'brief':'Write guide.md'}]})+'\n```'
live=sessions.Live('T:team','team',R+'/talk','ask'); live.save(); hist=[]
def say(text,*ans,job=None):
    answers[:]=ans; told.clear(); out=[]; hist.append({'role':'user','content':text}); j=Job('team','claude',text,live.cwd); past=sessions.transcript(hist[:-1],60000,12000)
    try: team.turn(live,j,'claude',sessions.news(live,hist),text,lambda k,t: out.append(t) if k=='text' else None,past,[('image/png','QQ')] if text=='pic' else [])
    finally: j.end('done')
    t=''.join(out); hist.append({'role':'assistant','content':t}); sessions.remember(live,hist[:-1]); live.save(); return t
r=say('My cat is called PLUM. Thoughts on a trip to Crete?','Crete is `great`.'); ck('talking works without any folder',r=='Crete is `great`.' and told[0][1]==R+'/talk' and told[0][3]=='plan' and not live.extra.get('phase'),(r,told))
r=say('Spring or autumn?','Autumn. For example:\n```json\n{"a": 1}\n```\nok?'); ck('its own chat goes on',told[0][2]=='N1' and '"a": 1' in r and r.endswith('ok?'),(told,r))
r=say('hm','LOST','Fine.'); ck('lost chat: gets everything again',r=='Fine.' and 'PLUM' in told[-1][4] and told[-1][2] is None,told)
r=say('Make me a guide',PL); ck('plan: table, new folder announced, no JSON shown','| 1 | Write | Codex' in r and 'Projects/trip-guide' in r and '```' not in r and not os.path.exists(P+'/trip-guide'),r)
r=say('Should it have maps?','Shall I add maps?'); r2=say('yes','OK, maps it is.'); ck('"yes" to a question does not start the plan','has not started' in r and 'OK, maps' in r2 and not os.path.exists(P+'/trip-guide'),(r,r2))
r=say('make the plan again',PL); real=team.use
def use(who,cwd,mode,text,job,emit,grants=None,effort=None):
    if mode=='plan': return '```json\n{"problems": []}\n```' if 'Review this' in text else f'{who} thinks so'
    open(cwd+'/guide.md','a').write('hello\n'); return 'ok'
team.use=use; r=say('go'); GP=P+'/trip-guide'; ck('go: folder made, work done, delivered without "merge"',open(GP+'/guide.md').read()=='hello\n' and 'Finished. Everything is in' in r and '**merge**' not in r and live.cwd==GP and not G(GP,'status','--porcelain') and G(GP,'branch').strip()=='* main',r)
ck('remembered after a restart',sessions.Live('T:team','team','x','ask').cwd==GP)
r=say('add a line',PL); r=say('go'); ck('second round is delivered too',open(GP+'/guide.md').read()=='hello\nhello\n' and 'Finished' in r,r); ck('asked nothing',not approvals.list())
# existing folder with files, not git
live=sessions.Live('U:team','team',B+'/plain','ask'); hist=[]; w(B+'/plain/notes.md'); w(B+'/plain/.env'); r=say('talk','Sure.'); ck('talking in a normal folder changes nothing',not os.path.exists(B+'/plain/.git'))
r=say('do it',PL); ck('says what go will do','no version history yet' in r and not os.path.exists(B+'/plain/.git'),r); r=say('ok'); ck('existing folder: kept safe until merge','**merge**' in r and 'Nothing in your own project has changed' in r and '.env' in r and not os.path.exists(B+'/plain/guide.md'),r)
r=say('is it good?','Yes.'); ck('talk about finished work, in its copy',told[0][1]==live.extra['copy'] and 'not started' not in r,(told,r)); r=say('also a second',PL); r=say('merge'); ck('merge still works after a new plan','Merged' in r and os.path.exists(B+'/plain/guide.md') and open(B+'/plain/notes.md').read()=='x\n',r)
live=sessions.Live('X:team','team',R+'/talk','ask'); hist=[]; say('make it',PL)
for m in ('ok but make it shorter','yes, but use Gemini','go with option two instead','start over','go on','great idea, add maps'): r=say(m,PL); ck('a change, not a start: '+m,told and live.extra['phase']=='planned' and 'Finished' not in r,r)
hist.append({'role':'user','content':'other model here'}); hist.append({'role':'assistant','content':'Is blue fine?'}); r=say('yes','Blue then.'); ck('yes to another model does not start it','Blue then' in r and live.cwd==R+'/talk',r)
r=say('again',PL); r=say('Ok, looks good, go ahead!'); ck('a clear yes starts',live.cwd!=R+'/talk',r)
# others' opinions, other project, lead at its limit, picture
live=sessions.Live('V:team','team',R+'/talk','ask'); hist=[]; r=say('What do the others think?','```json\n{"ask":["codex","martian"],"question":"q?"}\n```','Codex agrees.'); ck('asks the others','Asking Codex' in r and r.endswith('Codex agrees.') and 'codex thinks so' in told[1][4] and '"ask"' not in r,(r,told))
os.rename(P+'/Old One/.git',B+'/og'); gw.prepare(P+'/Old One'); r=say('look at old one','```json\n{"folder":"Old One"}\n```','It is nice.'); ck('moves into the project you mean',live.cwd==P+'/Old One' and told[1][1]==live.cwd and 'It is nice.' in r and 'folder"' not in r,(r,told))
live=sessions.Live('W:team','team',R+'/talk','ask'); hist=[]; r=say('x','```json\n{"folder":"../../etc"}\n```'); ck('cannot be sent anywhere else',live.cwd==R+'/talk'); r=say('pic','I see.'); ck('pictures reach the lead',told[0][5]); BL['claude']='Claude has used 90%'; r=say('hi','Hello.'); ck('lead at its limit: another one leads',told[0][0]=='codex' and 'Codex leads this time' in r,r)
done()
