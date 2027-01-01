"""Shared pieces: folders, settings, keys, change signal, history, approvals."""
import shlex, subprocess, json, os, re, secrets, sqlite3, threading, time, uuid
import config
from config import HOME, ROOT, STATE, PORT, PROJECTS, DESK

os.makedirs(STATE, mode=0o700, exist_ok=True)
NAMES = {"claude": "Claude", "codex": "Codex", "grok": "Grok", "gemini": "Gemini", "local": config.C["local"]["name"], "image": config.C["pictures"]["name"], "team": "Team", "compare": "Compare", "speed": "Speed test"}
CLOUD = ("claude", "codex", "grok", "gemini")
MODES = ("plan", "ask", "edits")

def log(*a): print(time.strftime("%F %T"), *a, flush=True)

def key(name):
    p = f"{STATE}/{name}.key"
    if not os.path.exists(p):
        with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f: f.write(secrets.token_urlsafe(32))
    return open(p).read().strip()
CLIENT_KEY, CONTROL_KEY = key("client"), key("control")

class Signal:
    """Counts changes so the menu bar app can wait for the next one instead of asking all the time."""
    def __init__(s): s.cv, s.rev = threading.Condition(), int(time.time() * 1000)
    def bump(s):
        with s.cv: s.rev += 1; s.cv.notify_all()
    def wait(s, rev, timeout):
        with s.cv:
            s.cv.wait_for(lambda: s.rev != rev, timeout); return s.rev
signal_ = Signal(); bump = signal_.bump

PROFILES = {  # what the three modes in the menu change
    "save": {a + "_on": False for a in CLOUD},
    "balanced": {"claude_on": True, "codex_on": True, "cutoff": 80, "handoff_effort": "medium"},
    "heavy": {"claude_on": True, "codex_on": True, "cutoff": 98, "handoff_effort": "high"},
}
EFFORTS = ("", "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")   # "" = automatic
def pick(model="", effort="", advisor="", advisor_on=False, use=True): return {"use": use, "model": model, "effort": effort, "advisor_on": advisor_on, "advisor": advisor, "advisor_effort": ""}
PICKS = {  # what to use when you pick a provider for a chat ("solo") and inside a team
    "claude": {"solo": pick("opus", advisor="claude:opus"), "team": pick("opus", advisor="claude:opus")},
    "codex": {"solo": pick("", advisor="codex:"), "team": pick("", advisor="codex:")},
    "grok": {"solo": pick("", advisor="claude:opus"), "team": pick("", advisor="claude:opus", use=False)},
    "gemini": {"solo": pick("", advisor="claude:opus"), "team": pick("", advisor="claude:opus", use=False)},
    "local": {"team": pick(), "compare": pick(use=False)},
}
for _a in CLOUD: PICKS[_a]["compare"] = pick(PICKS[_a]["solo"]["model"], advisor=PICKS[_a]["solo"]["advisor"])
def good_model(v): return isinstance(v, str) and re.fullmatch(r"[\w.:/\[\]()+ -]{0,100}", v) is not None
FIELD = {"use": lambda v: isinstance(v, bool), "model": good_model, "effort": lambda v: v in EFFORTS, "advisor_on": lambda v: isinstance(v, bool),
         "advisor": lambda v: v == "" or (good_model(v) and v.split(":")[0] in CLOUD), "advisor_effort": lambda v: v in EFFORTS}
def good_picks(v):
    return isinstance(v, dict) and all(a in PICKS and isinstance(us, dict) and all(u in PICKS[a] and isinstance(f, dict) and all(k in FIELD and FIELD[k](x) for k, x in f.items()) for u, f in us.items()) for a, us in v.items())
class Settings:
    DEFAULT = {"profile": "balanced", "claude_on": True, "codex_on": True, "claude_mode": "ask", "codex_mode": "ask", "handoff_mode": "edits",
               "handoff_effort": "medium", "cutoff": 80, "warn": 80, "idle_min": 15, "image_bits": "auto", "picture_by": "local",
               "grok_on": True, "gemini_on": True, "grok_mode": "ask", "gemini_mode": "ask", "picks": PICKS, "lead": "claude", "reviewer": "", "notes": "projects", "notes_for": ["claude", "codex"], "project_log": True, "journal": False, "chat_ok": True, "bypass": False, "claude_chrome": False, "before_save": {}, "picks_before": {}, "engines": {}}
    CHECK = {"profile": lambda v: v in PROFILES, "claude_on": lambda v: isinstance(v, bool), "codex_on": lambda v: isinstance(v, bool),
             "claude_mode": lambda v: v in MODES, "codex_mode": lambda v: v in MODES, "handoff_mode": lambda v: v in MODES,
             "handoff_effort": lambda v: v in ("low", "medium", "high"), "cutoff": lambda v: type(v) is int and 10 <= v <= 100,
             "warn": lambda v: type(v) is int and 10 <= v <= 100, "idle_min": lambda v: type(v) is int and 1 <= v <= 240,
             "image_bits": lambda v: v in ("auto", "4", "8"), "picture_by": lambda v: v in ("local", "gemini", "codex"), "engines": lambda v: isinstance(v, dict) and all(isinstance(m, str) and e in ("auto", "splash", "llama") for m, e in v.items()), "picks": good_picks, "lead": lambda v: v in CLOUD, "reviewer": lambda v: v == "" or v in CLOUD,
             "notes": lambda v: v in ("off", "projects", "all"), "project_log": lambda v: isinstance(v, bool), "journal": lambda v: isinstance(v, bool), "claude_chrome": lambda v: isinstance(v, bool), "chat_ok": lambda v: isinstance(v, bool), "bypass": lambda v: isinstance(v, bool), "picks_before": good_picks,
             "notes_for": lambda v: isinstance(v, list) and all(a in CLOUD for a in v), "before_save": lambda v: isinstance(v, dict) and all(k in ("grok_on", "gemini_on") and isinstance(x, bool) for k, x in v.items()),
             **{a + "_on": lambda v: isinstance(v, bool) for a in ("grok", "gemini")}, **{a + "_mode": lambda v: v in MODES for a in ("grok", "gemini")}}
    def __init__(s):
        s.path, s.lock, s.d = STATE + "/settings.json", threading.Lock(), json.loads(json.dumps(s.DEFAULT))
        try: s.merge({k: v for k, v in json.load(open(s.path)).items() if k in s.CHECK and s.CHECK[k](v)})
        except (OSError, ValueError): pass
        if s.d["profile"] == "save" and not s.d["before_save"]: s.d["before_save"] = {k: s.d[k] for k in ("grok_on", "gemini_on")}; s.d.update(grok_on=False, gemini_on=False)
    def __getitem__(s, k): return s.d[k]
    def merge(s, new):
        for a, us in new.get("picks", {}).items():
            for u, f in us.items(): s.d["picks"][a][u] = dict(s.d["picks"][a][u], **f)
        s.d.update({k: v for k, v in new.items() if k != "picks"})
    def pick(s, agent, use): return s.d["picks"][agent][use]
    def update(s, new):
        bad = [k for k, v in new.items() if k not in s.CHECK or not s.CHECK[k](v)]
        if bad: raise ValueError("bad setting: " + ", ".join(bad))
        with s.lock:
            if "profile" in new:   # "save" pauses Grok and Gemini too; leaving it puts them back as they were, never on by surprise
                if new["profile"] == "save" != s.d["profile"]: s.d["before_save"] = {k: s.d[k] for k in ("grok_on", "gemini_on")}
                elif new["profile"] != "save" == s.d["profile"]: s.d.update(s.d["before_save"]); s.d["before_save"] = {}
                s.d.update(PROFILES[new["profile"]])
            s.merge(new)
            with open(s.path + ".new", "w") as f: json.dump(s.d, f, indent=1)
            os.replace(s.path + ".new", s.path)
        bump()
settings = Settings()

class DB:
    def __init__(s):
        s.lock = threading.Lock(); s.c = sqlite3.connect(STATE + "/hub.db", check_same_thread=False); s.c.row_factory = sqlite3.Row
        s.c.executescript("""
          create table if not exists jobs(id text primary key, kind text, agent text, title text, cwd text, status text, started real, ended real,
            tokens_in int default 0, tokens_cached int default 0, tokens_out int default 0, note text default '', files text default '[]');
          create table if not exists sessions(key text primary key, agent text, cwd text, native text, seen text default '[]', count int default 0, mode text, title text, updated real, extra text default '{}');
          create table if not exists aliases(key text primary key, same_as text);
          update jobs set status='stopped', ended=coalesce(ended,started), note='The hub was restarted' where status in ('running','waiting');""")
        s.c.commit()
    def run(s, q, *a):
        with s.lock: r = s.c.execute(q, a).fetchall(); s.c.commit(); return [dict(x) for x in r]
db = DB()

class Cancelled(Exception): pass

class Job:
    """One piece of work shown in the menu and kept in the history."""
    live = {}
    def __init__(s, kind, agent, title, cwd=""):
        s.id, s.kind, s.agent, s.title, s.cwd = uuid.uuid4().hex[:10], kind, agent, " ".join(str(title).split())[:120], cwd or ""
        s.started, s.status, s.cancel, s.doing, s.on_cancel = time.time(), "running", threading.Event(), "", []
        s.tin = s.tcached = s.tout = 0; s.files = []
        db.run("insert into jobs(id,kind,agent,title,cwd,status,started) values(?,?,?,?,?,?,?)", s.id, kind, agent, s.title, s.cwd, s.status, s.started)
        Job.live[s.id] = s; bump()
    def say(s, text): s.doing = " ".join(str(text).split())[:160]; bump()
    def stop(s):
        s.cancel.set()
        for f in list(s.on_cancel):
            try: f()
            except Exception as e: log("stop", repr(e))
        bump()
    def end(s, status, note=""):
        if s.id not in Job.live: return
        s.status = status; Job.live.pop(s.id, None)
        db.run("update jobs set status=?,ended=?,tokens_in=?,tokens_cached=?,tokens_out=?,note=?,files=? where id=?", status, time.time(), s.tin, s.tcached, s.tout, str(note)[:600], json.dumps(s.files[:200]), s.id)
        bump()
    def info(s):
        return {"id": s.id, "kind": s.kind, "agent": s.agent, "name": NAMES.get(s.agent, s.agent), "title": s.title, "cwd": s.cwd, "status": s.status, "started": s.started, "doing": s.doing}

# ---- approvals
DANGER = re.compile(r"(^|[\s;&|(`'\"/])(rm|rmdir|unlink|shred|trash|sudo|su|dd|mkfs\S*|chmod|chown|kill|pkill|killall|launchctl|osascript|diskutil)(\s|$)"
                    r"|\bgit\b.*\b(push|reset|clean|restore|rebase|filter-branch|gc|update-ref|worktree\s+remove)\b|\bgit\b.*\bbranch\b.*\s-(D|d|-delete)|\bgit\b.*\bcheckout\b.*(\s--?\s|\s\.)|\bgit\b.*\bstash\s+(drop|clear)"
                    r"|\s-delete\b|\bgh\b.*\b(merge|delete|create|close|release|api|edit|comment)\b|\|\s*(ba|z|da)?sh\b|\b(npm|yarn|pnpm|cargo|twine)\b.*\b(publish|upload)\b|--force\b|\.hermes/|(control|client)\.key\b|(^|[\s/'\"=])\.(ssh|aws|gnupg|netrc)\b|\bsecurity\s+(find|dump|export)|" + config.own_places(), re.S)
SHELLY = re.compile(r"[;&|<>`$\n\\(){}]")

def grant_for(command):
    """What 'allow for this session' covers: the same program and first word for a simple command, else only this exact command."""
    c = command.strip()
    if SHELLY.search(c): return "=" + c
    w = c.split(); return "=" + c if len(w) < 2 or w[1].startswith("-") or "/" in w[1] else w[0] + " " + w[1]
def covered(command, grants):
    if DANGER.search(command): return False
    return grant_for(command) in grants or "=" + command.strip() in grants

def plain(command):
    """Codex wraps commands as  /bin/zsh -lc '...' ; show and judge the inner one."""
    try: w = shlex.split(command)
    except ValueError: return command
    return w[2] if len(w) == 3 and w[0] in ("/bin/zsh", "/bin/bash", "/bin/sh", "zsh", "bash", "sh") and w[1] in ("-lc", "-c") else command

READERS = {"cat", "head", "tail", "ls", "wc", "pwd", "nl", "grep", "rg", "sed", "git"}
def git_runs_programs(root):
    """True when this project's own git settings can start a program (or can't be read)."""
    try: r = subprocess.run(["/usr/bin/git", "-C", root, "config", "--local", "--includes", "--name-only", "--list"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError): return True
    return r.returncode != 0 or bool(re.search(r"fsmonitor|hookspath|pager|external|textconv|\.(command|clean|smudge|process)$|sshcommand|askpass|editor|gpg|^alias\.|^include", r.stdout, re.I | re.M))

def only_reads(command, cwd):
    """True only for plain reading commands on files inside the project. Anything unusual returns False, and the user is asked."""
    if not re.fullmatch(r"[^\n\r$`<>(){}\\~!#]+", command): return False
    try: x = shlex.shlex(command, posix=True, punctuation_chars=";&|"); x.whitespace_split = True; w = list(x)
    except ValueError: return False
    parts = [[]]
    for t in w:
        if t in ("&&", "||", ";", "|"): parts.append([])
        elif re.fullmatch(r"[;&|]+", t): return False
        else: parts[-1].append(t)
    root = os.path.realpath(cwd)
    def inside(f):
        f = os.path.realpath(os.path.join(root, f))
        return (f == root or f.startswith(root + "/")) and not re.search(r"(^|/)(\.env[^/]*|\.git/.*|[^/]*\.(pem|key|p12)|id_[a-z0-9]+)$", f[len(root):])
    for p in parts:
        if not p or p[0] not in READERS: return False
        c, a = p[0], p[1:]
        if c == "git":
            if not a or a[0] not in ("status", "diff", "log", "show", "ls-files"): return False
            if any(re.match(r"--(output|ext-diff|textconv|no-index)|-O|-o$|--open", t) for t in a): return False
            if git_runs_programs(root): return False
            a = a[1:]
        if c == "sed" and not (len(a) >= 2 and a[0] == "-n" and re.fullmatch(r"\d+(,(\d+|\$))?p", a[1]) and not any(t.startswith("-") for t in a[2:])): return False
        if c == "rg" and any(re.match(r"--(pre|hostname|search-zip|follow|hidden|no-ignore)|-[a-zA-Z]*[zLu.]", t) for t in a): return False
        if c == "grep" and any(re.match(r"-[a-zA-Z]*[rRfd]|--(recursive|deref|file|dir)", t) for t in a): return False
        for t in a:
            v = t.split("=", 1)[1] if t.startswith("-") and "=" in t else t
            if t.startswith("-") and v == t:
                if "/" in t or ".." in t: return False
                continue
            if any(ch in v for ch in "*?["):
                if c in ("cat", "head", "tail", "nl", "sed", "wc"): return False   # could match a secret file
            if any(".." in f.split("/") or not inside(f) for f in ([v] + v.split(":") if c == "git" else [v]) if f): return False
    return True

class Approvals:
    TIMEOUT = float(os.environ.get("HUB_APPROVAL_TIMEOUT", 1800))
    KEPT = float(os.environ.get("HUB_APPROVAL_KEPT", 8 * 3600))   # when the chat shows the question, an answer may take longer
    def __init__(s): s.cv, s.open, s.tick = threading.Condition(), {}, lambda a: None
    def keep(s, id_):
        if id_ in s.open: s.open[id_]["until"] = time.time() + s.KEPT
    def waved(s, job, easy, title, detail):
        """True when 'bypass permissions' is on and covers this. Handoffs that a local model starts are never covered."""
        if not (easy and settings["bypass"] and job.kind != "handoff"): return False
        log("bypass:", NAMES.get(job.agent, job.agent), title, "|", " ".join(str(detail).strip().split("\n")[0].split())[:200]); return True
    def ask(s, job, kind, title, detail, danger=False, easy=False):
        """Wait for the user. Returns 'once', 'session' or 'deny'."""
        easy = easy and not danger
        if s.waved(job, easy, title, detail): return "once"
        a = {"id": uuid.uuid4().hex, "easy": easy and job.kind != "handoff", "job": job.id, "agent": job.agent, "name": NAMES.get(job.agent, job.agent), "kind": kind, "title": title,
             "detail": str(detail)[:6000], "danger": bool(danger), "cwd": job.cwd, "at": time.time(), "answer": None, "chat": getattr(job, "chat", None), "until": time.time() + s.TIMEOUT}
        with s.cv: s.open[a["id"]] = a
        job.status = "waiting"; job.on_cancel.append(s.wake); bump()
        try:
            while True:
                with s.cv:
                    if a["answer"] is None and s.waved(job, easy, title, detail): a["answer"] = "once"   # switched on while this waited
                    if a["answer"] is None and not job.cancel.is_set() and time.time() < a["until"]: s.cv.wait(min(2, max(0.1, a["until"] - time.time())))
                    if a["answer"] is not None or job.cancel.is_set() or time.time() >= a["until"]:
                        a["answer"] = a["answer"] or "deny"; break
                try: s.tick(a)
                except Exception as e: log("asking in the chat failed", repr(e))
            if job.cancel.is_set(): raise Cancelled()
            r = a["answer"] or "deny"
            return "once" if r == "session" and danger else r
        finally:
            with s.cv: s.open.pop(a["id"], None)
            if job.status == "waiting": job.status = "running"
            if s.wake in job.on_cancel: job.on_cancel.remove(s.wake)
            bump()
    def wake(s):
        with s.cv: s.cv.notify_all()
    def answer(s, id_, decision):
        with s.cv:
            if id_ not in s.open or s.open[id_]["answer"] is not None or decision not in ("once", "session", "deny"): return False
            s.open[id_]["answer"] = decision; s.cv.notify_all()
        return True
    def list(s):
        with s.cv: return sorted((dict(a) for a in s.open.values()), key=lambda a: a["at"])
approvals = Approvals()

# ---- limits of the two subscriptions
unready = {}   # filled by catalog.py: agent -> function that says why it cannot be used, or ""
class Limits:
    def __init__(s):
        s.path = STATE + "/limits.json"; s.warned = set()
        try: s.d = json.load(open(s.path))
        except (OSError, ValueError): s.d = {}
    def set(s, agent, windows):  # {"5h": [percent, reset], "week": [...]}
        s.d[agent] = {"at": time.time(), "windows": {k: v for k, v in windows.items() if v}}
        with open(s.path, "w") as f: json.dump(s.d, f)
        bump()
    def get(s, agent):
        d = s.d.get(agent)
        if not d: return None
        now = time.time()
        return {"at": d["at"], "windows": {k: [0 if v[1] and v[1] < now else v[0], v[1]] for k, v in d["windows"].items()}}
    def blocked(s, agent):
        """A sentence when automatic work must not use this agent now, else ''."""
        if not settings[agent + "_on"]: return f"{NAMES[agent]} is switched off in the Agent Hub menu"
        why = unready[agent](agent) if agent in unready else ""
        if why: return why
        for k, (p, reset) in ((s.get(agent) or {}).get("windows") or {}).items():
            if p >= settings["cutoff"]:
                return f"{NAMES[agent]} has used {p:.0f}% of its {'5-hour' if k == '5h' else 'weekly'} limit and your cutoff is {settings['cutoff']}%. It resets {time.strftime('%a %H:%M', time.localtime(reset))}"
        return ""
limits = Limits()

def find_folder(*texts):
    """First existing folder named in the texts (or the folder of a file named there), else None."""
    for t in texts:
        for f in re.findall(r"(?<![\w.:/~])~?/[^\s'\"`;|&<>()]+", t or ""):
            f = os.path.expanduser(f.rstrip(".,:!?")); f = f if os.path.isdir(f) else os.path.dirname(f)
            if os.path.isdir(f) and usable(f): return os.path.realpath(f)
def project_of(f):
    """The git project a folder belongs to, else the folder itself."""
    p = f
    while usable(p):
        if os.path.exists(os.path.join(p, ".git")): return p
        p = os.path.dirname(p)
    return f
def usable(f):
    f = os.path.realpath(f or "/")
    return os.path.isdir(f) and f not in ("/", "/Users", HOME, ROOT, HOME + "/Library", HOME + "/.hermes", HOME + "/Desktop", HOME + "/Documents", HOME + "/Downloads") and not f.startswith((os.path.realpath(STATE), HOME + "/.config/agent-hub", HOME + "/.ssh", "/System", "/usr", "/bin", "/etc", "/private/etc"))
