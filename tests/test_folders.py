from harness import *
import harness
use(claude="fakeclaude", codex="fakecodex", hermes="fakehermes"); D = P
for n_, g_ in (("full", 0), ("other", 1), ("holds/a/f", 1)): project(n_, {"mine.txt": "keep\n"}, g_)
os.makedirs(D + "/started"); start(); from harness import ck, ok, srv
g=lambda d:subprocess.run(['git','-C',d,'log','--oneline'],capture_output=True,text=True).stdout.count('\n')
q=[U(f'`{D}/full` make a PDF')]; r=chat('team-codex-leads','/x',q); check('folder with files: planned, untouched until go','no version history yet' in r and not os.path.exists(D+'/full/.git'),r)
q+=[A(r),U(f'`{D}/started` try here')]; r=chat('team-codex-leads','/x',q); check('switches to another folder after talking',D+'/started' in r or 'cwd' in r or st()['sessions'][0]['cwd'].endswith('/started'),(r,st()['sessions'][:2]))
q=[U(f'`{D}/holds/a/f` hm')]; q=[U('hello')]; r=chat('team-codex-leads',D+'/holds/a',q,'s7'); q+=[A(r),U(f'new folder: {P}/hubtest-new\nmake it here')]; r=chat('team-codex-leads',D+'/holds/a',q,'s7'); check('new folder after a refused one','| 1 |' in r and st()['sessions'][0]['cwd'].endswith('hubtest-new'),(r,st()['sessions'][:2]))
q+=[A(r),U('go')]; r=chat('team-codex-leads',D+'/holds/a',q,'s7'); N=P+'/hubtest-new'; check('work lands there',os.path.exists(N+'/z.py') or N in r,r)
import sqlite3; con=sqlite3.connect(ST+'/hub.db'); print('   ',con.execute("select cwd,json_extract(extra,'$.phase') from sessions where key like 's7%'").fetchall())
con.execute("update sessions set extra=json_set(extra,'$.phase','ready') where key like 's7%'"); con.commit()
q=[U('hello')]; r=chat('team-codex-leads',D+'/full',q,'s8'); q+=[A(r),U('go')]; r=chat('team-codex-leads',D+'/full',q,'s8'); q+=[A(r),U(f'`{D}/other` look here')]; chat('team-codex-leads',D+'/full',q,'s8'); check('unmerged work keeps its folder','**merge**' in r and st()['sessions'][0]['cwd'].endswith('/full'),(r,st()['sessions'][:2]))
q=[U('no folder at all')]; r=chat('team-codex-leads','/x',q,'s9'); check('no folder: still works','new project folder' in r,r)
q=[U(f'`{D}/other` say hi')]; r=chat('codex','/x',q,'s2'); q+=[A(r),U(f'`{D}/full` say hi again')]; chat('codex','/x',q,'s2'); import sqlite3; c=sqlite3.connect(ST+'/hub.db').execute("select cwd from sessions where key like 's2%'").fetchall(); check('a chat that started work keeps its folder',c[0][0].endswith('/other'),c); check('files untouched',open(D+'/full/mine.txt').read()=='keep\n'); done()
