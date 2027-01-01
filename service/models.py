"""The local models: one in memory at a time, unloaded when idle. Also makes pictures, which need the memory for themselves."""
import contextlib, glob, http.client, shutil, subprocess
from core import *
import apple, split, splash

from config import AI, IMG, INI, MLX, PATH
MAIN_PORT, CHAT_PORT = config.C["local"]["mlx_port"], config.C["local"]["port"]   # nothing here runs unless a local model is set up

def file_models():
    if not AI: return []
    try: return [n for n in re.findall(r"^\[([^\]*]+)\]", open(INI).read(), re.M)]
    except OSError: return []
def chat_models():
    """Also those that only Splash runs; they have no backup."""
    l = file_models(); return l + [n for n in splash.names() if n not in l]
def mlx_models():
    if not AI or not MLX: return []
    try: return sorted(n for n in os.listdir(MLX) if os.path.exists(f"{MLX}/{n}/config.json"))
    except OSError: return []
def everything(): return mlx_models() + chat_models() + ([apple.NAME] if apple.available() else [])

# ---- which program runs a model
ENGINES = {"splash": "Splash", "llama": "llama.cpp", "mlx": "MLX", "npu": "Apple"}
def words(model):
    """Its name and a few words for the app, from "titles" in the settings file."""
    t = config.C["local"]["titles"]; t = t.get(model) if isinstance(t, dict) else None
    l = [str(x) for x in t] if isinstance(t, list) else [t] if isinstance(t, str) else ["Apple's model", "Quick questions, on the NPU"] if model == apple.NAME else []
    return (l + ["", ""])[0] or model, (l + ["", ""])[1]
def title(model): return words(model)[0]
_force = {}   # only while a speed test runs
def engines(model):
    """The engines that can run it. With two, the first is the faster one and the other its backup."""
    if model == apple.NAME: return ["npu"]
    if model in mlx_models(): return ["mlx"]
    return [e for e, l in (("splash", splash.names()), ("llama", file_models())) if model in l]
def choice(model):
    if model in _force: return _force[model]
    c = settings["engines"].get(model, "auto"); return c if c in engines(model) else "auto"
def engine(model):
    """The engine for the next start."""
    l, c = engines(model), choice(model)
    if c != "auto": return c
    return "llama" if len(l) > 1 and splash.resting(model) else l[0] if l else ""
@contextlib.contextmanager
def forced(model, e):
    _force[model] = e
    try: yield
    finally: _force.pop(model, None)
def choose(model, e):
    if e != "auto" and e not in engines(model): raise ValueError(f"{title(model)} cannot run on that engine")
    splash.failed.pop(model, None); settings.update({"engines": dict(settings["engines"], **{model: e})})

def about(model):
    """Where the model runs, for the menu."""
    import speed
    on = board.engine if board.model == model else engine(model); e = engines(model); rest = splash.failed.get(model, 0) + splash.REST
    more = {"title": title(model), "about": words(model)[1], "engines": e, "choice": choice(model), "engine": on, "speeds": speed.of(model), "page": on in ("splash", "llama"),
            "backup_until": rest if on == "llama" and len(e) > 1 and choice(model) == "auto" and rest > time.time() else None}
    return dict(where(model, on), **more)
def where(model, on):
    if model == apple.NAME: return {"runs": "npu"}
    if model in mlx_models():
        try: c = json.load(open(f"{MLX}/{model}/config.json"))
        except (OSError, ValueError): c = {}
        return {"runs": "gpu", "layers": (c.get("text_config") or c).get("num_hidden_layers") or 0}
    if on == "splash": return dict(split.info(model), runs="splash", can_split=False, split="", later=False)
    return dict(split.info(model), runs="gguf", later=board.model == model and board.split != split.on_cpu(model))
def tool_env(**more): return dict({k: v for k, v in os.environ.items() if not k.startswith("HUB_")}, PATH=PATH, **more)
def ai(*args, ini=None):
    if not AI: return 0, "no model running"
    r = subprocess.run([AI, *args], env=tool_env(**({"AI_CHAT_INI": ini} if ini else {})), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=240)
    return r.returncode, r.stdout.strip()
def get(port, path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try: c.request("GET", path); r = c.getresponse(); return json.loads(r.read()) if r.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException): return None
    finally: c.close()
def size_gb(model):
    """Rough memory the model needs, from its files."""
    if model == apple.NAME: return 2.0
    try:
        if model in mlx_models(): return sum(os.path.getsize(f"{MLX}/{model}/{f}") for f in os.listdir(f"{MLX}/{model}")) / 1e9 + 1.0
        if model in file_models(): m = re.search(r"^\[" + re.escape(model) + r"\][^\[]*?^model[ \t]*=[ \t]*(\S[^\n]*)$", open(INI).read(), re.M | re.S); f = os.path.expanduser(m.group(1).strip()) if m else ""
        else: f = splash.file(model)
        parts = glob.glob(re.sub(r"-00001-of-", "-*-of-", glob.escape(f))) if f else []
        return sum(map(os.path.getsize, parts)) / 1e9 + 1.0 if parts else 0
    except OSError: return 0
def memory():
    """(percent available, GB available) as macOS reports it."""
    try:
        p = int(re.search(r"percentage: (\d+)", subprocess.run(["/usr/bin/memory_pressure", "-Q"], stdout=subprocess.PIPE, text=True, timeout=5).stdout).group(1))
        return p, round(p / 100 * TOTAL, 1)
    except (AttributeError, OSError, subprocess.TimeoutExpired): return None, None
TOTAL = int(subprocess.run(["/usr/sbin/sysctl", "-n", "hw.memsize"], stdout=subprocess.PIPE, text=True).stdout or 0) / 2**30
def picture_running(): return subprocess.run(["/usr/bin/pgrep", "-f", "bin/mflux-(generate|upscale)"], stdout=subprocess.DEVNULL).returncode == 0

class Busy(Exception): pass

class Board:
    """Requests for the loaded model share it; a request for another model waits for them to finish."""
    def __init__(s): s.cv, s.model, s.active, s.switching, s.used, s.picture = threading.Condition(), None, 0, False, time.time(), False; s.starts, s.prepare, s.split = 0, lambda: None, 0; s.engine = s.choice = ""; s.seen = None
    def port(s): return MAIN_PORT if s.model in mlx_models() else splash.PORT if s.engine == "splash" else CHAT_PORT
    def ready(s):
        if s.model is None: return False
        if s.engine == "splash": return splash.ready(s.model)
        if s.model == apple.NAME: return apple.ready()
        if s.model in mlx_models(): return s.model in {m["id"] for m in (get(MAIN_PORT, "/v1/models") or {}).get("data", [])}
        ids = {m["id"]: m.get("status", {}).get("value") for m in (get(CHAT_PORT, "/models") or {}).get("data", [])}
        return ids.get(s.model) == "loaded" and set(ids) == set(file_models())
    def acquire(s, model):
        with s.cv:
            while s.switching or (s.active and s.model != model):
                if s.picture: raise Busy("A picture is being made. Try again when it is finished.")
                s.cv.wait(5)
            if s.active: s.active += 1; return
            s.switching = True
        bump()
        try:
            if s.model != model or s.old(model) or not s.ready(): s.switch(model)
        except BaseException:
            with s.cv: s.model, s.switching = None, False; s.cv.notify_all()
            bump(); raise
        with s.cv: s.active, s.switching, s.used = 1, False, time.time(); s.cv.notify_all()
        bump()
    def old(s, model):
        """Loaded, but not in the way it is now wanted. A backup stays until the model is next loaded, so a chat is not interrupted to try Splash again."""
        if s.engine == "llama" and s.split != split.on_cpu(model): return True
        return s.engine != engine(model) and (s.choice != choice(model) or s.engine == "splash")
    def release(s):
        with s.cv: s.active -= 1; s.used = time.time(); s.cv.notify_all()
        bump()
    def switch(s, model):
        if picture_running(): raise Busy("A picture is being made. Try again when it is finished.")
        s.check_pages(); t = time.time(); log("loading", model); apple.stop(); splash.stop(); s.engine, s.choice, s.seen = "", choice(model), None; want = engine(model); code, out = ai("status")
        if out != "no model running":
            code, out = ai("stop")
            if code: raise Busy("The previous model did not stop: " + out)
        if model == apple.NAME:
            if not apple.start(): raise Busy("Apple's model did not start. Is Apple Intelligence switched on in System Settings?")
            s.model, s.split, s.engine = model, 0, want; log(model, "ready"); return
        if want == "splash":
            s.starts += 1; why = splash.start(model)
            if not why: s.model, s.split, s.engine = model, 0, "splash"; log(model, "ready on Splash after", round(time.time() - t), "s"); return
            if s.choice != "auto" or engines(model) == ["splash"]: raise Busy(f"{title(model)} did not start on Splash. It may need more free memory: close big apps and try again." + (" Or set its engine to Automatic, which has a backup." if len(engines(model)) > 1 else "") + f" Splash says: {why}")
            splash.give_up(model, why); t = time.time()
        s.starts += 1; s.prepare(); s.split = split.on_cpu(model)
        code, out = ai("start", "main") if model in mlx_models() else ai("start", model, ini=INI)
        if code: ai("stop"); raise Busy(f"{model} did not start: {out}")
        s.model, s.engine = model, "mlx" if model in mlx_models() else "llama"; log(model, "ready after", round(time.time() - t), "s")
    def page_use(s):
        """Changes whenever a chat page, which does not go through the hub, uses the loaded model."""
        if s.engine == "splash": r = splash.status().get("requests") or {}; return r.get("submitted")
        if s.engine == "llama": return [x.get("id_task") for x in get(CHAT_PORT, "/slots?model=" + s.model) or []]
    def check_pages(s):
        """Do not cut off an answer being written in a chat page."""
        for i in range(6):   # an answer that was just stopped needs a moment to end
            if s.engine != "splash" or not splash.status().get("active_requests"): break
            if i < 5: time.sleep(1)
        else: raise Busy("The chat page is writing an answer. Try again when it is finished.")
        for m in (get(CHAT_PORT, "/models") or {}).get("data", []) if AI else []:
            if m.get("status", {}).get("value") == "loaded" and any(x.get("is_processing") for x in get(CHAT_PORT, "/slots?model=" + m["id"]) or []):
                raise Busy("The chat page is writing an answer. Try again when it is finished.")
    def load(s, model): s.acquire(model); s.release()
    def unload(s, force=False):
        if not force and s.model and not s.active and not s.switching:
            now = s.page_use()
            if now != s.seen: s.seen, s.used = now, time.time()
        with s.cv:
            if s.model is None or s.switching or (not force and (s.active or time.time() - s.used < settings["idle_min"] * 60)): return
            s.switching = True
        try:
            if s.model == apple.NAME: apple.stop(); log("unloading", s.model)
            elif s.engine == "splash": log("unloading", s.model); splash.stop()
            elif s.ready(): log("unloading", s.model, ai("stop")[1])
        finally:
            with s.cv: s.model, s.switching = None, False; s.cv.notify_all()
            bump()
    def borrow(s, job):
        """Free the memory for a picture; give_back() ends it."""
        with s.cv:
            end = time.time() + 90
            while s.switching or s.active:
                if s.picture: raise Busy("Another picture is being made. Try again when it is finished.")
                if time.time() > end or job.cancel.is_set(): raise Busy("The local model is still writing. Try again when it is finished.")
                s.cv.wait(1)
            s.switching = s.picture = True
        bump()
        try:
            if picture_running(): raise Busy("A picture is already being made. Try again when it is finished.")
            s.check_pages(); apple.stop(); splash.stop()
            if ai("status")[1] != "no model running":
                code, out = ai("stop")
                if code: raise Busy("The local model did not stop: " + out)
            s.model = None
        except BaseException: s.give_back(); raise
    def give_back(s):
        with s.cv: s.switching = s.picture = False; s.cv.notify_all()
        bump()
board = Board()

SIZES = {"square": (1024, 1024), "landscape": (1184, 896), "portrait": (896, 1184), "wide": (1344, 768), "tall": (768, 1344)}
def make_picture(prompt, aspect="square", image=None, out_dir=None, holder=None):
    """Returns the path of the new picture. `image` is a local file to edit."""
    prompt = " ".join(str(prompt).split())[:3000]
    if not IMG: raise Busy("No picture program is set up. The guide explains how to add one.")
    if not prompt or prompt.startswith("-"): raise Busy("The picture needs a description.")
    if image and not os.path.isfile(image): raise Busy(f"The picture to edit was not found: {image}")
    job = Job("image", "image", prompt)
    if holder is not None: holder.append(job)
    try:
        board.borrow(job)
        try:
            w, h = SIZES.get(aspect, SIZES["square"]); gb = memory()[1] or 0
            bits = settings["image_bits"] if settings["image_bits"] != "auto" else ("8" if gb >= 11 else "4")
            a = [IMG, prompt] + (["--image-paths", image] if image else ["--width", str(w), "--height", str(h)])
            env = tool_env(IMG_BITS=bits, PYTHONUNBUFFERED="1"); saved, last = None, ""
            p = subprocess.Popen(a, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
            job.on_cancel.append(lambda: p.poll() is None and os.killpg(p.pid, 15)); job.say("loading the picture model"); buf = b""
            while True:
                c = p.stdout.read1(4096)
                if not c: break
                *lines, buf = re.split(rb"[\r\n]", buf + c)
                for l in lines:
                    l = l.decode("utf-8", "replace").strip()
                    if l: last = l
                    m = re.search(r"\b(\d+)/(\d+)\b", l)
                    if m and "%" in l: job.say(f"step {m.group(1)} of {m.group(2)}")
                    if l.startswith("saved "): saved = l[6:]
            if buf.startswith(b"saved "): saved = buf[6:].decode().strip()
            if p.wait() or not saved:
                if job.cancel.is_set(): raise Cancelled()
                raise Busy("The picture was not made: " + last[:300])
            if out_dir: os.makedirs(out_dir, exist_ok=True); saved = shutil.move(saved, out_dir)
        finally: board.give_back()
        job.files = [saved]; job.end("done", saved); return saved
    except Cancelled: job.end("stopped"); raise Busy("The picture was stopped.")
    except Exception as e: job.end("failed", e); raise
