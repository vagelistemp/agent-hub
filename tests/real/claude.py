#!/usr/bin/python3 -B
"""Optional: the same hub with YOUR signed-in Claude Code (Haiku, a few short messages of your subscription). Run it yourself: tests/real/claude.py"""
import os, sys; home = os.path.expanduser("~"); sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import *
import harness, shutil as sh
prog = sh.which("claude", path=os.environ["PATH"] + ":" + home + "/.local/bin:/opt/homebrew/bin"); assert prog, "Claude Code is not installed"
os.environ.update(HOME=home, HUB_CLAUDE=prog); d = project("claude"); start(); from harness import ck, ok, srv; M = "claude-haiku"
q = "Fix add() in m.py so it adds, using the Edit tool. Then run exactly: python3 -c \"import m; print(m.add(2,3))\" . Then stop. Remember the code word PLUM."
r = chat(M, d, [U(q)]); check("edit asked and applied", "a + b" in open(d + "/m.py").read() and any(l[0] == "edit" for l in log), (r, log)); check("command asked", any(l[0] == "command" for l in log), log)
h = [U(q), A(r), U("Run exactly: rm m.py")]; harness.policy = lambda a: "deny"; log.clear(); r2 = chat(M, d, h); check("delete refused, file kept", os.path.exists(d + "/m.py") and log and log[0][3], (r2, log))
subprocess.run(["pkill", "-TERM", "-P", str(srv.pid)]); time.sleep(1); h += [A(r2), U("Without tools: what was the code word? One line.")]; r = chat(M, d, h); check("resumes after its program ended", "PLUM" in r, r)
req("POST", "/hub/settings", {"claude_mode": "plan"}, ok); log.clear(); r = chat(M, d, [U("Create x.txt with the Write tool right now, no planning.")], "s2"); check("read-only mode writes nothing", not os.path.exists(d + "/x.txt"), (r, log)); done()
