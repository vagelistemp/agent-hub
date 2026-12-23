"""Starts a private copy of the hub for one test: its own home folder, port, settings and stand-in programs. Nothing here reaches an installed hub,
your Hermes settings or your subscriptions. Tests in real/ use your own signed-in programs and are never run by default."""
import atexit, http.client, json, os, shutil, signal, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE); SERVICE = REPO + "/service"; REAL_HOME = os.path.expanduser("~"); sys.dont_write_bytecode = True
T = os.path.realpath(tempfile.mkdtemp(prefix="hubtest-")); H = T + "/home"; S = T + "/bin"; R = H + "/.agent-hub"; ST = R + "/state"; V = T + "/vault"; P = H + "/Projects"
atexit.register(shutil.rmtree, T, True)
for k in [k for k in os.environ if k.startswith(("HUB_", "FAKE_", "GITWORK_"))]: del os.environ[k]
for d in (P, S, V + "/Agent-Hub/logs", V + "/Agent-Hub/Projects"): os.makedirs(d)
for f in os.listdir(HERE + "/standins"): shutil.copy(f"{HERE}/standins/{f}", S)
open(H + "/.gitconfig", "w").write("[user]\n\tname = Tester\n\temail = tester@example.com\n[init]\n\tdefaultBranch = main\n")
with socket.socket() as s_: s_.bind(("127.0.0.1", 0)); PORT = s_.getsockname()[1]
json.dump({"root": R, "projects": P, "port": PORT, "label": "test.agent-hub", "notes": {"vault": V}}, open(T + "/config.json", "w"))
os.environ.update(HOME=H, HUB_CONFIG=T + "/config.json", FAKE_DIR=T,
                  **{"HUB_" + a: S + "/none" for a in ("CLAUDE", "CODEX", "GROK", "GEMINI", "HERMES")})
def use(**k): os.environ.update({"HUB_" + a.upper(): S + "/" + f for a, f in k.items()})   # use(codex="fakecodex")
def local_model():
    """Pretend that one local model is set up."""
    open(T + "/models.ini", "w").write("[tiny]\nmodel = /nowhere/tiny.gguf\n"); c = json.load(open(T + "/config.json"))
    c["local"] = {"name": "Tiny", "command": S + "/fakelocal", "models_file": T + "/models.ini"}; json.dump(c, open(T + "/config.json", "w"))
def project(name, files=None, git=True):
    d = f"{P}/{name}"; os.makedirs(d, exist_ok=True)
    for f, t in (files or {"m.py": "def add(a, b):\n    return a - b\n"}).items(): os.makedirs(os.path.dirname(f"{d}/{f}"), exist_ok=True); open(f"{d}/{f}", "w").write(t)
    if git: subprocess.run(["git", "-C", d, "init", "-q", "-b", "main"]); subprocess.run(["git", "-C", d, "add", "-A"]); subprocess.run(["git", "-C", d, "commit", "-qm", "first"])
    return d
srv = None; n = [0, 0]
def start():
    global srv, ck, ok
    srv = subprocess.Popen(["/usr/bin/python3", "-I", "-B", SERVICE + "/hub.py"], stdout=open(T + "/hub.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(100):
        time.sleep(.1)
        try:
            if req("GET", "/health")[0] == 200: break
        except OSError: assert srv.poll() is None, open(T + "/hub.log").read()
    ck, ok = open(ST + "/client.key").read(), open(ST + "/control.key").read()
    where = req("GET", "/hub/state", k=ok)[1]["guide"]; assert where == REPO + "/README.md", "this is not the hub in this folder: " + where
    threading.Thread(target=approver, daemon=True).start()
    for _ in range(50):   # until the programs were asked for their models
        if os.path.exists(ST + "/catalog.json"): break
        time.sleep(.1)
def req(m, p, b=None, k=None, h={}, raw=False):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=170); hd = dict(h)
    if k: hd["Authorization"] = "Bearer " + k
    c.request(m, p, json.dumps(b) if b is not None else None, hd); r = c.getresponse()
    return (c, r) if raw else (r.status, json.loads(r.read()))
def check(name, good, info=""): n[0] += bool(good); n[1] += 1; print("ok  " if good else "FAIL", name, "" if good else str(info)[:900], flush=True)
log = []; policy = lambda a: "once"
def approver():
    rev = 0
    while srv.poll() is None:
        try: s = req("GET", f"/hub/state?rev={rev}&wait=5", k=ok)[1]
        except Exception: return
        rev = s["rev"]
        for a in s["approvals"]:
            d = policy(a)
            if d: log.append((a["kind"], a["title"], a["detail"][:200], a["danger"], d)); req("POST", "/hub/approve", {"id": a["id"], "decision": d}, ok)
def msgs(cwd, hist): return [{"role": "system", "content": f"Never write code yourself.\nCurrent working directory: {cwd}\nx"}] + hist
def chat(model, cwd, hist, sess="s1", stream=False):
    st, r = req("POST", "/agents/v1/chat/completions", {"model": model, "messages": msgs(cwd, hist), "tools": [{}], "stream": stream}, ck, {"X-Hermes-Session": sess})
    return r["choices"][0]["message"]["content"] if st == 200 else (st, r)
U = lambda t: {"role": "user", "content": t}; A = lambda t: {"role": "assistant", "content": t}
def st(): return req("GET", "/hub/state", k=ok)[1]
def done():
    print(n[0], "of", n[1], flush=True)
    if srv and srv.poll() is None: srv.terminate(); srv.wait(20)
    if n[0] < n[1] and os.path.exists(T + "/hub.log"): print("--- hub.log\n" + open(T + "/hub.log").read()[-1500:], flush=True)
    shutil.rmtree(T, ignore_errors=True); os._exit(n[0] != n[1])
