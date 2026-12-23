"""Compare: the same question to several providers at once. They only read; nobody sees the others' answers."""
import http.client, random
import catalog, models
from core import *
from agents import Gone, QUIET, make

JUDGE = re.compile(r"^\W*judge(?:\s+(?:with|by)?\s*(claude|codex|grok|gemini))?\W*$", re.I)
ASK = ("Several AIs get this same question and the user compares the answers. Answer it yourself, directly and completely, in the chat. "
       "{where}Change nothing, and do not write a plan document or ask for approval.\n\n")

def crew(): return [a for a in CLOUD + ("local",) if settings.pick(a, "compare")["use"] and (bool(models.chat_models()) if a == "local" else not limits.blocked(a))]
def title(a):
    p = settings.pick(a, "compare"); e = "" if a == "local" else catalog.fit(a, p["model"], p["effort"]) or ""
    n = NAMES[a] if a == "local" else catalog.name(a, p["model"]); return (n if NAMES[a].lower() in n.lower() else f"{NAMES[a]} {n}") + (f", {e} effort" if e else "")

def attach(cwd, raw):
    """The local model has no tools here, so it gets the project's file list and the text of the files the question names."""
    root = os.path.realpath(cwd); names = []
    for d, ds, fs in os.walk(root):
        ds[:] = sorted(x for x in ds if not x.startswith(".") and x not in ("node_modules", "__pycache__", "venv", "build", "dist")); names += [os.path.relpath(os.path.join(d, f), root) for f in sorted(fs) if not f.startswith(".")]
        if len(names) > 3000: break
    said = {w.strip("`'\"()[]{}<>,;:!?*").rstrip(".").lower() for w in raw.split()}; out, room = [], 24000
    named = [n for n in names if n.lower() in said or os.path.basename(n).lower() in said or os.path.join(root, n).lower() in said]
    for n in named[:4]:
        f = os.path.join(root, n)
        if not os.path.realpath(f).startswith(root + "/"): continue
        try: b = open(f, "rb").read(room + 1)
        except OSError: continue
        if b"\0" in b[:2000] or room <= 0: continue
        out.append(f"<file path=\"{n}\">\n{b[:room].decode(errors='replace')}\n</file>" + ("\n(cut off here)" if len(b) > room else "")); room -= len(b)
    return "Files in the project: " + (", ".join(names[:80]) or "none") + (" and more" if len(names) > 80 else "") + "\n\n" + "\n\n".join(out) + "\n\n"
BLIND = ("Several AIs get this same question and the user compares the answers. Answer it yourself, directly and completely. You have no tools: you cannot open files, run commands or look at the web. "
         "You know only what is written here. If the answer needs a file or a fact that is not shown, say which one is missing and stop there. Never invent file contents or results.\n\n")

def local(job, text):
    """The local model without tools, through the hub's own door, so it waits its turn like everybody else. Streamed, so that Stop really stops it."""
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=900); out, end = [], ""
    try:
        c.connect(); sock = c.sock; stop = lambda: sock.shutdown(2); job.on_cancel.append(stop)
        if job.cancel.is_set(): raise Cancelled()
        c.request("POST", "/v1/chat/completions", json.dumps({"model": models.chat_models()[0], "messages": [{"role": "user", "content": text}], "max_tokens": 4000, "stream": True}), {"Content-Type": "application/json"})
        r = c.getresponse()
        if r.status != 200: raise Gone((json.loads(r.read()).get("error") or {}).get("message") or "no answer")
        for l in r:
            if not l.startswith(b"data: {"): continue
            m = json.loads(l[6:])
            if "error" in m: raise Gone(str(m["error"].get("message")))
            for x in m.get("choices") or []: out.append((x.get("delta") or {}).get("content") or ""); end = x.get("finish_reason") or end
        if job.cancel.is_set(): raise Cancelled()
        if not end: raise Gone("it stopped in the middle of its answer")
        return "".join(out).strip() + ("\n\n*Cut off: its answer was too long.*" if end == "length" else "")
    except (OSError, ValueError, http.client.HTTPException) as e:
        if job.cancel.is_set(): raise Cancelled()
        raise Gone(str(e) or "no answer")
    finally: c.close()

def one(a, cwd, job, text, images):
    if a == "local": return local(job, text)
    out = []; b = make(a, cwd, None, "plan", "compare", helpers=False); b.patience = (3 if a in ("grok", "gemini") else 10) * QUIET; b.permit = lambda *x, **k: False   # nothing here may ask to change anything
    try: b.run(job, text, images, lambda k, t: out.append(t) if k == "text" else None)
    finally: b.close()
    return "".join(out).strip()

def turn(live, job, past, raw, images, emit):
    say = lambda t: emit("text", t); m = JUDGE.match(raw); last = live.extra.get("last")
    if m and last: return judge(live, job, (m.group(1) or "").lower(), last, say)
    catalog.recheck(*CLOUD); who = crew()
    off = [f"{NAMES[a]}: {limits.blocked(a)}" for a in CLOUD if settings.pick(a, "compare")["use"] and limits.blocked(a)]
    if off: say("Not taking part now: " + "; ".join(off) + ".\n\n")
    if not who: return say("Nobody is switched on for comparing. Choose them in the Agent Hub menu, under Models > Compare.")
    say("Asking " + ", ".join(title(a) for a in who) + ".\n\n"); job.say("asking " + ", ".join(NAMES[a] for a in who))
    project = live.cwd != STATE + "/empty"
    before = f"<context>\nEarlier in this chat (answers of several AIs):\n\n{past}\n</context>\n\n" if past else ""
    text = ASK.format(where="Your working folder is the user's project. If the question is about it, first open the files you need with your tools; you can read everything there. " if project else "") + before + raw
    lock, answers = threading.Lock(), {}
    def go(a):
        j = Job("compared", a, raw, live.cwd); job.on_cancel.append(j.stop); t0 = time.time(); name = title(a)
        if job.cancel.is_set(): j.stop()
        try:
            r = one(a, live.cwd, j, text if a != "local" else BLIND + (attach(live.cwd, raw) if project else "") + before + raw, images); j.end("done")
            if not r: raise Gone("it gave no answer")
            with lock: answers[a] = r; say(f"## {name}\n*{time.time() - t0:.0f} s*\n\n{r}\n\n---\n\n")
        except Cancelled: j.end("stopped")
        except Exception as e:
            j.end("failed", e); log("compare", a, repr(e))
            with lock: say(f"## {name}\n\nCould not answer: {str(e)[:300]}\n\n---\n\n")
        finally: job.on_cancel.remove(j.stop)
    ts = [threading.Thread(target=go, args=(a,), daemon=True) for a in who]
    for t in ts: t.start()
    for t in ts: t.join()
    if job.cancel.is_set(): raise Cancelled()
    live.extra = {"last": {"question": raw[:20000], "answers": answers}}
    if len(answers) > 1: say("Reply **judge** to have one of them compare the answers without knowing who wrote which, or ask the next question.")

def judge(live, job, by, last, say):
    """One provider weighs the answers under neutral letters."""
    a = by or next((x for x in (settings["reviewer"], settings["lead"]) + CLOUD if x and not limits.blocked(x)), None)
    if not a: return say("Nobody is available to judge right now.")
    why = limits.blocked(a)
    if why: return say(f"{why}.")
    ps = list(last["answers"].items()); random.shuffle(ps); letter = {chr(65 + i): p for i, (p, _) in enumerate(ps)}
    text = ("Compare these answers to the same question. You are not told who wrote which. Say where they agree, where they differ, what is wrong or missing, and which one you would follow and why. Check facts in the project if you can; change nothing. Be brief.\n\n"
            f"<question>\n{last['question']}\n</question>\n\n" + "\n\n".join(f"<answer id=\"{l}\">\n{last['answers'][p][:30000]}\n</answer>" for l, p in letter.items()))
    job.say(f"{NAMES[a]} compares the answers"); r = one(a, live.cwd, job, text, [])
    say(f"## {NAMES[a]} compared them\n\n" + ", ".join(f"{l} = {NAMES[p]}" for l, p in letter.items()) + f"\n\n{r}" + ("\n\n*One of the answers was its own; it was not told.*" if a in last["answers"] else ""))
