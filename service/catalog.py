"""Which models and effort levels each program offers. Asked from the programs themselves (no tokens used), so new models appear by themselves."""
from core import *
PATH_ = STATE + "/catalog.json"; _busy = threading.Lock()
GOOD_AT = {  # shown in the menu and given to the team lead. General reputation and the makers' own words, not a test on this Mac.
    "claude": "Long, careful coding work: understanding a big project, refactoring, design decisions, clear writing.",
    "codex": "Well-specified coding, hard debugging, terminal work, strict reviews. Can also use the computer.",
    "gemini": "Very large inputs, pictures, video and PDFs, web page design, anything around Google's services.",
    "grok": "Fast answers and quick edits, fresh news from the web and X, a different view when others agree too easily.",
    "local": "Free and private: simple text, boilerplate, small helpers, first drafts. Not for hard problems."}
try: _d = json.load(open(PATH_))
except (OSError, ValueError): _d = {}

def models(who): return (_d.get(who) or {}).get("models") or []
def name(who, model=""):
    for m in models(who):
        if model in (m["id"], m.get("real")) and model: return m["name"]
    d = next((m["name"] for m in models(who) if m.get("default")), None)
    return model or d or NAMES[who]
def levels(who, model):
    m = next((m for m in models(who) if model in (m["id"], m.get("real"))), None) if model else next((m for m in models(who) if m.get("default")), None)
    return (m or {}).get("efforts") or []
def fit(who, model, e):
    """The nearest effort this model offers: the same, else the next lower, else the lowest."""
    have = levels(who, model)
    if not e or e in have: return e or None
    if not have: return {"none": "low", "minimal": "low", "ultra": "max"}.get(e, e) if who == "claude" else e if not models(who) else None
    rank = [x for x in EFFORTS if x in have]; lower = [x for x in rank if EFFORTS.index(x) < EFFORTS.index(e)]; return lower[-1] if lower else rank[0]
def installed(a):
    import agents; return os.path.exists(agents.PROGRAM[a])
def signed_out(a): return "signed in" in ((_d.get(a) or {}).get("problem") or "")
def recheck(*who):
    """Before giving work to someone who was not signed in: look again, they may be by now."""
    if any(signed_out(a) for a in who): refresh(15)
def why_not(a):
    import agents
    if not os.path.exists(agents.PROGRAM[a]): return f"{NAMES[a]} is not installed yet"
    return f"{NAMES[a]} is not signed in yet (run `{agents.LOGIN[a]}` once in the Terminal)" if signed_out(a) else ""
for _a in CLOUD: unready[_a] = why_not
def _best(who, *words):
    """The first model of a provider whose name has one of the words, else its own default."""
    return next((m["id"] for w in words for m in models(who) if w in m["id"].lower() and not m.get("older")), "")
SETUPS = {"cheap": ("Cheap", "Small, quick models with low effort. No advisors."), "best": ("Best", "The strongest models with high effort. Uses up limits fastest."),
          "second": ("Second opinion", "Mid-size models that ask a strong model from another company for advice.")}
def setup_picks(n):
    """Models, efforts and advisors of a one-click setup. Who is switched on stays as it is."""
    P = lambda m, e, adv="", ae="": dict({"model": m, "effort": e, "advisor_on": bool(adv)}, **({"advisor": adv, "advisor_effort": ae} if adv else {}))
    one = {"cheap": lambda: {"claude": P("sonnet", "low"), "codex": P(_best("codex", "luna"), "low"), "grok": P("", "low"), "gemini": P(_best("gemini", "flash"), "low")},
           "best": lambda: {"claude": P("opus", "high"), "codex": P("", "high"), "grok": P("", "high"), "gemini": P("", "high")},
           "second": lambda: {"claude": P("sonnet", "medium", "codex:", "high"), "codex": P(_best("codex", "sol"), "medium", "claude:opus", "high"), "grok": P("", "medium", "claude:opus", "high"), "gemini": P("", "medium", "claude:opus", "high")}}[n]()
    for a, p in one.items(): p["effort"] = fit(a, p["model"], p["effort"]) or "" if models(a) else p["effort"]
    return {a: {"solo": p, "team": p, "compare": dict(p, advisor_on=False)} for a, p in one.items()}
def setups():
    def on(n): return all(settings.pick(a, u)[k] == v for a, us in setup_picks(n).items() for u, f in us.items() for k, v in f.items())
    return [{"id": n, "name": t, "about": d, "active": on(n)} for n, (t, d) in SETUPS.items()]
def apply_setup(n):
    if n == "undo":
        if settings["picks_before"]: settings.update({"picks": settings["picks_before"], "picks_before": {}})
        return
    new = {"picks": setup_picks(n)}
    if not (settings["picks_before"] and any(x["active"] for x in setups())):   # going from one setup to the next keeps the user's own choices for undo
        new["picks_before"] = {a: {u: {k: v for k, v in f.items() if k != "use"} for u, f in us.items()} for a, us in json.loads(json.dumps(settings["picks"])).items()}
    settings.update(new)
def info():
    import agents, models as models_
    return {a: {"name": NAMES[a], "good_at": GOOD_AT[a], "installed": bool(models_.chat_models()) if a == "local" else os.path.exists(agents.PROGRAM[a]), "problem": (_d.get(a) or {}).get("problem") or "", "models": models(a), "login": agents.LOGIN.get(a, "")} for a in CLOUD + ("local",)}
def refresh(max_age=6 * 3600, only=None):
    """Ask every installed program. After a missing sign-in it looks again soon."""
    import agents
    os.makedirs(STATE + "/empty", exist_ok=True)
    if not _busy.acquire(False): return
    try:
        def one(a):
            old = _d.get(a) or {}
            if time.time() - old.get("at", 0) < (min(300, max_age) if signed_out(a) else max_age) or not os.path.exists(agents.PROGRAM[a]): return
            x = agents.KINDS[a](STATE + "/empty")
            try: ms = x.catalog(); _d[a] = {"at": time.time(), "models": ms or old.get("models") or [], "problem": ""}
            except Exception as e: _d[a] = {"at": time.time(), "models": old.get("models") or [], "problem": str(e)[:300]}; log("catalog", a, str(e)[:200])
            finally: x.close()
        ts = [threading.Thread(target=one, args=(a,), daemon=True) for a in CLOUD if only in (None, a)]
        for t in ts: t.start()
        for t in ts: t.join(60)
        with open(PATH_ + ".new", "w") as f: json.dump(_d, f)
        os.replace(PATH_ + ".new", PATH_); bump()
    finally: _busy.release()
