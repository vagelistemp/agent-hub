"""Pictures through the Gemini and Codex programs: only the picture is taken, nothing else is allowed, and the switches count for agents."""
import harness, struct, zlib
from harness import *
use(codex="fakecodex", gemini="fakeagy"); made = T + "/made.png"
row = b"\0" + b"\x20\x40\xc0" * 64; z = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
open(made, "wb").write(b"\x89PNG\r\n\x1a\n" + z(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)) + z(b"IDAT", zlib.compress(row * 64)) + z(b"IEND", b""))
os.environ.update(HUB_GEMINI_PICTURES=T + "/brain", HUB_PICTURE_WAIT="5", HUB_MEDIA=T + "/out"); start()
post = lambda p, **b: req("POST", "/hub/" + p, b, harness.ok)
hist = lambda: req("GET", "/hub/history?n=50", k=harness.ok)[1]["jobs"]
def last(**b):
    n = len(hist()); post("picture", **b)
    for _ in range(90):
        time.sleep(.1); h = hist()
        if len(h) > n: return h[0]
    return {"status": "no answer", "note": ""}
ask = lambda: req("POST", "/hub/image", {"prompt": "x"}, harness.ck)[1]
seen = lambda: json.load(open(T + "/picture.json"))
for _ in range(60):
    if all(st()["agents"][a]["models"] or st()["agents"][a]["problem"] for a in ("gemini",)): break
    time.sleep(.1)

j = last(prompt="a cat", by="codex", aspect="wide"); check("ChatGPT makes one", j["status"] == "done" and j["note"].startswith(T + "/out/") and open(j["note"], "rb").read() == open(made, "rb").read(), j)
t, pics, pol = seen(); check("read-only, and no questions", pol["sandbox"] == "read-only" and pol["approvalPolicy"] == "never" and "mcp_servers" not in str(pol), pol); check("words and shape arrive", "a cat" in t and "16:9" in t and not pics, t)
check("a picture inside the answer", last(prompt="INLINE", by="codex")["status"] == "done")
j = last(prompt="REFUSE", by="codex"); check("a refusal shows its reason", j["status"] == "failed" and "cannot make that" in j["note"], j)
j = last(prompt="a dog", by="gemini"); check("Nano Banana makes one", j["status"] == "done" and "nano-banana" in j["note"], j); check("found without a path too", last(prompt="NOPATH", by="gemini")["status"] == "done")
j = last(prompt="OUTSIDE", by="gemini"); check("a file from elsewhere is not taken", j["status"] == "failed", j)
j = last(prompt="ASKS", by="gemini"); check("a command is declined without asking you", j["status"] == "failed" and "answer n" in j["note"] and not log, (j, log))
j = last(prompt="blue", by="gemini", image=made); check("a program that takes no pictures says so", j["status"] == "failed" and "takes no pictures" in j["note"], j)
open(T + "/SEES", "w").close(); check("with a picture to change", last(prompt="blue", by="gemini", image=made)["status"] == "done")
subprocess.run(["/usr/bin/sips", "-s", "format", "tiff", made, "--out", T + "/a.tiff"], capture_output=True); j = last(prompt="blue", by="codex", image=T + "/a.tiff"); check("another format is converted", j["status"] == "done" and seen()[1][0].startswith("data:image/jpeg"), (j, seen()))
open(T + "/n.png", "w").write("secret text"); j = last(prompt="blue", by="codex", image=T + "/n.png"); check("a file that is no picture is not sent", j["status"] == "failed" and "not a picture" in j["note"], j)
post("picture", prompt="HANG", by="codex"); time.sleep(.8); post("stop", job=st()["jobs"][0]["id"]); time.sleep(1); check("stop works", hist()[0]["status"] == "stopped", hist()[0])
j = last(prompt="HANG", by="codex"); check("a time limit", j["status"] == "failed" and "longer than" in j["note"], j)
r = ask(); check("Hermes: nobody is chosen at first", r.get("ok") is False and "under Media" in r["error"], r); check("an unknown maker is refused", post("settings", picture_by="zzz")[0] == 400)
post("settings", picture_by="codex"); r = ask(); check("Hermes uses your choice", r.get("maker") == "codex" and os.path.exists(r["path"]), r)
post("settings", codex_on=False); r = ask(); check("switched off: not for agents", r.get("ok") is False and "switched off" in r["error"], r); check("but for you", last(prompt="y", by="codex")["status"] == "done")
post("settings", codex_on=True, cutoff=10); r = ask(); check("the limit counts for agents", "cutoff" in str(r), r)
check("the key of Hermes cannot use the menu", req("POST", "/hub/picture", {"prompt": "x"}, harness.ck)[0] in (401, 403))
check("no errors in the log", "Traceback" not in open(T + "/hub.log").read(), open(T + "/hub.log").read()[-700:]); done()
