"""Choosing the engine of a local model, the speed test, and the engines' own chat pages."""
from harness import *
import harness
use(); local_model(); c = json.load(open(T + "/config.json")); ports = []
for _ in range(2):
    x = socket.socket(); x.bind(("127.0.0.1", 0)); ports.append((x, x.getsockname()[1]))
for x, _ in ports: x.close()
LP, SP = ports[0][1], ports[1][1]; open(T + "/tiny.gguf", "wb").truncate(3_000_000_000); open(T + "/models.ini", "w").write(f"[tiny]\nmodel = {T}/tiny.gguf\nngl = 99\n; a note\nub = 512\n")
c["local"].update(command=S + "/fakellama", port=LP, splash_command=S + "/fakesplash", splash_port=SP, titles={"tiny": ["Tiny One", "For small things"]},
                  splash={"tiny": {"model": "someone/Tiny-GGUF:Q4"}, "only": {"model": "someone/Only-GGUF:Q4"}})
json.dump(c, open(T + "/config.json", "w")); atexit.register(lambda: (subprocess.run([S + "/fakellama", "stop"], stdout=-3), subprocess.run(["/usr/bin/pkill", "-9", "-f", S + "/fakesplash"]))); start()
def up(port):
    try: socket.create_connection(("127.0.0.1", port), 1).close(); return True
    except OSError: return False
def ask(m, q="hi"): s_, r = req("POST", "/v1/chat/completions", {"model": m, "messages": [U(q)], "tools": [{}]}); return r["choices"][0]["message"]["content"] if s_ == 200 else (s_, str(r))
def post(p, **b): return req("POST", "/hub/" + p, b, harness.ok)
def wait(f):
    for _ in range(100):
        s_ = st()
        if not s_["switching"] and f(s_): return True
        time.sleep(.1)
def info(n): return next(m for m in st()["models"] if m["name"] == n)
i = info("tiny"); check("the app gets the name, a few words and the engines", (i["title"], i["about"], i["engines"], i["choice"], i["engine"]) == ("Tiny One", "For small things", ["splash", "llama"], "auto", "splash"), i)
check("the size is read, also with more lines below", i["gb"] == 4.0, i["gb"]); i = info("only"); check("without a name it keeps its own", (i["title"], i["engines"]) == ("only", ["splash"]), i)
check("engines it does not have are refused", post("engine", name="only", engine="llama")[0] == 400 and post("engine", name="tiny", engine="x")[0] == 400 and post("engine", name="nobody", engine="auto")[0] == 404)
check("the chat key may not choose", req("POST", "/hub/engine", {"name": "tiny", "engine": "llama"}, harness.ck)[0] in (401, 403))
check("automatic is Splash", ask("tiny") == "fast" and up(SP)); post("engine", name="tiny", engine="splash"); time.sleep(.3); check("naming the engine in use loads nothing again", not st()["switching"] and up(SP))
post("engine", name="tiny", engine="llama"); check("an idle model moves at once", wait(lambda s: info("tiny")["engine"] == "llama" and s["loaded"] == "tiny") and up(LP) and not up(SP)); r = ask("tiny"); check("and answers there", isinstance(r, str) and r != "fast", r)
harness.srv.terminate(); harness.srv.wait(30); start(); check("the choice is kept", info("tiny")["choice"] == "llama" and info("tiny")["engine"] == "llama")
# ---- when Splash does not start
open(T + "/nosplash", "w").close(); post("engine", name="tiny", engine="splash"); r = ask("tiny"); check("only Splash: a message that names the way out, no backup", r[0] == 503 and "Automatic" in r[1] and not up(LP), r)
post("engine", name="tiny", engine="auto"); r = ask("tiny"); i = info("tiny"); check("automatic: the backup answers, and the app knows until when", isinstance(r, str) and r != "fast" and i["engine"] == "llama" and i["backup_until"] > time.time(), (r, i))
os.remove(T + "/nosplash"); ask("tiny"); check("the chat stays on the backup", info("tiny")["engine"] == "llama"); post("engine", name="tiny", engine="splash"); check("choosing Splash tries it at once", wait(lambda s: info("tiny")["engine"] == "splash" and s["loaded"] == "tiny") and ask("tiny") == "fast")
post("engine", name="tiny", engine="auto")
# ---- chat pages
s_, r = post("chat", name="tiny"); check("the chat page is the engine's own", r.get("url") == f"http://127.0.0.1:{SP}/", r); check("unknown models have none", post("chat", name="nobody")[0] == 404)
open(T + "/page", "w").close(); r = ask("only"); check("an answer in the chat page is not cut off", r[0] == 503 and "chat page" in r[1] and up(SP), r); os.remove(T + "/page"); check("afterwards the change works", ask("only") == "fast")
# ---- speed
check("speed test starts", post("speed", name="tiny")[0] == 200); check("one at a time", post("speed", name="only")[0] == 409); wait(lambda s: not s["jobs"]); v = info("tiny")["speeds"]
check("both engines are measured", set(v) == {"splash", "llama"} and v["splash"]["write"] > v["llama"]["write"] > 5 and v["llama"]["read"] > 0, v); check("the earlier model is back", wait(lambda s: s["loaded"] == "only")); check("the choice is as before", info("tiny")["choice"] == "auto")
h = st()["recent"][0]; check("it is in the history", (h["kind"], h["status"], h["title"]) == ("speed", "done", "Tiny One") and "Splash: writes" in h["note"], h)
post("model", name=None); wait(lambda s: s["loaded"] is None); open(T + "/nosplash", "w").close(); post("speed", name="only"); wait(lambda s: not s["jobs"]); h = st()["recent"][0]; check("a failed test says why", h["status"] == "failed" and "not enough free memory" in h["note"], h)
check("unknown models are refused", post("speed", name="nobody")[0] == 404)
done()
