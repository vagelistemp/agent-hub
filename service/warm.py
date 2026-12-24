"""Reads Hermes' long instructions once per chat model and keeps the result on disk, so a new chat does not wait for them again.
Also puts a chat back after a small side request (its title), because the model remembers one conversation at a time.
Everything here is a shortcut: if any step fails, the request goes to the model as it came."""
import hashlib, http.client, shutil
from core import *
import models

KEEP, SHORT, STEP = 5, 2000, 300   # saved beginnings per model (about 0.3 GB each); the shortest worth saving; the smallest gain worth saving

def same(a, b):
    """How many tokens two lists share from the start."""
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        m = (lo + hi + 1) // 2
        if a[lo:m] == b[lo:m]: lo = m
        else: hi = m - 1
    return lo

class Warm:
    def __init__(s): s.lock, s.live, s.run = threading.Lock(), None, None
    @property
    def dir(s):
        """The folder named by slot-save-path in the models file; without that line nothing is kept."""
        try: m = re.search(r"^slot-save-path\s*=\s*(/\S.*?)\s*$", open(models.INI).read(), re.M); return m.group(1).rstrip("/") if m else ""
        except OSError: return ""
    def prepare(s):
        """Before the model server starts: it needs the folder. Also clears a chat left behind by a crash."""
        if not s.dir: return
        try:
            os.makedirs(s.dir, mode=0o700, exist_ok=True)
            if os.path.exists(s.dir + "/chat.bin"): os.remove(s.dir + "/chat.bin")
        except OSError as e: log("no folder for saved instructions", repr(e))
    def post(s, path, body, wait=30):
        c = http.client.HTTPConnection("127.0.0.1", models.CHAT_PORT, timeout=wait)
        try:
            c.request("POST", path, json.dumps(body), {"Content-Type": "application/json"}); r = c.getresponse(); d = r.read()
            if r.status != 200: raise ValueError(f"{path} {r.status} {d[:200]!r}")
            return json.loads(d)
        finally: c.close()
    def slot(s, model, action, name): return s.post(f"/slots/0?action={action}", {"model": model, "filename": name})
    def tokens(s, model, b):
        text = s.post("/apply-template", dict({k: v for k, v in b.items() if k != "stream"}, model=model))["prompt"]
        return s.post("/tokenize", {"model": model, "content": text, "add_special": True, "parse_special": True})["tokens"]
    def saved(s, model, key):
        """The saved beginnings of this model, newest first."""
        out = []
        for f in os.listdir(s.dir):
            if f.startswith(key) and f.endswith(".json") and os.path.exists(f"{s.dir}/{f[:-5]}.bin"):
                try: out.append((os.path.getmtime(f"{s.dir}/{f}"), f[:-5], json.load(open(f"{s.dir}/{f}"))))
                except (OSError, ValueError): pass
        return sorted(out, reverse=True)
    def drop(s, name):
        for e in (".json", ".bin"):
            try: os.remove(f"{s.dir}/{name}{e}")
            except FileNotFoundError: pass
    def key(s, model):
        """Changes with the model's settings and with llama.cpp, because saved states only fit the same setup.
        Notes and the split between GPU and CPU do not matter: the split moves the experts, not what is saved."""
        exe = os.path.realpath(shutil.which("llama-server", path=models.PATH) or "")
        return re.sub(r"\W", "_", model) + "-" + hashlib.sha256((re.sub(r"^\s*(;.*|n-cpu-moe\s*=.*)?\n", "", open(models.INI).read(), flags=re.M) + exe).encode()).hexdigest()[:10] + "-"
    def before(s, model, raw, run):
        """Called with the lock held, before the request goes out. Returns what after() needs."""
        try:
            if not s.dir: return None
            b = json.loads(raw)
            if run != s.run: s.run, s.live = run, None
            if not b.get("tools"):   # a side request: put the open chat aside
                if not s.live: return None
                s.slot(model, "save", "chat.bin"); return "chat.bin"
            t = s.tokens(model, b); key = s.key(model); have = s.saved(model, key)
            for f in os.listdir(s.dir):
                if re.fullmatch(re.escape(key[:-11]) + r"[0-9a-f]{10}-[0-9a-f]{8}\.(json|bin)", f) and not f.startswith(key): s.drop(f.rsplit(".", 1)[0])   # from older settings
            base = max((h for h in have if same(h[2], t) == len(h[2])), key=lambda h: len(h[2]), default=None); got = len(base[2]) if base else 0
            first = not any(m.get("role") == "assistant" for m in b["messages"])
            if not first and s.live and same(s.live, t) >= max(got, min(SHORT, len(t) // 2)): s.live = t; return None   # the open chat goes on
            if base: s.slot(model, "restore", base[1] + ".bin"); os.utime(f"{s.dir}/{base[1]}.json")
            s.live = t
            if not first: return None
            # up to the line with today's date, which would make the saved part useless tomorrow
            other = [dict(m, content=m["content"].split("\nConversation started:")[0]) if isinstance(m.get("content"), str) else m for m in b["messages"] if m.get("role") == "system"] + [{"role": "user", "content": "~"}]
            end = same(s.tokens(model, dict(b, messages=other)), t); shared = max([same(h[2], t) for h in have] or [0]); began = time.time()
            if SHORT <= shared < end < shared + STEP: end = shared   # a small difference near the end: keep what stays the same
            # keep what this chat shares with earlier ones (another folder, the Terminal), then all of its own instructions
            for cut in (min(shared, end), end):
                if cut < SHORT or cut - got < STEP or 0 < end - cut < STEP: continue
                s.post("/completion", {"model": model, "prompt": t[:cut], "n_predict": 0, "cache_prompt": True}, 600)
                name = key + os.urandom(4).hex(); s.slot(model, "save", name + ".bin"); got = cut
                with open(f"{s.dir}/{name}.json", "w") as f: json.dump(t[:cut], f)
                log("kept the first", cut, "tokens for", model, round(time.time() - began), "s")
            for h in s.saved(model, key)[KEEP:]: s.drop(h[1])
        except Exception as e: s.live = None; log("no shortcut", model, repr(e)[:300])
    def after(s, model, aside):
        if not aside: return
        try: s.slot(model, "restore", aside)
        except Exception as e: s.live = None; log("chat not put back", model, repr(e)[:300])
        finally:
            try: os.remove(f"{s.dir}/{aside}")
            except OSError: pass
warm = Warm()
