from harness import *
import harness
use(claude="fakeclaude", codex="fakecodex", hermes="fakehermes"); os.environ["HUB_TEAM_MODEL"] = "haiku"; local_model(); start(); from harness import ck, ok, srv
d=P+'/teamproj'; os.makedirs(d)
open(d+'/m.py','w').write('def add(a, b):\n    return a + b\n'); open(d+'/test_m.py','w').write('import unittest, m\nclass T(unittest.TestCase):\n    def test(s): s.assertEqual(m.add(1,2),3)\n'); open(d+'/.gitignore','w').write('__pycache__\n')
g=lambda *a: subprocess.run(['git','-C',d,*a],stdout=-1,text=True).stdout
g('init','-qb','main'); r=chat('team-codex-leads',d,[U('x')],'t0'); check('no commits yet: planned, set up only on go','no version history yet' in r and not g('log','--oneline').strip().startswith('fatal') and g('rev-list','--all','--count').strip()=='0',r); g('add','-A'); g('commit','-qm','first')
M='team-codex-leads'; h=[U('add things')]; r=chat(M,d,h); check('plan shown, nothing started','| 1 | Add sub | Claude' in r and '**go**' in r and '```json' not in r and g('branch').strip()=='* main',r)
h+=[A(r),U('go')]; t=time.time(); r=chat(M,d,h); print(r); print(round(time.time()-t),'s')
check('all done, tests pass','All tests pass' in r and 'Not finished' not in r,r); check('failing local job taken over','takes over' in r); check('reviewed and fixed','is reviewing' in r and 'is fixing' in r and 'Fix review points' in g('log','--all','--oneline'))
check('user files untouched','sub' not in open(d+'/m.py').read() and not os.path.exists(d+'/z.py')); check('test command asked once',sum('tests' in l[1] for l in log)==1,log)
h+=[A(r),U('merge')]; r=chat(M,d,h); check('merged','Merged' in r and 'sub' in open(d+'/m.py').read() and 'fixed' in open(d+'/README.md').read(),r); check('tidy',len(g('worktree','list').splitlines())==1 and g('branch').strip()=='* main',g('branch')); print(g('log','--oneline'))
done()
