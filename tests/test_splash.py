"""Splash, the optional faster engine: started and stopped by the hub, never beside another model, with the usual server as the backup."""
from harness import *
import harness
use(); local_model(); c = json.load(open(T + "/config.json")); ports = []
for _ in range(2):
    x = socket.socket(); x.bind(("127.0.0.1", 0)); ports.append((x, x.getsockname()[1]))
for x, _ in ports: x.close()
LP, SP = ports[0][1], ports[1][1]; open(T + "/only.gguf", "wb").write(b"x" * 1000)
c["local"].update(command=S + "/fakellama", port=LP, splash_command=S + "/fakesplash", splash_port=SP,
                  splash={"tiny": {"model": "someone/Tiny-GGUF:Q4", "sampling": {"top_k": 20}}, "only": {"model": T + "/only.gguf", "draft": T + "/draft", "context": 70000, "effort": "low"}})
json.dump(c, open(T + "/config.json", "w")); atexit.register(lambda: (subprocess.run([S + "/fakellama", "stop"], stdout=-3), subprocess.run(["/usr/bin/pkill", "-9", "-f", S + "/fakesplash"]))); start()
def up(port):
    try: socket.create_connection(("127.0.0.1", port), 1).close(); return True
    except OSError: return False
def ask(m, q="hi"): s_, r = req("POST", "/v1/chat/completions", {"model": m, "messages": [U(q)], "tools": [{}]}); return r["choices"][0]["message"]["content"] if s_ == 200 else (s_, str(r))
info = lambda n: next(m for m in st()["models"] if m["name"] == n); args = lambda: json.load(open(T + "/splash.json")); has = lambda *w: " ".join(w) in " ".join(args())
l = req("GET", "/v1/models")[1]["data"]; check("both models are offered, with their context", {m["id"]: m["context_length"] for m in l} == {"tiny": 65536, "only": 70000}, l)
check("nothing runs before it is needed", not up(SP) and not up(LP)); r = ask("tiny"); check("the model answers on Splash", r == "fast" and up(SP) and not up(LP), r)
check("a name on Hugging Face is used offline", has("--model someone/Tiny-GGUF:Q4") and has("--offline") and has("--sampling-default top_k=20") and has("--host 127.0.0.1"), args())
check("the menu says so", info("tiny")["runs"] == "splash" and not info("tiny")["can_split"], info("tiny")); check("the chat cache is private", os.stat(R + "/splash-cache").st_mode & 0o77 == 0)
r = ask("only"); check("a model without a backup, from files", r == "fast" and has("--model-dir " + T + "/only.gguf") and has("--draft-model " + T + "/draft") and has("--max-context 70000") and has("--default-reasoning-effort low"), (r, args()))
req("POST", "/hub/model", {"name": None}, harness.ok); time.sleep(1.5); check("it can be unloaded", not up(SP) and st()["loaded"] is None)
ask("tiny"); r = ask("tiny", "die"); check("when it dies the request fails", r[0] == 502, r); r = ask("tiny"); check("and the backup answers the next one", r != "fast" and r[0] != 502 and up(LP) and not up(SP), r)
check("the menu shows the backup", info("tiny")["runs"] == "gguf"); r = ask("only"); check("other models still use Splash, one at a time", r == "fast" and up(SP) and not up(LP), r)
open(T + "/nosplash", "w").close(); req("POST", "/hub/model", {"name": None}, harness.ok); time.sleep(1.5); r = ask("only"); check("without a backup the reason is told", r[0] == 503 and "not enough free memory" in r[1], r); os.remove(T + "/nosplash"); r = ask("only"); check("and the next try works", r == "fast", r)
harness.srv.send_signal(9); harness.srv.wait(); check("a crash of the hub leaves it running", up(SP)); start(); check("the next start of the hub cleans it up", not up(SP))
ask("tiny"); r = ask("tiny", "error"); check("an error is passed on", r[0] == 503, r); r = ask("tiny"); check("then the backup answers", r != "fast" and up(LP) and not up(SP), r)
open(T + "/nosplash", "w").close(); harness.srv.terminate(); harness.srv.wait(30); check("quitting stops everything", not up(SP) and not up(LP)); start(); r = ask("tiny"); check("when it cannot start the backup answers at once", isinstance(r, str) and r != "fast" and up(LP), r)
done()
