"""Approvals answered in the Hermes chat: nobody is at the Mac, so the question comes as a chat message. Also: Hermes may change a chat's id."""
from harness import *
import harness, re, sqlite3
os.environ.update(HUB_IDLE="999", HUB_AWAY="60,1,120"); harness.policy = lambda a: None   # nobody touches the menu bar
use(codex="fakecodex"); d = project("chat"); start(); from harness import ck, ok, srv
code = lambda r: (re.search(r"yes (\d{3})", str(r)) or [0, ""])[1]
q = [U("Change the file")]; r = chat("codex", d, q); check("question comes into the chat", "Reply **yes**" in r and "m.py" in r and "file accept" not in r, r); check("job still waits", [j["status"] for j in st()["jobs"]] == ["waiting"])
q += [A(r), U("yes")]; r = chat("codex", d, q, "new-id"); check("yes, under a new chat id: goes on to the next question", "npm test" in r and "Reply **yes**" in r, r)
q += [A(r), U("yes")]; r = chat("codex", d, q, "third-id"); check("second yes: finished", "file accept, command accept" in r, r); r2 = chat("codex", d, q, "third-id"); check("same yes sent twice: same answer", r2 == r and not st()["jobs"], r2)
count = lambda: sqlite3.connect(ST + "/hub.db").execute("select count(*) from sessions").fetchone()[0]; check("still one session", count() == 1, count())
q += [A(r), U("DELETE it")]; r = chat("codex", d, q, "third-id"); c = code(r); check("delete asks with a number", c, r)
q += [A(r), U("yes")]; r = chat("codex", d, q, "third-id"); check("plain yes does not delete", code(r) and "file accept" not in r, r)
q += [A(r), U("no")]; r = chat("codex", d, q, "third-id"); check("no: refused, next question comes", "npm test" in r and not code(r), r)
q += [A(r), U("Never mind, tell me something else")]; r = chat("codex", d, q, "third-id"); check("another message stops it and allows nothing", "command accept" not in r, r)
j = [x for x in st()["jobs"]]; [req("POST", "/hub/stop", {"job": x["id"]}, ok) for x in j]; time.sleep(1)
q2 = [U("DELETE this one")]; r = chat("codex", d, q2, "z"); q2 += [A(r), U("yes " + code(r))]; r = chat("codex", d, q2, "z"); check("the number allows it", "npm test" in r, r); q2 += [A(r), U("yes")]; r = chat("codex", d, q2, "z"); check("and it is done", "file accept, command accept" in r, r); check("another chat stays apart", count() == 2, count())
[req("POST", "/hub/stop", {"job": x["id"]}, ok) for x in st()["jobs"]]
r = chat("codex", "/x", [U("hello"), A("hey"), U("yes")], "stranger"); check("an unrelated yes finds nothing", "Which project" in r, r); done()
