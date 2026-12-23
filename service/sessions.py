"""Claude and Codex as 'models' in Hermes: every Hermes chat gets its own Claude Code or Codex session in the chat's project folder."""
import base64, hashlib, subprocess
from core import *
from agents import Gone, make, refresh_codex
import catalog, tools
import gitwork as gw
from talk import Talk

def all_models():
    """What Hermes can pick. The plain names use what is set in the Agent Hub menu; the others are one exact model."""
    here = [a for a in CLOUD if catalog.installed(a)]; out = {a: (a, None) for a in here}; out["team"] = ("team", None); out["compare"] = ("compare", None)
    for a in here:
        for m in catalog.models(a):
            if not m.get("older"): out[m["id"] if m["id"].startswith(("claude", "gpt", "grok-", "gemini-")) and m["id"] not in out else f"{a}-{m['id']}"] = (a, m["id"])
    return out
def listed(group):
    """What one entry in Hermes' picker shows: a provider's exact models, or the ways to use several together."""
    return ["team", "compare"] if group == "together" else [n for n, (a, m) in all_models().items() if a == group and m] or [group]
def described(group):
    """The same with what Hermes wants to know about each model; the installer copies this into Hermes' settings."""
    out = []; every = all_models()
    for n in listed(group):
        a, m = every.get(n, (group, None)); e = [x for x in catalog.levels(a, m) if x in ("low", "medium", "high", "xhigh", "max")] if a in CLOUD else []
        out.append({"id": n, "object": "model", "owned_by": "agent-hub", "context_length": 1000000, "reasoning_efforts": e, "default": bool(m) and any(x["id"] == m and x.get("default") for x in catalog.models(a))})
    return out
def find_model(n):
    old = {"claude-opus": ("claude", "opus"), "claude-sonnet": ("claude", "sonnet"), "claude-haiku": ("claude", "haiku"), "claude-fable": ("claude", "fable"), "team-claude-leads": ("team", "claude"), "team-codex-leads": ("team", "codex"), **{a: (a, None) for a in CLOUD}}
    return all_models().get(n) or old.get(n)

def words(c):
    if isinstance(c, str): return c
    return "\n".join(p.get("text", "") for p in c or [] if isinstance(p, dict) and p.get("type") in ("text", "input_text"))
def pictures(c):
    out = []
    for p in c if isinstance(c, list) else []:
        u = (p.get("image_url") or {}).get("url", "") if isinstance(p, dict) and p.get("type") == "image_url" else ""
        m = re.match(r"data:(image/[\w.+-]+);base64,(.+)", u, re.S)
        if m: out.append((m.group(1), m.group(2)))
    return out

class Live:
    """A session and, while in use, its running program."""
    all, lock = {}, threading.Lock()
    def __init__(s, key, agent, cwd, mode, title=""):
        s.key, s.agent, s.cwd, s.title, s.run, s.busy = key, agent, cwd, title, None, threading.Lock()
        r = db.run("select * from sessions where key=?", key); r = r[0] if r else {}
        s.native, s.seen, s.count, s.mode = r.get("native"), json.loads(r.get("seen") or "[]"), r.get("count") or 0, r.get("mode") or mode
        s.extra = json.loads(r.get("extra") or "{}")
        if r: s.cwd, s.title = r["cwd"], r["title"] or title
    @classmethod
    def of(cls, key, agent, cwd, mode, title=""):
        with cls.lock:
            if key not in cls.all: cls.all[key] = cls(key, agent, cwd, mode, title)
            return cls.all[key]
    def save(s):
        db.run("insert or replace into sessions(key,agent,cwd,native,seen,count,mode,title,updated,extra) values(?,?,?,?,?,?,?,?,?,?)",
               s.key, s.agent, s.cwd, s.native, json.dumps(s.seen), s.count, s.mode, s.title, time.time(), json.dumps(s.extra)); bump()
    def turn(s, job, text, images, emit, model=None, effort=None, past=""):
        a = s.run; plan = s.mode == "plan"; moved = s.agent == "grok" and s.native and s.extra.get("plan", plan) != plan   # Grok keeps its read-only lock for a session's whole life
        new = make(s.agent, s.cwd, None if moved else s.native, s.mode, "solo", model, effort); new.moved = bool(moved); s.extra["plan"] = plan
        if a and a.setup() != new.setup(): grants, _ = a.grants, a.close(); a = None
        else: grants = a.grants if a else set()
        if a is None: a = s.run = new; a.grants = grants; a.story = [past] if past else []
        try: a.run(job, text, images, emit)
        except (Gone, Cancelled): 
            if not a.alive(): a.close()
            raise
        finally: s.native = a.native or s.native; s.mode = a.mode; a.used = time.time()
        if job.kind != "team" and DIFF: job.files = changed_files(s.cwd, job.files)
    def close(s):
        if s.run: s.run.close()
DIFF = True

def changed_files(cwd, files): return [os.path.relpath(os.path.join(cwd, f), cwd) for f in files]

def sweep():
    for l in list(Live.all.values()):
        if l.run and l.run.alive() and time.time() - l.run.used > 300 and l.busy.acquire(False):
            try: l.close(); log("closed idle", l.agent, l.cwd)
            finally: l.busy.release()

class Turn:
    """Output of one request. Kept a minute so a reconnecting Hermes gets the same answer instead of a second run."""
    all, lock = {}, threading.Lock()
    def __init__(s, mark): s.mark, s.cv, s.out, s.done, s.error, s.ended, s.readers, s.job = mark, threading.Condition(), [], False, None, 0, 0, None
    def emit(s, kind, text):
        with s.cv: s.out.append((kind, text)); s.cv.notify_all()
    def finish(s, error=None):
        with s.cv: s.done, s.error, s.ended = True, error, time.time(); s.cv.notify_all()
    def read(s):
        """Yields (kind, text), or ('wait','') every 1.5 quiet seconds."""
        i = 0
        while True:
            with s.cv:
                if i >= len(s.out) and not s.done: s.cv.wait(1.5)
                new, done = s.out[i:], s.done
            i += len(new); yield from new
            if done and i >= len(s.out): return
            if not new: yield ("wait", "")
    def join(s):
        with s.cv: s.readers += 1
    def leave(s):
        with s.cv: s.readers -= 1
        def later():
            if s.readers <= 0 and not s.done and s.job: log("Hermes stopped the turn"); s.job.stop()
        threading.Timer(4, later).start()

def same(a, b): a, b = a.strip()[:1500], b.strip()[:1500]; return a == b or (a and b and (a.startswith(b) or b.startswith(a)))
def transcript(ms, limit=12000, each=3000):
    t = "\n\n".join(f"[{m['role']}] {words(m.get('content'))[:each]}" for m in ms if words(m.get("content")).strip() and m["role"] in ("user", "assistant"))
    return ("..." + t[-limit:]) if len(t) > limit else t

def news(live, ms):
    """The text to send: the new message, plus what happened in the chat while this agent was not the one answering."""
    last = words(ms[-1].get("content")).strip(); past = ms[:-1]; users = [words(m.get("content")) for m in past if m["role"] == "user"]
    if not live.seen: missed, why = past, "Earlier in this chat (with another assistant)"
    elif len(users) < len(live.seen) or not all(same(a, b) for a, b in zip(live.seen, users)):
        missed, why = past, "The user went back and changed an earlier message. Forget what came after it. The chat is now"
    else:
        missed = past[live.count:]
        if missed and missed[0]["role"] == "assistant": missed = missed[1:]
        why = "Since your last answer, this happened in the chat with another assistant"
    t = transcript(missed)
    return f"<context>\n{why}:\n\n{t}\n</context>\n\n{last}" if t else last

def remember(live, ms):
    live.seen = [words(m.get("content"))[:1500] for m in ms if m["role"] == "user"]; live.count = len(ms)

flat = lambda t: " ".join(str(t).split())
def told(talk): return flat("".join(x for k, x in talk.turn.out if k == "text"))[-200:]
def chat_key(session, agent, ms):
    """Which hub session a request belongs to. Hermes' desktop app gives a chat another id after its first message (and sometimes later),
    so an unknown id is matched by what was said: the same earlier messages, and the same last answer."""
    key = f"{session or hashlib.sha256(words(ms[0].get('content')).encode()).hexdigest()[:24]}:{agent}"
    r = db.run("select same_as from aliases where key=?", key)
    if r: return r[0]["same_as"]
    t = Talk.all.get(key)
    if key in Live.all or (t and not t.over) or db.run("select 1 from sessions where key=?", key): return key
    users = [flat(words(m.get("content"))[:1500]) for m in ms if m["role"] == "user"][:-1];   # cut first, as remember() does
    answers = [flat(words(m.get("content"))) for m in ms if m["role"] == "assistant"]
    if not users: return key
    found = None
    for t in reversed(list(Talk.all.values())):   # still working, or waiting for an answer
        if t.over and not t.parked or t.mute or t.key.rsplit(":", 1)[-1] != agent: continue
        if [flat(words(m.get("content"))[:1500]) for m in t.ms if m["role"] == "user"] != users: continue
        if told(t) in answers[-1] if t.parked and answers else not t.parked and len("".join(users)) >= 40: found = t.key; break
    best = 0
    for r in [] if found else db.run("select key,seen,extra from sessions where key like ? order by updated desc limit 300", "%:" + agent):
        if r["key"].rsplit(":", 1)[-1] != agent or r["key"].startswith("ask:"): continue
        seen = [flat(x) for x in json.loads(r["seen"] or "[]")]; said = json.loads(r["extra"] or "{}").get("said") or ""
        if len(seen) > best and seen == users[:len(seen)] and ((said and any(said in a for a in answers)) or len("".join(seen)) >= 40): found, best = r["key"], len(seen)
    if not found: return key
    log("same chat, new id", key, "->", found); db.run("insert or replace into aliases values(?,?)", key, found); return found

NO_FOLDER = ("Which project should I work in? Open one in Hermes (Projects), or start your message with its folder, for example:\n\n`/Users/you/Projects/mysite` fix the login page\n\n"
             "To make a new one, write `new folder: ~/Projects/name` first.")
def pick_folder(system, text):
    m = re.search(r"new folder:\s*[`'\"]?(~?/[^\n`'\"]+?)[`'\"]?\s*(?:\n|$|,)", text, re.I)
    if m:
        f = os.path.realpath(os.path.expanduser(m.group(1).strip()))
        if f.startswith(HOME + "/") and os.path.isdir(os.path.dirname(f)) and not any(p.startswith(".") for p in f[len(HOME) + 1:].split("/")):
            os.makedirs(f, exist_ok=True)
            if usable(f): return f
    m = re.search(r"Current working directory: (.+)", system)
    f = m.group(1).strip() if m else ""
    here, named = os.path.realpath(f) if f and usable(f) else None, find_folder(text)
    if here and (not named or (named + "/").startswith(here + "/")): return here   # a file inside the open project is not another project
    return project_of(named) if named else None

def chat(body, session):
    """Start (or rejoin) the turn for a Hermes request. Returns a Turn."""
    agent, model = find_model(body["model"]); ms = [m for m in body.get("messages") or [] if m.get("role") != "system"]
    system = "\n".join(words(m.get("content")) for m in body.get("messages") or [] if m.get("role") in ("system", "developer"))
    ms = [m for m in ms if m.get("role") != "developer"]; text = words(ms[-1].get("content")) if ms else ""
    quick = Turn("")
    if not text.strip() and not (ms and pictures(ms[-1].get("content"))): quick.emit("text", "The message was empty."); quick.finish(); return quick
    if text.startswith("Review the conversation above and"): quick.emit("text", "Nothing to save."); quick.finish(); return quick  # Hermes' own housekeeping: not worth subscription tokens
    if agent == "team": model = model or settings["lead"]
    lead = agent if agent != "team" else model
    if agent == "compare": lead = "claude"   # only for the settings below; nobody leads here
    elif not settings[lead + "_on"]: quick.emit("text", f"{NAMES[lead]} is switched off. Turn it on in the Agent Hub menu, or pick another model here."); quick.finish(); return quick
    if agent != "compare" and not catalog.installed(lead): quick.emit("text", f"{catalog.why_not(lead)}. The guide (Agent Hub menu, Open, Guide) shows how to add it."); quick.finish(); return quick
    key = chat_key(session, agent, ms)
    mark = hashlib.sha256(json.dumps([body["model"], [(m["role"], words(m.get("content"))) for m in ms]]).encode()).hexdigest()
    before = [words(m.get("content")) for m in ms if m["role"] == "user"][:-1]
    with Turn.lock, Talk.lock:
        old, talk = Turn.all.get(key), Talk.all.get(key)
        if old and old.mark == mark and talk and talk.turn is old and talk.parked: return old   # Hermes asks again for the reply that holds the question
        if old and old.mark == mark and (not old.done or (time.time() - old.ended < 60 and not old.error and not (old.job and old.job.cancel.is_set()))): return old
        t = Turn.all[key] = Turn(mark)
        if talk and (talk.parked or not talk.over):
            if talk.reply(t, ms, text, before[-1] if before else ""):
                if talk.over: live = Live.all[key]; remember(live, ms); live.save()
                return t
            rest = "".join(x for k, x in talk.buf if k == "text") if talk.parked else ""
            talk.drop()
            if not talk.over and talk.job: talk.job.stop()
            if rest.strip(): t.emit("text", rest.strip() + "\n\n---\n\n")
        talk = Talk(key, t, ms, text)
    known = Live.all.get(key) or db.run("select cwd from sessions where key=?", key)
    cwd = (known.cwd if isinstance(known, Live) else known[0]["cwd"]) if known else pick_folder(system, text)
    if known and agent != "compare":   # naming another folder counts until this chat has started real work
        r = db.run("select native,extra from sessions where key=?", key); l = Live.all.get(key)
        lost = agent == "team" and cwd == DESK   # only talking so far: a folder named anywhere in the message counts
        x = l.extra if l else json.loads(r[0]["extra"] or "{}") if r else {}
        begun = x.get("copy") or x.get("phase") == "ready" if agent == "team" else l.native if l else r and r[0]["native"]   # the team: talking or a plan that has not started binds nothing
        there = None if begun or not (lost or re.match(r"\s*(new folder:|[`'\"]?~?/)", text, re.I)) else pick_folder("", text)
        if there and there != cwd and not (lost and (gw.shelf(there) or there == os.path.realpath(PROJECTS))):
            cwd = there
            if l: l.cwd = cwd
            db.run("update sessions set cwd=? where key=?", cwd, key)
    if agent == "compare":   # a plain question needs no project
        none = STATE + "/empty"; os.makedirs(none, exist_ok=True)
        if not cwd or not os.path.isdir(cwd) or cwd == none:
            cwd = pick_folder(system, text) or none
            if isinstance(known, Live): known.cwd = cwd
            elif known: db.run("update sessions set cwd=? where key=?", cwd, key)
    if agent == "team" and (not cwd or not os.path.isdir(cwd) or (not known and (gw.shelf(cwd) or cwd == os.path.realpath(PROJECTS)))):   # talk first; a project can come later
        os.makedirs(DESK, exist_ok=True); cwd = DESK; l = Live.all.get(key)
        if l: l.cwd = cwd
        if known: db.run("update sessions set cwd=? where key=?", cwd, key)
    if not cwd or not os.path.isdir(cwd): talk.emit("text", NO_FOLDER); talk.finish(); return t
    live = Live.of(key, agent, cwd, settings[lead + "_mode"], text[:80])
    effort = body.get("reasoning_effort") if model and agent != "team" else None   # one exact model: Hermes' own effort button counts
    if effort not in EFFORTS: effort = None
    def work():
        with live.busy:
            job = t.job = Job(agent if agent in ("team", "compare") else "chat", lead if agent == "team" else agent, text, live.cwd); error = None
            job.session = job.chat = key; talk.job = job; emit = talk.emit
            if talk.mute: job.stop()
            try:
                if agent == "team":
                    import team; team.turn(live, job, model, news(live, ms), text.strip(), emit, transcript(ms[:-1], 60000, 12000), pictures(ms[-1].get("content")))
                elif agent == "compare":
                    import compare; compare.turn(live, job, transcript(ms[:-1], 20000), text.strip(), pictures(ms[-1].get("content")), emit)
                else: live.turn(job, news(live, ms), pictures(ms[-1].get("content")), emit, model, effort, transcript(ms[:-1], 40000))
                remember(live, talk.ms); live.extra["said"] = told(talk); live.save(); job.end("done")
                if job.files and agent not in ("team", "compare"): tools.project_log(job, f"{catalog.name(agent, live.run.model or '')}: {job.title} ({', '.join(job.files[:6])})")
            except Cancelled: remember(live, talk.ms); live.extra["said"] = told(talk); live.save(); job.end("stopped"); emit("text", "\n\n*Stopped.*")
            except (Gone, OSError, ValueError) as e: error = str(e); log(agent, "failed", error); job.end("failed", error); emit("text", f"\n\n**{NAMES[agent if agent == 'compare' else lead]} could not finish:** {error}")
            except Exception as e: error = repr(e); log(agent, "error", error); job.end("failed", error); emit("text", f"\n\n**Something went wrong in the hub:** {error}")
            finally: talk.finish(error)
    threading.Thread(target=work, daemon=True).start(); return t

# ---- handoffs: ask-claude / ask-codex
class Ask:
    all, lock = {}, threading.Lock()
    def __init__(s, agent, folder, brief): s.id, s.agent, s.folder, s.brief, s.done, s.ok, s.text, s.at = uuid.uuid4().hex[:8], agent, folder, brief, threading.Event(), False, "", time.time()
def ask(agent, folder, brief):
    folder = os.path.realpath(folder)
    if not usable(folder): return None, f"{folder} is not a project folder"
    with Ask.lock:
        for a in Ask.all.values():
            if (a.agent, a.folder, a.brief) == (agent, folder, brief) and not a.done.is_set(): return a, ""
    if agent == "codex": refresh_codex(120)
    catalog.recheck(agent)
    why = limits.blocked(agent)
    if why: return None, why + "."
    a = Ask(agent, folder, brief)
    with Ask.lock: Ask.all[a.id] = a; [Ask.all.pop(k) for k, v in list(Ask.all.items()) if v.done.is_set() and time.time() - v.at > 7200]
    def work():
        m = re.search(r"The user's own words: (.+)", brief); job = Job("handoff", agent, m.group(1) if m else brief, folder); live = Live("ask:" + a.id, agent, folder, settings["handoff_mode"], job.title); out = []
        try: live.turn(job, brief, [], lambda k, t: out.append(t) if k == "text" else None, None, settings["handoff_effort"]); a.ok = True; job.end("done")
        except Cancelled: out.append("\nThe user stopped this job."); job.end("stopped")
        except Exception as e: out.append("\n" + str(e)); job.end("failed", e)
        finally: live.close(); a.text = "".join(out).strip(); a.at = time.time(); a.done.set()
    threading.Thread(target=work, daemon=True).start(); return a, ""
