"""Measures how fast a local model reads and writes, on each engine that can run it. The results stay in state/speeds.json."""
import http.client, subprocess
from core import *
import models, split
from models import board, Busy

FILE, lock = STATE + "/speeds.json", threading.Lock()
TEXT = "The library keeps its books on numbered shelves, and every evening the keeper writes down what was borrowed, by whom, and when it should come back. "

def saved():
    try: d = json.load(open(FILE)); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}
def of(model):
    """Without results from another division between GPU and CPU."""
    return {e: r for e, r in (saved().get(model) or {}).items() if e != "llama" or r.get("cpu") == split.on_cpu(model)}
def keep(model, engine, r):
    with lock:
        d = saved(); d.setdefault(model, {})[engine] = r
        with open(FILE + ".new", "w") as f: json.dump(d, f, indent=1)
        os.replace(FILE + ".new", FILE)
    bump()
def battery():
    try: return "Battery Power" in subprocess.run(["/usr/bin/pmset", "-g", "batt"], stdout=subprocess.PIPE, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired): return False

def measure(job, port, model):
    """Through the hub's own door, like any other request. The text starts differently each time, so nothing is remembered from before."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=300); first = None; use = {}
    ask = f"Note {uuid.uuid4().hex}. " + TEXT * 50 + "\n\nWrite a Python class for such a library, with methods to lend a book, take it back and list what is late. Code only."
    began = time.time()
    try:
        c.request("POST", "/v1/chat/completions", json.dumps({"model": model, "messages": [{"role": "user", "content": ask}], "max_tokens": 300, "stream": True, "stream_options": {"include_usage": True}}), {"Content-Type": "application/json"})
        r = c.getresponse()
        if r.status != 200: raise Busy("The model did not answer: " + r.read().decode("utf-8", "replace")[:200])
        for l in r:
            if job.cancel.is_set(): raise Cancelled()
            if not l.startswith(b"data: ") or b"[DONE]" in l: continue
            d = json.loads(l[6:]); use = d.get("usage") or use
            if first is None and any(x.get("delta", {}).get(k) for x in d.get("choices", []) for k in ("content", "reasoning_content")): first = time.time()
    finally: c.close()
    end = time.time(); n, m = use.get("completion_tokens", 0), use.get("prompt_tokens", 0)
    if not first or n < 20 or end <= first: raise Busy("The model wrote too little to measure.")
    return {"write": round((n - 1) / (end - first), 1), "read": round(m / max(first - began, .01)), "at": time.time(), "battery": battery(), "cpu": split.on_cpu(model)}

def start(model, port):
    if board.active or board.switching or Job.live: raise Busy("Something is working now. Try the speed test when it is finished.")
    job = Job("speed", "speed", models.title(model)); threading.Thread(target=run, args=(job, model, port), daemon=True).start()
def run(job, model, port):
    before, wrong, good = board.model, [], []
    try:
        for e in models.engines(model):
            name = models.ENGINES[e]; job.say("loading on " + name)
            try:
                with models.forced(model, e):
                    board.load(model)
                    if job.cancel.is_set(): raise Cancelled()
                    job.say("measuring on " + name); r = measure(job, port, model)
                keep(model, e, r); good.append(f"{name}: writes {r['write']:.0f}, reads {r['read']} tokens per second")
            except (Busy, OSError, ValueError, http.client.HTTPException, subprocess.TimeoutExpired) as x: log("speed test", model, e, repr(x)); wrong.append(f"{name}: {x}")
        job.end("done" if good else "failed", ". ".join(good + wrong))
    except Cancelled: job.end("stopped")
    except Exception as x: job.end("failed", x)
    finally:
        try: board.load(before) if before else board.unload(True)
        except (Busy, subprocess.TimeoutExpired) as x: log("after the speed test", repr(x))
