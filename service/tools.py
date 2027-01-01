"""What the agents can ask the hub for: a second opinion from the advisor, the user's notes, a picture."""
import hashlib, subprocess, unicodedata
from core import *
from config import VAULT, NOTES, IMG
MINE = f"{VAULT}/{NOTES}/Projects"
RUNNING = {}   # token -> the agent that holds it

def allowed_roots(a=None):
    if not VAULT or a and a.name not in settings["notes_for"]: return []
    return {"off": [], "projects": [f"{VAULT}/{x.strip('/')}" for x in [NOTES] + config.C["notes"]["also_read"]], "all": [VAULT]}[settings["notes"]]
def notes(a=None):
    for r in allowed_roots(a):
        for d, ds, fs in os.walk(r):
            ds[:] = [x for x in ds if not x.startswith(".") and os.path.join(d, x) != f"{VAULT}/{NOTES}/logs"]
            for f in fs:
                p = os.path.join(d, f)
                if f.endswith(".md") and not os.path.islink(p): yield p
def fold(t): return "".join(c for c in unicodedata.normalize("NFKD", t.lower()) if not unicodedata.combining(c))
def search(q, a=None):
    ws = [w for w in re.findall(r"\w+", fold(q)) if len(w) > 1]; hits = []
    if not ws: return "Give me one or more words to look for."
    for p in notes(a):
        try: t = open(p, errors="replace").read(400000)
        except OSError: continue
        name, low = fold(os.path.relpath(p, VAULT)), fold(t); found = [w for w in ws if w in low or w in name]
        if not found: continue
        score = 10 * len(found) + sum(min(5, low.count(w)) for w in found) + 5 * sum(w in name for w in found)
        lines = [l.strip()[:220] for l in t.splitlines() if any(w in fold(l) for w in found)][:3]; hits.append((score, os.path.getmtime(p), os.path.relpath(p, VAULT), lines))
    hits.sort(reverse=True)
    return "\n\n".join(f"{n}\n" + "\n".join("  " + l for l in ls) for _, _, n, ls in hits[:8]) or "No notes match."
def read(path, a=None):
    p = os.path.realpath(os.path.join(VAULT, str(path)))
    if not p.endswith(".md") or not any((p + "/").startswith(r + "/") for r in allowed_roots(a)) or p.startswith(f"{VAULT}/{NOTES}/logs/"): return None
    try: return open(p, errors="replace").read(60000)
    except OSError: return None
def project_name(cwd):
    import usage; cwd = PROJECTS + "/" + cwd[len(PROJECTS) + 1:].split("/")[0] if (cwd or "").startswith(PROJECTS + "/") else cwd   # a folder inside a project belongs to it
    return re.sub(r"[^\w .-]+", "-", usage.nice(cwd)).strip(" .-")[:60] or "project"
def save(cwd, title, text, add=False):
    """Writes only inside <notes folder>/Projects/<project>/ in the vault. A note the user has changed is added to, not replaced."""
    if not VAULT: return None
    d = f"{MINE}/{project_name(cwd)}"; t = re.sub(r"[^\w ()-]+", "", str(title)).strip()[:80] or "Notes"; p = f"{d}/{t}.md"
    if os.path.islink(p) or not os.path.realpath(d).startswith(f"{VAULT}/{NOTES}/"): return None
    os.makedirs(d, exist_ok=True); text = str(text).strip()[:100000] + "\n"
    if os.path.exists(p) and not add:
        r = db.run("select sha from notes where path=?", p)
        if not r or r[0]["sha"] != sha(p): add = True; text = f"## Added {time.strftime('%d %b %Y %H:%M')}\n\n{text}"
    with open(p, "a" if add else "w") as f: f.write(("\n" if add and f.tell() else "") + text)
    db.run("insert or replace into notes values(?,?)", p, sha(p))
    return os.path.relpath(p, VAULT)

def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
db.run("create table if not exists notes(path text primary key, sha text)")
def project_log(job, line):
    """One line per finished piece of work in the project's Log note."""
    if VAULT and settings["project_log"] and settings["notes"] != "off":
        try: save(job.cwd, "Log", f"- {time.strftime('%d %b %Y %H:%M')} · {line}", True)
        except OSError as e: log("project log", repr(e))

T = lambda name, about, **props: {"name": name, "description": about, "inputSchema": {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in props.items()}, "required": list(props)[:1]}}
def listing(a):
    ts = []
    if a.advisor: ts.append(T("ask_advisor", f"Ask {label(a.advisor)}, a stronger or different model, for a second opinion. It sees this conversation, your steps and the current changes, and can read the project. Use it before settling on an approach for work that is not trivial, when you are stuck, and before you say a larger task is finished. Not for simple questions.", question="What you want advice on, with your current plan or finding"))
    if allowed_roots(a):
        ts += [T("search_notes", "Search the user's notes (project notes, decisions, earlier work). Look here first when a project has history.", query="Words to look for"), T("read_note", "Read one note found with search_notes.", path="Path as search_notes gave it")]
        if a.mode != "plan": ts.append(T("save_note", "Save a lasting note about this project in the user's notes: decisions and why, how to run it, open points. Replaces the note with the same title. Never put secrets in it.", title="Short title", text="The note, in Markdown"))
    by = settings["picture_by"]
    if (IMG or by != "local") and a.mode != "plan": ts.append(T("make_picture", {"local": "Make a picture on this Mac (free, can take a few minutes).", "gemini": "Make a picture with Nano Banana (about half a minute). The description goes to Google.", "codex": "Make a picture with ChatGPT (about half a minute). Uses the user's ChatGPT allowance, so only when a picture is really wanted."}[by] + " Returns the file path; copy it into the project if you need it there.", prompt="What the picture shows", aspect="square, landscape, portrait, wide or tall"))
    return ts
def label(a):
    p, _, m = a.partition(":"); import catalog; return catalog.name(p, m)

def advise(a, question):
    import agents
    if a.asked >= 5: return "You have asked five times in this turn; decide yourself now."
    who, _, model = a.advisor.partition(":"); why = limits.blocked(who)
    if why: return f"The advisor is not available ({why}). Carry on without it."
    a.asked += 1; job = Job("advisor", who, question, a.cwd); parent = a.job; parent.on_cancel.append(job.stop); out = []
    if parent.cancel.is_set(): job.stop()
    diff = ""
    if os.path.exists(a.cwd + "/.git"):
        try:
            diff = subprocess.run(["/usr/bin/git", "-C", a.cwd, "--no-pager", "diff", "--no-ext-diff", "--no-textconv", "HEAD"], capture_output=True, text=True, errors="replace", timeout=20).stdout[:40000]
            new = subprocess.run(["/usr/bin/git", "-C", a.cwd, "ls-files", "--others", "--exclude-standard"], capture_output=True, text=True, errors="replace", timeout=20).stdout[:4000]
            if new: diff += "\nNew files, not in the diff; read them:\n" + new
        except (OSError, subprocess.SubprocessError): pass
    text = (f"You are the advisor to another AI ({NAMES[a.name]}) that is working in this folder for the user. Read what you need, change nothing. Give clear, short, practical advice: what is right, what is wrong or missing, and what to do next. If the approach is fine, say so in one line.\n\n"
            f"<conversation>\n{''.join(a.story)[-60000:]}\n</conversation>\n\n" + (f"<changes>\n{diff}\n</changes>\n\n" if diff else "") + f"The question:\n{question}")
    b = agents.KINDS[who](a.cwd, None, "plan", model or None, a.advisor_effort or None)
    a.emit("note", f"Asking {label(a.advisor)} for advice: {question[:300]}\n")
    try: b.run(job, text, [], lambda k, t: out.append(t) if k == "text" else None); job.end("done"); return "".join(out).strip() or "The advisor had nothing to add."
    except Cancelled: job.end("stopped"); return "The advisor was stopped by the user. Carry on without it."
    except Exception as e: job.end("failed", e); return f"The advisor could not answer ({str(e)[:200]}). Carry on without it."
    finally:
        b.close()
        if job.stop in parent.on_cancel: parent.on_cancel.remove(job.stop)

def call(token, tool, args):
    a = RUNNING.get(str(token))
    if not a: return {"ok": False, "error": "not a running session"}
    if tool == "list": return {"ok": True, "tools": listing(a)}
    if tool not in [t["name"] for t in listing(a)]: return {"ok": False, "error": "this tool is switched off"}
    if a.job is None or a.job.id not in Job.live: return {"ok": False, "error": "no work is running"}
    s = lambda k: str(args.get(k) or "")
    if tool == "ask_advisor": return {"ok": True, "text": advise(a, s("question"))}
    if tool == "search_notes": return {"ok": True, "text": search(s("query"), a)}
    if tool == "read_note": t = read(s("path"), a); return {"ok": t is not None, "text": t if t is not None else "There is no such note, or it is not shared with you."}
    if tool == "save_note": p = save(a.cwd, s("title"), s("text")); return {"ok": bool(p), "text": f"Saved as {p}" if p else "Could not save it."}
    if tool == "make_picture":
        import media
        try: return {"ok": True, "text": media.picture(s("prompt"), s("aspect") or "square", by=settings["picture_by"], auto=True)}
        except Exception as e: return {"ok": False, "error": str(e)}
