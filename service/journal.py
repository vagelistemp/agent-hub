"""Writes what you did in Claude Code, Codex and Hermes into your notes: one note per chat and month, one per day, one per project.
It reads the logs these programs already keep on this Mac, so it needs no tokens and nothing has to be installed in them.
Notes are only ever added to. They live in the logs folder, which the hub's note tools for the agents leave out."""
import glob, hashlib
from datetime import datetime
from core import *
import tools

DIR = os.path.dirname(tools.MINE) + "/logs"
SKIP = (ROOT + "/", config.COPIES, "/private/tmp", "/tmp", "/private/var", "/var")   # the hub's own copies and tests
PRIVATE = [str(x).lower() for x in config.C["notes"]["leave_out"]]   # Hermes chats with models named like this are left out
ASK, ANSWER, FIRST = 1500, 2500, 14 * 86400   # longest question and answer kept; how far back the first run looks
WHO = {"claude": "Claude Code", "codex": "Codex", "hermes": "Hermes"}
db.run("create table if not exists journal(id text primary key, state text)")
db.run("create table if not exists journal_seen(id text primary key)")
SECRET = [(re.compile(p, f), r) for p, f, r in (
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S, "[key removed]"),
    (r"\b(sk-[\w-]{16,}|AIza[\w-]{30,}|AQ\.[\w-]{20,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|xox[abeprs]-[\w-]{10,}|xai-\w{20,}|hf_\w{20,}|AKIA[A-Z0-9]{16}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]*)", 0, "[key removed]"),
    (r"(?<![\w/.@#-])(?=\S*[A-Z])(?=\S*\d)[A-Za-z0-9_]{3,}[@!#$%^&*][A-Za-z0-9_@!#$%^&*]{2,}(?![\w-]|\.\w)", 0, "[password removed]"),   # Name@1234
    (r"(?i)\b(pass(?:word|wd|code)|κωδικ[όο]ς?)(\W{1,4}|\s+(?:is|to|είναι)\s+\W{0,2})[`\"'«“][^`\"'»”\s]{5,}[`\"'»”]?", 0, r"\1\2[removed]"),
    (r"(?i)\b(pass(?:word|wd|code)|κωδικ[όο]ς?)(\s+)(?=\S*\d)(?=\S*[^\w\s.,:;)-])\S{6,}", 0, r"\1\2[removed]"),
    (r"(?i)\b(pass(?:word|wd|code)|secret|token|api[ _-]?key|κωδικ[όο]ς)(\s*(?:is|=|:|είναι)\s*)[\"'`]?[^\s\"'`]{6,}", 0, r"\1\2[removed]"))]
def clean(t, most):
    """Without keys and passwords, short enough to read, and with nothing that would change the note's own headings."""
    for p, r in SECRET: t = p.sub(r, t)
    t = re.sub(r"<(system-reminder|environment_context|pasted_content)\b.*?</\1>", "", t, flags=re.S).strip()
    if len(t) > most: t = t[:most].rsplit(" ", 1)[0] + " …"; t += "\n```" if t.count("```") % 2 else ""
    return re.sub(r"^(#{1,6}) ", r"**·** ", t, flags=re.M)
def at(t):
    try: return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError: return 0
def words(c): return c if isinstance(c, str) else "\n".join(x.get("text") or "" for x in c or [] if isinstance(x, dict) and x.get("type") in ("text", "input_text"))

# ---- the three programs. Each fills s: ask (waiting for its answer), title, cwd, and returns finished turns (id, time, question, answer)
def claude(d, s):
    k = d.get("type")
    if k in ("custom-title", "ai-title"): s["title"] = d.get("customTitle") or d.get("aiTitle") or s.get("title")
    if k not in ("user", "assistant") or d.get("isSidechain") or d.get("isMeta") or d.get("isCompactSummary"): return
    if d.get("entrypoint", "").startswith("sdk"): s["skip"] = True; return   # started by another program, such as this hub
    s["cwd"] = s.get("cwd") or d.get("cwd"); m = d.get("message") or {}; c = m.get("content")
    if k == "user":
        if (d.get("origin") or {}).get("kind", "human") != "human" or (isinstance(c, list) and any(x.get("type") == "tool_result" for x in c)): return
        t = words(c).strip()
        if t and not t.startswith(("<command-", "<local-command", "[Request interrupted", "[Image:", "Caveat:")): s["ask"] = (s["ask"] + "\n\n" + t) if s.get("ask") else t
    else:
        if words(c).strip(): s["said"] = words(c).strip()
        if m.get("stop_reason") == "end_turn" and s.get("said"): yield d.get("uuid"), at(d.get("timestamp")), s.pop("ask", ""), s.pop("said")
def codex(d, s):
    p = d.get("payload") or {}
    if d.get("type") == "session_meta" and not s.get("cwd"):
        s["cwd"] = p.get("cwd")
        if p.get("thread_source") not in (None, "user") or p.get("originator") in ("codex_exec", "ai-hub", "agent-hub") or isinstance(p.get("source"), dict): s["skip"] = True
    i = p.get("item") or {}; t = words(i.get("content")) if p.get("type") == "item_completed" and i.get("type") == "UserMessage" else p.get("message") or "" if p.get("type") == "user_message" else ""
    if t.strip().startswith("<send_user_message_question_reply>"):
        try: t = "\n".join(f"{x.get('question', '')} {x.get('answer') or x.get('answers') or ''}" for x in json.loads(re.sub(r"</?send_user_message_question_reply>", "", t)))
        except (ValueError, AttributeError): t = ""
    if t.strip() and not t.strip().startswith("<"): s["ask"] = (s["ask"] + "\n\n" + t.strip()) if s.get("ask") else t.strip()
    if p.get("type") == "task_complete" and p.get("last_agent_message"): yield p.get("turn_id"), at(d.get("timestamp")), s.pop("ask", ""), p["last_agent_message"]
def codex_titles():
    out = {}
    try:
        for l in open(HOME + "/.codex/session_index.jsonl", errors="replace"):
            d = json.loads(l); out[d.get("id")] = d.get("thread_name")
    except (OSError, ValueError): pass
    return out

def private(model): return any(x in (model or "").lower() for x in PRIVATE)
def place(cwd): return "" if not cwd or cwd in (HOME, PROJECTS) or "scratch-workspaces" in cwd else re.sub(r"[^\w .-]+", "-", cwd[len(PROJECTS) + 1:].split("/")[0] if cwd.startswith(PROJECTS + "/") else re.split(r"[\\/]", cwd.rstrip("\\/"))[-1]).strip(" .-")[:60]
def write(who, key, s, turns):
    """Adds the turns to the chat's note of that month, and one line per day to the notes of the day and of the project."""
    new, months = [], {}
    for i, t, q, a in turns:
        i = hashlib.sha256(f"{who}:{i}".encode()).hexdigest()[:24]   # a copied chat repeats old turns
        if t >= s["from"] and not db.run("select 1 from journal_seen where id=?", i): new.append((i, t, q, a))
    for x in sorted(new, key=lambda x: x[1]): months.setdefault(time.strftime("%Y-%m", time.localtime(x[1])), []).append(x)
    for month, xs in months.items(): add(who, s, month, xs)
def add(who, s, month, new):
    p = f"{DIR}/Chats/{s['note']}.md" if s.get("note") else ""; date = lambda t: time.strftime("%Y-%m-%d", time.localtime(t)); where = place(s.get("cwd"))
    if s.get("month", month) != month or not os.path.exists(p):   # new, a new month, or you moved or deleted the note: only what is new goes into another one
        first = date(new[0][1]); title = clean(s.get("title") or next((q for _, _, q, _ in new if q), "") or "Chat", 200).split("\n")[0]
        name = re.sub(r"\s+", " ", re.sub(r"[^\w ,()&+.-]+", " ", title)).strip(" .")[:70].strip(" .") or "Chat"; base = f"{first} {name}"; n = 1; p = f"{DIR}/Chats/{base}.md"
        while os.path.exists(p): n += 1; p = f"{DIR}/Chats/{base} {n}.md"
        before = s.get("note") if s.get("note") and os.path.exists(f"{DIR}/Chats/{s['note']}.md") else ""
        s["note"], s["day"] = os.path.basename(p)[:-3], ""; os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "x") as f: f.write(f"---\ntool: {WHO[who]}\nproject: {json.dumps(where, ensure_ascii=False)}\nfolder: {json.dumps(s.get('cwd') or '', ensure_ascii=False)}\nstarted: {first}\n---\n\n# {title}\n" + (f"\nEarlier: [[{before}]]\n" if before else ""))
    s["month"] = month; out, days = "", []
    for i, t, q, a in new:
        day = date(t)
        if day != s.get("day"): out += f"\n## {day}\n"; s["day"] = day; days.append((day, t, next((x[2] for x in new if date(x[1]) == day and len(x[2]) > 30), q)))   # not "start" or "go on"
        out += "\n### " + time.strftime("%H:%M", time.localtime(t)) + "\n\n" + ("".join("> " + l + "\n" for l in clean(q, ASK).split("\n")) + "\n" if q else "") + clean(a, ANSWER) + "\n"
    if os.path.islink(p) or not os.path.realpath(p).startswith(DIR + "/"): return
    with open(p, "a") as f: f.write(out)
    for day, t, q in days:
        ask = re.sub(r"[\[\]|`*#>\s]+", " ", clean(q, 400)).strip(); ask = ask if len(ask) < 111 else ask[:110].rsplit(" ", 1)[0] + " …"; link = f"[[{s['note']}#{day}|{re.sub(r'^[0-9-]{10} ', '', s['note'])}]]"; tail = f" · {ask}\n" if ask else "\n"
        line(f"{DIR}/Days/{day}.md", f"# {day}", f"- {time.strftime('%H:%M', time.localtime(t))} · **{WHO[who]}** · {link}" + (f" · {where}" if where else "") + tail)
        if where: line(f"{DIR}/Projects/{where}.md", f"# {where}", f"- {time.strftime('%Y-%m-%d %H:%M', time.localtime(t))} · **{WHO[who]}** · {link}" + tail)
    for i, *_ in new: db.run("insert or ignore into journal_seen values(?)", i)
def line(p, title, new):
    """One more line in a list, by time; at the end if you wrote in it."""
    os.makedirs(os.path.dirname(p), exist_ok=True); t = open(p).read() if os.path.exists(p) else title + "\n\n"; head, _, rest = t.partition("\n\n"); rows = rest.splitlines(True)
    if all(re.match(r"- (\d{4}-\d\d-\d\d )?\d\d:\d\d · .*\n", r) for r in rows): t = head + "\n\n" + "".join(sorted(rows + [new], key=lambda r: r.split(" · ")[0]))
    else: t += ("" if t.endswith("\n") else "\n") + new
    with open(p, "w") as f: f.write(t)

def load(key):
    r = db.run("select state from journal where id=?", key); return json.loads(r[0]["state"]) if r else None
def keep(key, s): db.run("insert or replace into journal values(?,?)", key, json.dumps(s))
def files(who, pattern, read, start):
    titles = codex_titles() if who == "codex" else {}
    for f in glob.glob(pattern):
        try: size, changed = os.path.getsize(f), os.path.getmtime(f)
        except OSError: continue
        if changed < start: continue
        s = load(f) or {"at": 0, "from": start}
        if s.get("skip") or size == s["at"]: continue
        if size < s["at"]: s["at"] = 0   # written anew; turns already noted are recognised
        turns = []
        with open(f, "rb") as h:
            h.seek(s["at"])
            for l in h:
                if not l.endswith(b"\n"): break   # still being written
                s["at"] += len(l)
                if who == "claude" and not (b'"user"' in l or b'"assistant"' in l or b'-title"' in l): continue
                try: d = json.loads(l)
                except ValueError: continue
                if isinstance(d, dict): turns += read(d, s) or ()
                if s.get("skip"): break
        if (s.get("cwd") or "").startswith(SKIP): s["skip"] = True
        if who == "codex": s["title"] = titles.get(re.sub(r".*(\w{8}-\w{4}-\w{4}-\w{4}-\w{12})\.jsonl$", r"\1", f)) or s.get("title")
        if not s.get("skip"): write(who, f, s, turns)
        keep(f, s)
def catch_up(folder, since=0):
    """Brings in the older Claude Code and Codex chats of one project folder. For by hand: best before the journal is switched on, so that everything is in order."""
    for who, pattern, read in (("claude", HOME + "/.claude/projects/*/*.jsonl", claude), ("codex", HOME + "/.codex/sessions/*/*/*/*.jsonl", codex)):
        for f in glob.glob(pattern):
            with open(f, errors="replace") as h: cwd = next((d.get("cwd") or (d.get("payload") or {}).get("cwd") for d in (json.loads(l) for l in h if '"cwd"' in l) if d.get("cwd") or (d.get("payload") or {}).get("cwd")), "")
            if place(cwd) == folder: keep(f, {"at": 0, "from": since}); files(who, glob.escape(f), read, since)
def hermes(start):
    p = HOME + "/.hermes/state.db"
    if not os.path.exists(p): return
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=2)
    try:
        top = load("hermes") or {"at": 0}
        rows = c.execute("select m.id,m.session_id,m.role,m.content,m.finish_reason,m.timestamp,s.model,s.cwd,s.title from messages m join sessions s on s.id=m.session_id "
                         "where m.id>? and m.timestamp>=? and m.role in ('user','assistant') and s.source not in ('oneshot','subagent','cron') and s.parent_session_id is null order by m.id", (top["at"], start)).fetchall()
        by = {}
        for r in rows: by.setdefault(r[1], []).append(r); top["at"] = max(top["at"], r[0])
        for i, rs in by.items():
            s = load("hermes:" + i) or {"from": start}; turns = []; s["cwd"], s["title"] = rs[-1][7] if rs[-1][7] != HOME else "", rs[-1][8]
            for n, _, role, text, end, t, model, _, _ in rs:
                if role == "user": s["ask"] = (text or "").strip()
                elif end == "stop" and (text or "").strip() and not private(model): turns.append((n, t, s.pop("ask", ""), text.strip()))
            if private(rs[-1][6]): s.pop("ask", None)
            write("hermes", i, s, turns); keep("hermes:" + i, s)
        keep("hermes", top)
    finally: c.close()

lock, last = threading.Lock(), [0]
def update(every=120):
    """Called often; looks at the logs every two minutes."""
    if not settings["journal"] or not tools.VAULT or not os.path.isdir(tools.VAULT) or time.time() - last[0] < every or not lock.acquire(False): return
    try:
        last[0] = time.time(); b = load("start")
        if not b: b = {"at": time.time() - FIRST}; keep("start", b)
        for name, f in (("Claude Code", lambda: files("claude", HOME + "/.claude/projects/*/*.jsonl", claude, b["at"])), ("Codex", lambda: files("codex", HOME + "/.codex/sessions/*/*/*/*.jsonl", codex, b["at"])), ("Hermes", lambda: hermes(b["at"]))):
            try: f()
            except Exception as e: log("journal", name, repr(e)[:300])
    finally: lock.release()
