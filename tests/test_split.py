"""Three ways to divide a local model between GPU and CPU, and Apple's model, which never runs beside another one."""
import struct
from harness import *
import harness
def gguf(path, *pairs):
    s = lambda t: struct.pack("<Q", len(t)) + t.encode(); body = b""
    for k, v in pairs: body += s(k) + (struct.pack("<I", 8) + s(v) if isinstance(v, str) else struct.pack("<IIQ", 9, 8, len(v)) + b"".join(map(s, v)) if isinstance(v, list) else struct.pack("<II", 4, v))
    open(path, "wb").write(b"GGUF" + struct.pack("<IQQ", 3, 0, len(pairs)) + body)
gguf(T + "/moe.gguf", ("general.architecture", "x"), ("tags", ["a", "bb"]), ("x.block_count", 41), ("x.expert_count", 256), ("x.nextn_predict_layers", 1), ("tokenizer.ggml.tokens", ["a"] * 9)); gguf(T + "/plain.gguf", ("x.block_count", 32))
D = T + "/prompts"; INI = f"; my notes\n[*]\nslot-save-path = {D}\n\n[tiny]\nmodel = {T}/moe.gguf\n; a note\nn-cpu-moe = 5\n\n[plain]\nmodel = {T}/plain.gguf\n\n[other]\nmodel = {T}/moe.gguf\n"
use(); local_model(); open(T + "/models.ini", "w").write(INI); os.chmod(T + "/models.ini", 0o600); c = json.load(open(T + "/config.json")); ports = []
for _ in range(2):
    x = socket.socket(); x.bind(("127.0.0.1", 0)); ports.append((x, x.getsockname()[1]))
for x, _ in ports: x.close()
LP, FP = ports[0][1], ports[1][1]; c["local"].update(command=S + "/fakellama", port=LP, apple=True, apple_command=S + "/fakefm", apple_port=FP); json.dump(c, open(T + "/config.json", "w"))
atexit.register(lambda: (subprocess.run([S + "/fakellama", "stop"], stdout=-3), subprocess.run(["/usr/bin/pkill", "-f", S + "/fakefm"]))); start()
def up(port):
    try: socket.create_connection(("127.0.0.1", port), 1).close(); return True
    except OSError: return False
def ask(m, *hist, **k): s_, r = req("POST", "/v1/chat/completions", dict(k, model=m, messages=[{"role": "system", "content": "RULES " * 3000}] + list(hist))); return r["choices"][0]["message"]["content"] if s_ == 200 else (s_, r)
def runs_with(): h = http.client.HTTPConnection("127.0.0.1", LP, timeout=5); h.request("GET", "/models"); return json.loads(h.getresponse().read())["data"][0]["moe"]
def pick(m, mode): r = req("POST", "/hub/split", {"name": m, "mode": mode}, harness.ok)[0]; time.sleep(1.5); return r
info = lambda n: next(m for m in st()["models"] if m["name"] == n); file = lambda: open(T + "/models.ini").read()
a = info("tiny"); check("layers are read from the file, without the guessing layer", (a["layers"], a["cpu"], a["can_split"]) == (40, 5, True), a); check("a number set by hand matches no mode", a["split"] == "")
check("a model without experts only shows its layers", (info("plain")["layers"], info("plain")["can_split"]) == (32, False)); check("and cannot be divided", pick("plain", "cpu") == 400 and file() == INI)
check("unknown modes and models are refused", pick("tiny", "x") == 400 and pick("nobody", "cpu") == 404 and file() == INI); check("the chat key may not change it", req("POST", "/hub/split", {"name": "tiny", "mode": "cpu"}, harness.ck)[0] in (401, 403) and file() == INI)
got = [(pick("tiny", m), info("tiny")["cpu"], info("tiny")["split"]) for m in ("gpu", "balanced", "cpu")]; check("three modes: 16, 28 and 40 of 40", got == [(200, 16, "gpu"), (200, 28, "balanced"), (200, 40, "cpu")], got)
check("only that line changed", file() == INI.replace("n-cpu-moe = 5", "n-cpu-moe = 40"), file()); check("the file keeps its permissions", os.stat(T + "/models.ini").st_mode & 0o777 == 0o600)
check("a model not in use stays asleep", not up(LP)); ask("tiny", U("hi")); check("it starts with the mode", runs_with() == ["40"], runs_with())
pick("tiny", "balanced"); check("an idle model is loaded again at once", runs_with() == ["28"] and not info("tiny")["later"], runs_with())
pick("other", "gpu"); check("a model without the line gets it, others keep theirs", info("other")["cpu"] == 16 and info("tiny")["cpu"] == 28 and "[other]\nn-cpu-moe = 16\n" in file(), file())
# ---- Apple's model
long = [U("old " * 9000), A("noted"), U("my cat is Miso"), A("nice"), U("hello")]
r = ask("apple-npu", *long, tools=[{"x": 1}]); sent = json.load(open(T + "/fm.json")); check("Apple's model answers", r == "Hello there", r)
check("it gets the chat without Hermes' instructions, tools or old parts", "RULES" not in json.dumps(sent) and "tools" not in sent and [m["content"] for m in sent["messages"][1:]] == ["my cat is Miso", "nice", "hello"], str(sent)[:300]); check("it stays on this Mac", sent["model"] == "system")
check("the other model was unloaded first", up(FP) and not up(LP)); check("a refusal is told in plain words", "declined" in ask("apple-npu", U("forbidden"))); check("so is a text that is too long", "too long" in ask("apple-npu", U("word " * 9000)))
c_, r_ = req("POST", "/v1/chat/completions", {"model": "apple-npu", "stream": True, "messages": [U("hi")]}, raw=True); t = r_.read().decode(); check("streaming works", t.count("chat.completion.chunk") >= 4 and t.rstrip().endswith("[DONE]"), t[-300:])
out = {}; th = threading.Thread(target=lambda: out.update(a=ask("apple-npu", U("slow")))); th.start(); time.sleep(.5); ask("tiny", U("hi")); th.join(); check("they take turns, never both", out["a"] == "Hello there" and up(LP) and not up(FP), out)
ask("apple-npu", U("hi")); req("POST", "/hub/model", {"name": None}, harness.ok); time.sleep(1); check("it can be unloaded", not up(FP) and st()["loaded"] is None)
done()
