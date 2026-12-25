"""Chats in Claude Code, Codex and Hermes become notes: only real ones, only once, without keys, and never over your own changes."""
import sqlite3
from harness import *
sys.path.insert(0, SERVICE); c = json.load(open(T + "/config.json")); c["notes"]["leave_out"] = ["Private"]; json.dump(c, open(T + "/config.json", "w"))
import journal, tools; from core import settings; Q = journal.PROJECTS = tools.PROJECTS = "/Users/someone/Projects"
L = V + "/Agent-Hub/logs"; now = time.time(); iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t)); W = "/Users/someone/Projects/garden"; ids = iter(range(999))
def add(path, *ds, end="\n"): os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "a").write("".join(json.dumps(d) + "\n" for d in ds)[:-1] + end)
def cl(kind, text, t=now, **k): return dict({"type": kind, "uuid": f"u{next(ids)}", "timestamp": iso(t), "cwd": W, "entrypoint": "claude-desktop", "message": {"role": kind, "content": text if kind == "user" else [{"type": "text", "text": text}], **({"stop_reason": k.pop("stop", "end_turn")} if kind == "assistant" else {})}}, **k)
def names(d="Chats"): return sorted(os.listdir(f"{L}/{d}")) if os.path.isdir(f"{L}/{d}") else []
def note(part, d="Chats"): return "".join(open(f"{L}/{d}/{n}").read() for n in names(d) if part in n)
F = H + "/.claude/projects/a/one.jsonl"; day = time.strftime("%Y-%m-%d", time.localtime(now))
add(F, cl("user", "Plant the roses"), cl("assistant", "Looking first", stop="tool_use"), cl("user", [{"type": "tool_result", "content": "TOOL OUTPUT"}]), cl("user", "SUMMARY", isCompactSummary=True), cl("assistant", "# Done\nRoses are in. Key AIza" + "x" * 35 + " and password: hunter22x"), {"type": "custom-title", "customTitle": "Rose bed: part 1/2"})
add(H + "/.claude/projects/a/hub.jsonl", cl("user", "HUB JOB", entrypoint="sdk-cli"), cl("assistant", "x", entrypoint="sdk-cli")); add(H + "/.claude/projects/a/tmp.jsonl", cl("user", "TEMP", cwd="/private/tmp/x"), cl("assistant", "x", cwd="/private/tmp/x"))
add(H + "/.claude/projects/a/old.jsonl", cl("user", "OLD", now - 40 * 86400), cl("assistant", "x", now - 40 * 86400))
i = "01a28166-e0c0-7460-b66d-857b702474f4"; X = H + f"/.codex/sessions/2026/12/25/rollout-2026-12-25T00-00-00-{i}.jsonl"
def cx(q, a, n): return [{"type": "event_msg", "timestamp": iso(now), "payload": {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": q}]}}}, {"type": "event_msg", "timestamp": iso(now), "payload": {"type": "task_complete", "turn_id": n, "last_agent_message": a}}]
meta = lambda **k: {"type": "session_meta", "payload": dict({"cwd": W, "originator": "Codex Desktop", "thread_source": "user", "source": "vscode"}, **k)}
add(X, meta(), *cx("Build a shed", "Shed built", "t1")); add(H + "/.codex/session_index.jsonl", {"id": i, "thread_name": "Garden shed"}); add(X.replace("e0c0", "e0c1"), meta(thread_source="guardian_review", source={"subagent": {}}), *cx("CHECK", "x", "t2")); add(X.replace("e0c0", "e0c2"), meta(originator="ai-hub"), *cx("HUBCODEX", "x", "t3"))
os.makedirs(H + "/.hermes"); q = sqlite3.connect(H + "/.hermes/state.db"); q.executescript("create table sessions(id text,source text,model text,cwd text,title text,parent_session_id text);create table messages(id integer primary key,session_id text,role text,content text,finish_reason text,timestamp real);")
for s_, src, m in (("h1", "local", "tiny"), ("h2", "local", "tiny-private"), ("h3", "oneshot", "tiny")):
    q.execute("insert into sessions values(?,?,?,?,?,null)", (s_, src, m, W, "Water " + s_)); q.executemany("insert into messages(session_id,role,content,finish_reason,timestamp) values(?,?,?,?,?)", [(s_, "user", "When to water " + s_, None, now), (s_, "assistant", "", "tool_calls", now), (s_, "assistant", "At dusk " + s_, "stop", now)])
q.commit(); journal.update(0); check("nothing is written until it is switched on", not names()); settings.d["journal"] = True; journal.update(0)
check("one note per real chat", names() == [f"{day} Garden shed.md", f"{day} Rose bed part 1 2.md", f"{day} Water h1.md"], names())
r = note("Rose"); check("question and final answer, no steps", "> Plant the roses" in r and "Roses are in." in r and "TOOL OUTPUT" not in r and "SUMMARY" not in r, r); check("keys and passwords are removed", "AIza" not in r and "hunter22x" not in r and r.count("removed]") == 2, r)
check("the project is named", 'project: "garden"' in r and "tool: Claude Code" in r); check("Codex too", "Shed built" in note("shed") and "tool: Codex" in note("shed")); d = note(day, "Days"); check("the day links to them", d.count("[[") == 3 and f"[[{day} Garden shed#{day}|Garden shed]] · garden · Build a shed" in d, d)
check("and so does the page of the project", note("garden", "Projects").count("[[") == 3, note("garden", "Projects"))
bad = ["admin / Rose@1234.", "with `Tulip#99abc!`", 'password: "abcdefgh"', "Password `{4tR0#9xk`", "the password {4tR0#9xk now", "ο κωδικός είναι «λουλουδι»", "token = abcdef123456"]; good = ["mail Bob1@example.com", "see File.jsx#L123 and react@18", "Foo.java:120", "the password field", "17 tokens/s"]
check("other forms of passwords", all("removed]" in journal.clean(x, 500) for x in bad), [journal.clean(x, 500) for x in bad]); check("ordinary text stays", all(journal.clean(x, 500) == x for x in good), [journal.clean(x, 500) for x in good])
check("a folder inside a project belongs to it", journal.place(Q + "/garden/app/src") == "garden" == tools.project_name(Q + "/garden/app") and journal.place("C:\\x\\garden") == "garden")
before = {n: note(n) for n in names()}; journal.update(0); check("nothing twice", before == {n: note(n) for n in names()})
p = f"{L}/Chats/{names()[1]}"; open(p, "a").write("\nMY OWN WORDS\n"); add(F, cl("user", "And tulips?")); add(F, cl("assistant", "In October"), end=""); journal.update(0); check("a line still being written waits", "October" not in note("Rose")); open(F, "a").write("\n"); journal.update(0)
r = note("Rose"); check("a chat goes on in its note, after your own words", r.index("MY OWN WORDS") < r.index("> And tulips?") < r.index("In October"), r)
shutil.copy(F, F.replace("one", "copy")); n_ = names(); journal.update(0); check("a copied chat adds nothing", names() == n_)
os.remove(p); add(F, cl("user", "Lilies?"), cl("assistant", "In spring")); journal.update(0); r = note("Lilies") or note("Rose"); check("a deleted note does not come back; new messages start another", "In spring" in r and "Plant the roses" not in r, r)
q.executemany("insert into messages(session_id,role,content,finish_reason,timestamp) values('h1',?,?,?,?)", [("user", "And in winter?", None, now), ("assistant", "Rarely", "stop", now)]); q.commit(); journal.update(0); check("Hermes chats go on too", note("Water").count("Rarely") == 1 and note("Water").count("At dusk") == 1)
def ago(days): return time.time() - days * 86400
G = H + "/.claude/projects/b/long.jsonl"; k = {"cwd": Q + "/pond/app"}; add(G, *[x for d_ in (70, 35, 1) for x in (cl("user", "start", ago(d_), **k), cl("assistant", "ok", ago(d_), **k), cl("user", f"Dig the pond a bit deeper, part {d_}", ago(d_), **k), cl("assistant", f"Dug {d_}", ago(d_), **k))], {"type": "custom-title", "customTitle": "Pond"})
journal.catch_up("pond"); x = [n for n in names() if "Pond" in n]; pg = note("pond", "Projects"); check("the older history of a project, a note per month", len(x) == 3 and f"Earlier: [[{x[0][:-3]}]]" in open(f"{L}/Chats/{x[1]}").read(), x)
check("its page says what was asked, not just start", pg.count("Dig the pond") == 3 and "· start" not in pg, pg); journal.update(0); check("nothing twice after that", note("Pond").count("Dug 35") == 1)
all_ = "".join(note(x, y) for x, y in (("", "Chats"), ("", "Days"))); check("jobs, scripts, checks, old and private chats are left out", not any(x in all_ for x in ("HUB JOB", "TEMP", "OLD", "CHECK", "HUBCODEX", "h2", "h3")))
check("the agents' note tools do not show them", "Roses" not in tools.search("roses tulips lilies") and tools.read(f"Agent-Hub/logs/Chats/{names()[0]}") is None)
done()
