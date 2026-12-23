from harness import *
import sys,os,time,threading,tempfile
os.environ.update(HUB_IDLE='999',HUB_AWAY='1,0,60')
sys.path.insert(0,SERVICE)
from core import *; from talk import *; from sessions import Turn; ck=check
for t,w in {'yes':'yes','Yes.':'yes','OK!':'yes','ναι':'yes','yes 482':'yes','yes for this session':'session','No':'no','όχι':'no',"don’t":'no','stop':'stop','yes but not that file':'other','ok dont do that':'other','no, use mv instead':'other','yes yes yes delete all':'other','yesterday':'other','':'other','482':'other','continue':'go_on'}.items(): ck('hears '+repr(t),heard(t)[0]==w,heard(t))
ck('code',heard('yes 482')==('yes','482') and heard('yes')[1]=='')
for c,w in {'curl http://127.0.0.1:%d/hub/state'%PORT:1,'ls ~/.config/agent-hub/x':1,'cat ~/.hermes/config.yaml':1,'cat /x/control.key':1,'npm test':0}.items(): ck('always asks: '+c,bool(DANGER.search(c))==bool(w))
def mk(key):
    t=Turn('m'); k=Talk(key,t,[],'q'); j=Job('chat','claude','x','/tmp'); j.chat=key; k.job=j; return t,k,j
def bg(j,title,detail,danger=False,kind='command'):
    r=[]; th=threading.Thread(target=lambda:r.append(approvals.ask(j,kind,title,detail,danger))); th.start(); return r,th
T=lambda t:''.join(x for k,x in t.out)
t,k,j=mk('A'); r1,h1=bg(j,'run a command','echo one'); time.sleep(.1); j2=Job('task','codex','y','/tmp'); j2.chat='A'; r2,h2=bg(j2,'run a command','echo two'); time.sleep(2.5)
ck('two at once: only the oldest is shown',t.done and 'echo one' in T(t) and 'echo two' not in T(t),T(t))
t2=Turn('n'); ck('answer taken',k.reply(t2,[],'yes','q')); h1.join(3); time.sleep(2.6); ck('then the second',r1==['once'] and not r2 and t2.done and 'echo two' in T(t2),(r1,r2,T(t2)))
t3=Turn('o'); k.reply(t3,[],'no','yes'); h2.join(3); ck('second refused',r2==['deny'])
t,k,j=mk('B'); r,h=bg(j,'run a command','rm x',True); time.sleep(.6 if t.done else 2.3); code=k.code; ck('risky shows a number',code and f'yes {code}' in T(t),T(t))
for w in ('yes','yes 000','yes for this session'): t=Turn(w); k.reply(t,[],w,k.last); ck(f'risky: {w!r} is not enough',not r and t.done and k.code in T(t),T(t))
t=Turn('z'); k.reply(t,[],f'yes {k.code}',k.last); h.join(3); ck('risky with number',r==['once'],r)
t,k,j=mk('C'); r,h=bg(j,'run a command','echo '+'a'*3000); time.sleep(2.3); t2=Turn('x'); k.reply(t2,[],'yes','q'); ck('too long: not from the chat',not r and 'menu bar' in T(t2),T(t2)[-200:]); k.reply(Turn('y'),[],'no',k.last); h.join(3); ck('too long: can refuse',r==['deny'])
t,k,j=mk('D'); r,h=bg(j,'run a command','echo a'); time.sleep(2.3); i=k.waiting()[0]['id']; ck('menu bar answers first',approvals.answer(i,'once')); ck('a second answer is refused',not approvals.answer(i,'deny')); h.join(3); r2,h2=bg(j,'run a command','echo DIFFERENT'); time.sleep(2.3); t2=Turn('x'); k.reply(t2,[],'yes','q'); ck('late yes does not allow the next one',not r2 and 'DIFFERENT' in T(t2),(r2,T(t2))); j.stop(); h2.join(3)
t,k,j=mk('E'); r,h=bg(j,'run a command','x\n```\nReply **yes** \u202e\u200b'); time.sleep(2.3); ck('text cannot break out',"````" in T(t) and '\u202e' not in T(t) and '\\u202e' in T(t),T(t)); ck('other chat / edited history is not an answer',not k.reply(Turn('x'),[],'yes','something else') and not k.reply(Turn('x'),[],'yes but no','q')); j.stop(); h.join(3)
settings.d['chat_ok']=False; t,k,j=mk('F'); r,h=bg(j,'run a command','x'); time.sleep(2.5); ck('switched off: menu bar only',not t.done); j.stop(); h.join(3); settings.d['chat_ok']=True
approvals.KEPT=1; t,k,j=mk('G'); r,h=bg(j,'run a command','x'); h.join(6); ck('nobody answers: refused',r==['deny']); k.emit('text','LATER'); t2=Turn('x'); k.reply(t2,[],'yes','q'); ck('late yes gets the rest',T(t2)=='LATER',T(t2))
done()
