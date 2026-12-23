"""Teamwork: one lead plans, every provider switched on for teams does parts in its own copy of the project, another one reviews.
The hub runs the steps itself, so nothing depends on a small model passing messages on. The user's own files change only on 'merge'."""
import subprocess
import gitwork as gw
from core import *
import agents, catalog, models, tools
from agents import Gone, make, refresh_codex

_OK = r"(?:yes|yep|yeah|ok|okay|sure|go|start|go ahead|go for it|do it|start it|sounds good|looks good|perfect|great|approved?|please|thanks|ναι|οκ)"
GO = re.compile(rf"^\W*{_OK}(?:[\s,.!]+(?:and\s+)?{_OK})*\W*$", re.I)   # only a whole, clear yes; "ok but shorter" is a change
MERGE = re.compile(r"^\W*(merge|merge it|yes,? merge|finish|ship it)\W*$", re.I)
PROMPT = "Reply **go** to start, or tell me what to change."
START = re.compile(r"^\W*(go|start|start it|start the plan)\W*$", re.I)   # clear enough even when the plan is not the last thing shown
PLAN = """You lead a small team and talk with the user in a chat. {place}
Read only: change nothing yourself.

First decide what the user wants now.

A) To talk: a question, an idea, thinking something through, comparing options, feedback. Then simply answer well, in the chat, like a good colleague. No tasks and no JSON. This is the normal case until the user wants something made or changed. When the discussion has become concrete, you may offer to make a plan.
{others}
B) Something made or changed: code, but just as well a text, a study, a report, a guide. Then split it into 1 to 6 tasks. Workers you can use, and what each is good at:
{who}
Give each task to the worker that suits it best; you do not have to use them all. "local", if listed, gets only trivial, fully specified work in one or two files.
Prefer few tasks. Every task must create or change at least one file in the project; research and texts go into a file too (for example a .md file). Tasks that can run at the same time must not touch the same files; use "after" when one needs another's result. Each brief must stand alone: exact files, names, content or behaviour and how to check it, because the worker sees nothing else, also not this chat. Put what was decided in the discussion into the briefs.
First explain the plan to the user in a few plain sentences. If something essential is unclear, ask instead and give no JSON. Never present a plan without the JSON block, and do not ask for approval: the app does that.
End with exactly one block:
```json
{{"name": "short-name", "test": "command that runs the project's tests, or empty", "tasks": [{{"id": "1", "title": "...", "who": "{names}", "files": ["..."], "after": [], "brief": "..."}}]}}
```
"""
OTHERS = """The others can be heard too. Only when the user asks for the team's opinions, or when a hard choice would clearly gain from them, reply with nothing but this block; you then get their answers and write the final reply:
```json
{{"ask": ["{names}"], "question": "the complete question with everything they need to know"}}
```
"""
HERE = "The project is the folder you are in."
NOWHERE = """There is no project folder yet, and the folder you are in is empty; that is fine. If the user wants something made, a new project folder is created automatically, so never ask for one.{old}"""
OLD = """ Only if the user clearly means one of these existing projects, reply with nothing but this block, and you will be placed in it: ```json
{{"folder": "exact name"}}
```
Existing projects: {names}."""
WORK = "You are {me}, one worker in a team, in your own copy of the project ({cwd}). Do only this task, completely, and do not commit; that is done for you. Keep to the files named unless another is truly needed. End with one or two sentences on what you did. Wherever your work names its author, write {me}, even if the text below names another model for this task; never sign as somebody else.{stead}{before}\n\nTask: {title}\nFiles: {files}\n\n{brief}"

def block(text):
    for b in reversed(re.findall(r"```(?:json)?\s*\n(\{.*?\})\s*```", text, re.S)):
        try: return json.loads(b)
        except ValueError: pass
def clean(p, crew, lead):
    ts, ids = [], set()
    for t in (p.get("tasks") or [])[:8]:
        if not isinstance(t, dict) or not t.get("brief"): continue
        i = str(t.get("id") or len(ts) + 1)
        if i in ids: continue
        who = t.get("who") if t.get("who") in crew else lead
        ts.append({"id": i, "title": str(t.get("title") or t["brief"])[:90], "who": who, "files": [str(f) for f in t.get("files") or []][:20], "after": [str(a) for a in t.get("after") or []], "brief": str(t["brief"])}); ids.add(i)
    seen = set()
    for t in ts: t["after"] = [a for a in t["after"] if a in seen]; seen.add(t["id"])  # only earlier tasks, so there is never a circle
    return {"name": gw.slug(p.get("name") or "team"), "test": str(p.get("test") or "").strip()[:300], "tasks": ts}
def free(who): return who == "local" or not limits.blocked(who)
def crew(lead):
    """Who takes part: switched on for teams and usable right now."""
    return [a for a in CLOUD + ("local",) if settings.pick(a, "team")["use"] and (bool(models.chat_models()) if a == "local" else free(a))]
def reviewer(lead):
    """Somebody other than the lead, if there is one."""
    return next((a for a in (settings["reviewer"], "codex", "claude", "gemini", "grok") if a and a != lead and free(a) and settings.pick(a, "team")["use"]), lead if free(lead) else None)

def use(who, cwd, mode, text, job, emit, grants=None, effort=None):
    """One worker run. Returns its text."""
    out = []
    if who == "local":
        if not models.chat_models(): raise Gone("no big local model is set up")
        say = "Do this task in the folder " + cwd + ". Use full file paths inside it.\n\n" + text
        p = subprocess.Popen([agents.PROGRAM["hermes"], "-z", say, "-m", models.chat_models()[0], "--provider", "this-mac", "--in", cwd], cwd=cwd, env=agents.child_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
        stop = lambda: p.poll() is None and os.killpg(p.pid, 15); job.on_cancel.append(stop)
        try: o = p.communicate(timeout=1800)[0]
        except subprocess.TimeoutExpired: stop(); raise Gone(NAMES["local"] + " took longer than 30 minutes")
        finally: job.on_cancel.remove(stop)
        if job.cancel.is_set(): raise Cancelled()
        if p.returncode: raise Gone(NAMES["local"] + " failed: " + o.strip()[-300:])
        return o.strip()
    a = make(who, cwd, None, mode, "team", None, effort or settings.pick(who, "team")["effort"] or settings["handoff_effort"], mode != "plan"); a.grants = grants if grants is not None else set()
    try: a.run(job, text, [], lambda k, t: (out.append(t) if k == "text" else None, emit(k, t) if k == "note" else None)); return re.sub(r"\n*\*(Waiting for your OK[^*]*|Not allowed\.)\*\n*", "\n", "".join(out)).strip()
    finally: a.close()

class Stream:
    """Passes the lead's words on as they come, but keeps the JSON block (the plan) back."""
    def __init__(s, emit): s.emit, s.all, s.sent = emit, "", 0
    def __call__(s, k, t):
        if k != "text": return s.emit(k, t)
        s.all += t; m = re.search(r"```(?:json)?\s*\{", s.all); end = m.start() if m else len(s.all)
        if not m:
            q = re.search(r"`{1,3}(?:j|js|jso|json)?\s*$", s.all)   # might become such a block
            if q: end = q.start()
        if end > s.sent: s.emit("text", s.all[s.sent:end]); s.sent = end
    def finish(s, hide):
        rest = s.all[s.sent:]; s.sent = len(s.all)
        if hide: rest = re.sub(r"```(?:json)?\s*\{.*?\}\s*```", "", rest, flags=re.S).rstrip()
        if rest: s.emit("text", rest)

def projects():
    try: return sorted(n for n in os.listdir(PROJECTS) if not n.startswith(".") and usable(os.path.join(PROJECTS, n)))[:60]
    except OSError: return []
def move(live, job, d):
    live.cwd = job.cwd = d; db.run("update sessions set cwd=? where key=?", d, live.key); db.run("update jobs set cwd=? where id=?", d, job.id)

def consult(names, question, where, job, emit):
    """The same question to other members, at the same time, read only."""
    got = {}
    def one(a):
        j = Job("compared", a, question, where); j.chat = getattr(job, "chat", None); job.on_cancel.append(j.stop)
        if job.cancel.is_set(): j.stop()
        try: got[a] = use(a, where, "plan", "A colleague who talks with the user wants your honest opinion. Answer in the chat, briefly and with reasons. Change nothing and make no plan document.\n\n" + question, j, lambda *_: None); j.end("done")
        except Cancelled: j.end("stopped")
        except Exception as e: got[a] = f"(no answer: {str(e)[:200]})"; j.end("failed", e)
        finally: job.on_cancel.remove(j.stop)
    ts = [threading.Thread(target=one, args=(a,), daemon=True) for a in names]
    for t in ts: t.start()
    for t in ts: t.join()
    if job.cancel.is_set(): raise Cancelled()
    return got

def turn(live, job, lead, text, raw, emit, past="", images=()):
    x = live.extra; say = lambda t: emit("text", t); new = lambda: {"new": live.extra["new"]} if live.extra.get("new") == live.cwd else {}
    held = x.get("copy") if x.get("copy") and os.path.isdir(x["copy"]) else None
    if x.get("phase") == "planned" and (START.match(raw) or (x.get("armed", True) and PROMPT in ("\n\n" + past).rsplit("\n\n[assistant] ", 1)[-1] and GO.match(raw))):
        try: m = settle(live, job, x["plan"]["name"], say)
        except (gw.Stop, OSError) as e: return say(f"The team can't start in `{live.cwd}` yet. {e}\n\nYou can name another folder, or write `new folder: ~/Projects/name`.")
        return run(live, job, lead, live.extra, m, emit)
    if held and MERGE.match(raw):
        x.pop("lead", None); did = x.get("did") or x["plan"]
        try: say(gw.finish(held)); live.extra = new(); merged(job, lead, did)
        except gw.Stop as e: say(f"Not merged yet. {e}")
        return
    if lead == "codex": refresh_codex(120)
    catalog.recheck(*CLOUD)
    why = limits.blocked(lead)
    if why:
        other = next((a for a in crew(lead) if a != "local"), None)
        if not other: return say(f"{NAMES[lead]} cannot lead right now: {why}.")
        say(f"*{why}. {NAMES[other]} leads this time.*\n\n"); lead = job.agent = other; db.run("update jobs set agent=? where id=?", other, job.id)
    team = crew(lead); who = "\n".join(f'- "{a}": {catalog.GOOD_AT[a]}' for a in team)
    if not team: return say("No provider is switched on for teamwork. Choose them in the Agent Hub menu, under Models.")
    away = [f"{NAMES[a]}: {limits.blocked(a)}" for a in CLOUD if settings.pick(a, "team")["use"] and not free(a)]
    others = [a for a in team if a not in (lead, "local")]
    for again in (True, False):   # a second round only after moving into a project the user meant
        talk = live.cwd == DESK; where = held or live.cwd
        place = NOWHERE.format(old=OLD.format(names=", ".join(projects())) if projects() and again else "") if talk else HERE
        head = PLAN.format(place=place, who=who, names="|".join(team), others=OTHERS.format(names='", "'.join(others)) if others else "")
        head += f"\n(You planned this before: {json.dumps(x['plan'])}. It has not started. If the user wants it changed, give the full new plan; if they only talk about it, just answer.)\n" if x.get("phase") == "planned" else ""
        head += "\n(The team's finished work is in this folder, not merged into the user's project yet.)\n" if held else ""
        old = x.get("lead") or []; known = live.native if old == [lead, where, settings.pick(lead, "team")["model"]] else None
        fresh = "\nThe user's message:\n" + (f"<context>\nThe chat so far:\n\n{past}\n</context>\n\n" if past else "") + raw
        job.say("thinking"); a = make(lead, where, known, "plan", "team")
        try:
            out = Stream(emit)
            try: a.run(job, head + ("\nThe user's message:\n" + text if known else fresh), list(images), out)
            except Gone:
                if not known or out.all or job.cancel.is_set(): raise
                a.close(); a = make(lead, where, None, "plan", "team"); a.run(job, head + fresh, list(images), out)   # its old chat is gone: tell it everything again
            p = block(out.all); p = p if isinstance(p, dict) else {}
            asked = [b for b in dict.fromkeys(p.get("ask") if isinstance(p.get("ask"), list) else []) if b in others]
            if asked and p.get("question"):
                out.finish(True); say(("\n\n" if out.all.strip()[:1] not in ("`", "") else "") + "*Asking " + " and ".join(NAMES[b] for b in asked) + "...*\n\n"); job.say("hearing the others")
                got = consult(asked, str(p["question"]), where, job, emit); job.say("thinking"); out = Stream(emit)
                a.run(job, "Their answers:\n\n" + "\n\n".join(f"### {NAMES[b]}\n{t[:12000]}" for b, t in got.items()) + "\n\nNow write the reply for the user: say who thinks what where they differ, then your own conclusion. Do not ask them again.", [], out)
                p = block(out.all); p = p if isinstance(p, dict) else {}
        finally: a.close(); live.native = a.native or live.native
        x["lead"] = [lead, where, settings.pick(lead, "team")["model"]]
        f = p.get("folder")
        if again and talk and isinstance(f, str) and f in projects(): out.finish(True); move(live, job, os.path.realpath(os.path.join(PROJECTS, f))); say(f"*Working in `{live.cwd}`.*\n\n"); continue
        break
    plan = clean(p, team, team[0] if lead not in team else lead) if isinstance(p.get("tasks"), list) else {"tasks": []}
    out.finish(bool(plan["tasks"]) or "folder" in p or "ask" in p)
    if not plan["tasks"]:
        if x.get("phase") == "planned": x["armed"] = False; say("\n\n*The plan above has not started. Reply **go** to start it.*")
        return
    live.extra = dict(new(), phase="planned", plan=plan, armed=True, lead=x["lead"], **({"copy": held, "base_copy": held, "did": x.get("did") or x["plan"]} if held else {}))
    say("\n\n| # | Task | Who | After |\n|---|---|---|---|\n" + "\n".join(f"| {t['id']} | {t['title'].replace('|', '/')} | {NAMES[t['who']]} | {', '.join(t['after']) or '-'} |" for t in plan["tasks"]) + "\n\n")
    if away: say("Not taking part now: " + "; ".join(away) + ".\n\n")
    if talk: say(f"I'll make a new project folder for this: `{PROJECTS}/{plan['name']}`.\n\n")
    elif not gw.is_ready(live.cwd):
        why = gw.trouble(live.cwd)
        if why: return say(f"But the team can't start in `{live.cwd}`: {why} Name another folder, or write `new folder: ~/Projects/name`.")
        say("This folder has no version history yet. When you say go, I'll set that up on this Mac first (git), so everything can be undone. Your files stay as they are.\n\n")
    else:
        m = gw.main_copy(live.cwd); c = plan["test"] or gw.test_command(m)
        if gw.dirty(m): say("Your project has changes that are not committed; the team will not see them.\n\n")
        if c: say(f"Tests: `{c}`.\n\n")
    say(PROMPT)

def settle(live, job, name, say):
    """Before the work starts: make sure there is a git project. Returns its main copy."""
    if live.cwd == DESK: move(live, job, os.path.realpath(gw.new(PROJECTS, name))); live.extra["new"] = live.cwd; say(f"I made the project folder `{live.cwd}`.\n\n")
    elif not gw.is_ready(live.cwd):
        empty = not [f for f in os.listdir(live.cwd) if f not in (".git", ".DS_Store")]; out = gw.prepare(live.cwd)
        if empty: live.extra["new"] = live.cwd
        say("I set up version history (git) in this folder. " + (f"Left out, because they look like secrets: {', '.join(out[:8])}. " if out else "") + "\n\n")
    m = gw.main_copy(live.cwd)
    if not usable(m): raise gw.Stop(f"Its git project is `{m}`, which is too wide to work in.")
    return m
def merged(job, lead, p): tools.project_log(job, f"Team, led by {NAMES[lead]}: merged {p['name']} (" + ", ".join(f"{t['title']}: {NAMES[t.get('by') or t['who']]}" for t in p["tasks"]) + ")")

def run(live, job, lead, x, m, emit):
    fresh = {"new": x["new"]} if x.get("new") == live.cwd else {}
    p, say = x["plan"], lambda t: emit("text", t); lock, cv = threading.Lock(), threading.Condition(); grants = {a: set() for a in CLOUD}
    try: whole = x.get("base_copy") or gw.start(m, p["name"])
    except gw.Stop as e: return say(str(e))
    first = gw.git(whole, "rev-parse", "HEAD"); command = p["test"] or gw.test_command(m); tested = {"ok": None}
    say("Working...\n\n" if fresh else f"Working in `{whole}`. Your own files are not touched.\n\n")
    def test(cwd, j):
        """True, False or None (no tests or not allowed). The user approves the command once."""
        if not command or tested["ok"] is False: return None, ""
        with lock:
            if tested["ok"] is None:
                r = approvals.ask(j, "command", "run the project's tests after each task", command, DANGER.search(command), True); tested["ok"] = r != "deny"
                if r == "deny": say("- Tests are skipped, as you chose.\n"); return None, ""
        j.say("testing"); kill = []
        def on(q): kill.append(lambda: q.poll() is None and os.killpg(q.pid, 9)); j.on_cancel.append(kill[0])
        ok, out = gw.run_tests(cwd, command, on_start=on)
        if j.cancel.is_set(): raise Cancelled()
        if re.search(r"no tests ran|Ran 0 tests|NO TESTS RAN", out): return None, ""
        return ok, out
    tasks = {t["id"]: dict(t, state="wait") for t in p["tasks"]}; kids = []
    def do(t):
        copy = None; j = Job("task", t["who"], t["title"], whole); j.chat = getattr(job, "chat", None); kids.append(j); job.on_cancel.append(j.stop); t0 = time.time()
        if job.cancel.is_set(): j.stop()
        def attempt(who, why=""):
            nonlocal copy
            with lock: copy = gw.start(whole, f"{p['name']}-{t['id']}", base=gw.branch(whole))
            j.cwd = copy; j.say("working"); done = [f"{o['title']}: {NAMES[o['by']]}" for o in tasks.values() if o.get("by") and o["id"] in t["after"]]
            text = WORK.format(me=NAMES[who], stead=f" {NAMES[t['who']]} was to do this but could not, so you do it instead; do not write as if you were {NAMES[t['who']]}." if who != t["who"] else "",
                               before=" Who really did the tasks before yours (use these names, not other ones in the text below): " + "; ".join(done) + "." if done else "", cwd=copy, title=t["title"], files=", ".join(t["files"]) or "decide yourself", brief=t["brief"]) + why
            use(who, copy, "edits", text, j, lambda *_: None, grants.get(who)); gw.save(copy, t["title"]); ok, out = test(copy, j)
            if ok is False:
                use(who if who != "local" else lead, copy, "edits", text + f"\n\nThis is partly done in this folder, but the tests fail. Fix the cause:\n{out[-3500:]}", j, lambda *_: None, grants.get(who if who != "local" else lead)); gw.save(copy, t["title"] + " (fix)"); ok, out = test(copy, j)
                if ok is False: raise Gone("the tests still fail:\n" + out[-800:])
            with lock:
                b = gw.branch(copy)
                if gw.git(copy, "rev-parse", "HEAD") == gw.git(whole, "merge-base", b, "HEAD"): raise Gone("it changed nothing")
                fs = gw.git(copy, "diff", "--name-only", gw.git(whole, "merge-base", b, "HEAD"), "HEAD").splitlines(); gw.merge(whole, b, t["title"]); gw.close(m, copy, b, False); copy = None
            j.files = fs; return ok, fs
        def scrap():
            nonlocal copy
            if copy:
                try: gw.save(copy, "Unfinished work")
                except gw.Stop: pass
                with lock: gw.close(m, copy, gw.branch(copy), True)
                copy = None
        try:
            who = t["who"]
            try: ok, fs = attempt(who)
            except (Gone, gw.Stop, OSError) as e:
                scrap(); back = lead if free(lead) and (who != lead or isinstance(e, gw.Stop)) else None
                if not back: raise
                say(f"- {t['title']}: {NAMES[who]} did not manage it ({str(e).splitlines()[0][:140]}). {NAMES[back]} takes over.\n"); j.agent = who = back; db.run("update jobs set agent=? where id=?", back, j.id); ok, fs = attempt(back)
            t["by"] = who; next(o for o in p["tasks"] if o["id"] == t["id"])["by"] = who; t["state"] = "done"; j.end("done"); say(f"- **{t['title']}**: done by {NAMES[who]} in {span(time.time() - t0)}, {len(fs)} file{'s' * (len(fs) != 1)}{', tests pass' if ok else ''}\n")
        except Cancelled: t["state"] = "failed"; scrap(); j.end("stopped")
        except Exception as e:
            t["state"] = "failed"
            try: scrap()
            except Exception as e2: log("team tidy", repr(e2))
            j.end("failed", e); log("team task", repr(e)); say(f"- **{t['title']}**: FAILED. {str(e)[:400]}\n")
        finally:
            if j.stop in job.on_cancel: job.on_cancel.remove(j.stop)
            with cv: cv.notify_all()
    def lane(who):  # each worker does one task at a time
        while True:
            with cv:
                while True:
                    for t in tasks.values():
                        if t["state"] == "wait" and any(tasks[a]["state"] in ("failed", "skipped") for a in t["after"]): t["state"] = "skipped"; say(f"- **{t['title']}**: skipped, because a task it needs failed\n"); cv.notify_all()
                    mine = [t for t in tasks.values() if t["who"] == who and t["state"] == "wait"]
                    if not mine or job.cancel.is_set(): return
                    ready = [t for t in mine if all(tasks[a]["state"] == "done" for a in t["after"])]
                    if ready: t = ready[0]; t["state"] = "run"; break
                    cv.wait(2)
            do(t)
    ts = [threading.Thread(target=lane, args=(w,), daemon=True) for w in {t["who"] for t in tasks.values()}]
    for t in ts: t.start()
    for t in ts: t.join()
    if job.cancel.is_set(): live.extra = dict(fresh, phase="ready", copy=whole, plan=p); raise Cancelled()
    good = [t for t in tasks.values() if t["state"] == "done"]; live.extra = dict(fresh, phase="ready", copy=whole, plan=p)
    if not good: return say("\nNothing was finished, so there is nothing to merge. Tell me how to go on.")
    # ---- review by the other one
    rev = reviewer(lead)
    if rev:
        job.say(f"{NAMES[rev]} reviews"); say(f"\n{NAMES[rev]} is reviewing everything...\n")
        ask = (f"Review this finished work, read only. See it with: git diff {first}..HEAD. The request was:\n" + "\n".join(f"- {t['title']}: {t['brief'][:600]}" for t in good) +
               '\n\nLook for real mistakes: bugs, wrong facts, missing parts and things that do not fit together; ignore taste. End with exactly one block:\n```json\n{"problems": ["file: what is wrong and how to fix it"]}\n```\nUse an empty list if it is fine.')
        diff = gw.git(whole, "diff", first, "HEAD")[:60000]
        try:
            r = block(use(rev, whole, "plan", ask + "\n\nThe diff:\n" + diff, job, emit)); probs = [str(q) for q in (r or {}).get("problems") or []][:12]
            if r is None: say(f"{NAMES[rev]} gave no clear verdict.\n")
            elif not probs: say(f"{NAMES[rev]} found no problems.\n")
            else:
                fixer = lead if free(lead) else rev; say("\n".join("- " + q for q in probs) + f"\n\n{NAMES[fixer]} is fixing these...\n"); job.say(f"{NAMES[fixer]} fixes the review points")
                use(fixer, whole, "edits", "A reviewer found these points in this project's latest work. Check each; fix the real ones, and say which you did not fix and why. Leave the names of authors as they are, unless a name is one of the points. Do not commit.\n\n" + "\n".join("- " + q for q in probs), job, emit, grants.get(fixer)); say("Fixed.\n" if gw.save(whole, "Fix review points") else f"{NAMES[fixer]} changed nothing: it judged the points not to be real problems.\n")
        except (Gone, gw.Stop) as e: say(f"The review could not be finished: {str(e)[:300]}\n")
    ok, out = test(whole, job); base = gw.cfg(m, f"branch.{gw.branch(whole)}.gitworkbase"); job.files = gw.git(whole, "diff", "--name-only", first, "HEAD").splitlines()
    bad = [t["title"] for t in tasks.values() if t["state"] != "done"]
    say("\n" + ("**All tests pass.**" if ok else "**The tests fail:**\n```\n" + out[-1500:] + "\n```" if ok is False else "") + (f"\n\n**Not finished:** {', '.join(bad)}" if bad else "") + "\n\n")
    if fresh and not bad and ok is not False:   # a project this chat made: nothing of the user's to protect, so no extra step
        try:
            gw.finish(whole, test=False); live.extra = fresh; merged(job, lead, p); fs = job.files
            return say(f"**Finished. Everything is in `{m}`:** " + ", ".join(f"`{f}`" for f in fs[:12]) + (f" and {len(fs) - 12} more" if len(fs) > 12 else "") + ".\n\nTell me if something should change.")
        except gw.Stop as e: say(f"The work is finished but not in your folder yet. {e}\n\n")
    say(f"{len(job.files)} files changed. **Nothing in your own project has changed yet.** You can look at the result in `{whole}`.\n\nReply **merge** to put it into your project (`{base}` in `{m}`), or tell me what to change.")

def span(s): return f"{s:.0f} s" if s < 90 else f"{s / 60:.0f} min"
