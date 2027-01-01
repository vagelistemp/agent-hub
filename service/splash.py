"""Splash (github.com/incoai/splash), a faster engine for some models on Apple silicon. Used for the models listed under "splash" in the settings file.
A model of the same name in the models file is its backup: when Splash does not start or gives an error, that one answers."""
import http.client, shutil, subprocess
from core import *

L = config.C["local"]; MODELS = L["splash"] if isinstance(L["splash"], dict) else {}
PORT, REST, LOG, PID, CACHE = L["splash_port"], 1800, config.ROOT + "/logs/splash.log", STATE + "/splash.pid", config.ROOT + "/splash-cache"
failed = {}   # model -> when it last went wrong; the backup answers for REST seconds after that

def exe(): return config.path(L["splash_command"]) or shutil.which("splash", path=config.PATH) or ""
def names(): return [n for n, m in MODELS.items() if isinstance(m, dict) and m.get("model")] if os.path.exists(exe()) else []
def resting(model): return time.time() - failed.get(model, -REST) < REST
def give_up(model, why): failed[model] = time.time(); log("Splash rests for", model, "for", REST // 60, "minutes:", str(why)[:300])
def file(model):
    """The model's file on this Mac, or nothing when it is a name on Hugging Face."""
    m = str(MODELS[model]["model"]); return config.path(m) if m[:1] in "/~" else ""
def context(model): return (MODELS.get(model) or {}).get("context") or 65536
def args(model):
    m, f = MODELS[model], file(model); a = [exe(), "serve", "--model", "local/" + re.sub(r"[^\w.-]", "-", model) if f else str(m["model"]), "--served-model-name", model, "--announce-served-name"]
    a += ["--model-dir", f] if f else ["--offline"]   # a model from Hugging Face is downloaded by hand first
    if m.get("draft"): a += ["--draft-model", config.path(m["draft"]) if str(m["draft"])[:1] in "/~" else str(m["draft"])]
    a += ["--host", "127.0.0.1", "--port", str(PORT), "--language-only", "--max-context", str(context(model)), "--idle-release", "off"]
    a += ["--max-cache-disk", "0"] if str(L["splash_cache"]) in ("0", "off", "") else ["--persistent-cache", "--cache-dir", CACHE, "--max-cache-disk", str(L["splash_cache"])]
    if m.get("effort"): a += ["--default-reasoning-effort", str(m["effort"])]
    for k, v in (m.get("sampling") or {}).items(): a += ["--sampling-default", f"{k}={v}"]
    return a + [str(x) for x in m.get("more") or []]
def get(path):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    try: c.request("GET", path); r = c.getresponse(); return r.status, r.read()
    except (OSError, http.client.HTTPException): return 0, b""
    finally: c.close()
def ready(model):
    try: return get("/ready")[0] == 200 and any(m.get("id") == model for m in json.loads(get("/v1/models")[1]).get("data", []))
    except ValueError: return False
def status():
    """What Splash is doing, also for its chat page, which does not go through the hub."""
    try: d = json.loads(get("/status")[1]); return d if isinstance(d, dict) else {}
    except ValueError: return {}
def start(model):
    """Returns nothing when it is ready, else what went wrong."""
    stop()
    if get("/ready")[0]: return f"port {PORT} is used by another program"
    os.makedirs(os.path.dirname(LOG), exist_ok=True); os.makedirs(CACHE, mode=0o700, exist_ok=True)
    try:
        with open(LOG, "w") as out: p = subprocess.Popen(args(model), env=dict(os.environ, PATH=config.PATH, HF_HUB_OFFLINE="1"), stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
    except OSError as e: return str(e)
    with open(PID, "w") as f: f.write(str(p.pid))
    for _ in range(800):
        if p.poll() is not None: break
        if ready(model): return ""
        time.sleep(.25)
    stop(); last = [l.strip() for l in open(LOG, errors="replace") if l.strip()]; return last[-1][:300] if last else "it ended without a message"
def stop():
    """Also finds one that an earlier run of the hub left behind."""
    try: pid = int(open(PID).read())
    except (OSError, ValueError): return
    alive = lambda: "splash" in subprocess.run(["/bin/ps", "-p", str(pid), "-o", "stat=,command="], stdout=subprocess.PIPE, text=True).stdout.lower()
    try: done = os.waitpid(pid, os.WNOHANG)[0] == pid
    except OSError: done = False
    for sig, tries in ((15, 80), (9, 20)):   # a clean stop saves the open chats, which takes a few seconds
        if done or not alive(): break
        try: os.kill(pid, sig)
        except OSError: break
        for _ in range(tries):
            try: done = os.waitpid(pid, os.WNOHANG)[0] == pid
            except OSError: pass
            if done or not alive(): break
            time.sleep(.25)
    try: os.remove(PID)
    except OSError: pass
