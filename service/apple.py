"""Apple's own small model, which comes with macOS and runs on the NPU (Neural Engine), so the graphics chip stays free. Off unless "apple" is true in the settings file.
It cannot hold Hermes' long instructions or tools (it takes about 8,000 tokens), so it only gets the conversation itself."""
import http.client, subprocess, uuid
from core import *

NAME, FM, PORT = "apple-npu", config.path(config.C["local"]["apple_command"]), config.C["local"]["apple_port"]
ARGS = [FM, "serve", "--host", "127.0.0.1", "--port", str(PORT)]
ROOM = 5500   # tokens of conversation; the rest is for the answer
RULES = ("You are a helpful assistant in a chat on the user's Mac. Today is {day}. Answer in the user's language, clearly and briefly. "
         "You cannot open files, use apps or look at the web; if a request needs that, say so in one sentence and suggest another model.")

def available(): return config.C["local"]["apple"] is True and os.path.exists(FM)
def ready():
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=3)
    try: c.request("GET", "/health"); return c.getresponse().status == 200
    except (OSError, http.client.HTTPException): return False
    finally: c.close()
def start():
    if ready(): return True
    p = subprocess.Popen(ARGS, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(60):
        if ready(): return True
        if p.poll() is not None: return False
        time.sleep(.25)
    stop(); return False
def stop():
    if available(): subprocess.run(["/usr/bin/pkill", "-f", re.escape(" ".join(ARGS)) + "$"], stdout=subprocess.DEVNULL)

def size(t): wide = sum(ord(c) > 127 for c in t); return (len(t) - wide) / 3.6 + wide / 1.6   # rough tokens; Greek takes more
def text(c): return c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict) and x.get("type") == "text")
def shorten(messages, room=ROOM):
    """The newest part of the conversation that fits; None when the last message alone is too long."""
    talk = [{"role": m["role"], "content": text(m.get("content"))} for m in messages if m.get("role") in ("user", "assistant")]
    talk = [m for m in talk if m["content"].strip()]; out = []
    for m in reversed(talk):
        room -= size(m["content"])
        if room < 0: break
        out.insert(0, m)
    while out and out[0]["role"] != "user": out.pop(0)
    return [{"role": "system", "content": RULES.format(day=time.strftime("%A, %d %B %Y"))}] + out if out else None

LONG = "This is too long for Apple's small model, which takes about 3,500 words at a time. Send a shorter part, or pick another model."
NO = "Apple's model declined this. Its safety filter sometimes stops harmless requests too. Rephrase it, or pick another model."
def answer(b):
    """Yields pieces of the answer; problems are told in plain words."""
    m = shorten(b.get("messages") or [])
    if not m: yield LONG; return
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=180); got = False
    try:
        ask = {"model": "system", "messages": m, "stream": True}   # "system" is the one on this Mac, never Apple's cloud
        if isinstance(b.get("max_tokens"), int): ask["max_tokens"] = max(16, min(1800, b["max_tokens"]))
        c.request("POST", "/v1/chat/completions", json.dumps(ask), {"Content-Type": "application/json"}); r = c.getresponse(); bad = b"" if r.status == 200 else r.read()
        for l in r if not bad else ():
            if not l.startswith(b"data: {"): continue
            d = json.loads(l[6:])
            if "error" in d: bad = l; break
            for x in d.get("choices") or []:
                t = (x.get("delta") or {}).get("content") or ""
                if t: got = True; yield t
        if bad or not got:
            low = bad.decode(errors="replace").lower(); log("apple", low[:300] or "empty answer")
            yield ("\n\n" if got else "") + (LONG if "context" in low else NO if "guardrail" in low or "safety" in low or "refus" in low else "Apple's model gave no answer. Try again, or pick another model.")
    finally: c.close()

def reply(h, raw):
    """Answers one Chat Completions request on the hub's web handler h."""
    b = json.loads(raw); head = {"id": "chatcmpl-" + uuid.uuid4().hex, "created": int(time.time()), "model": NAME}; h.close_connection = True; parts = answer(b)
    if not b.get("stream"):
        t = "".join(parts); return h.reply(200, dict(head, object="chat.completion", choices=[{"index": 0, "message": {"role": "assistant", "content": t}, "finish_reason": "stop"}], usage=used(b, t)))
    h.send_response(200); h.send_header("Content-Type", "text/event-stream"); h.send_header("Connection", "close"); h.end_headers(); all_ = ""
    def send(d): h.wfile.write(b"data: " + (d if isinstance(d, bytes) else json.dumps(d).encode()) + b"\n\n"); h.wfile.flush()
    chunk = lambda delta, end=None: dict(head, object="chat.completion.chunk", choices=[{"index": 0, "delta": delta, "finish_reason": end}])
    send(chunk({"role": "assistant", "content": ""}))
    for t in parts: all_ += t; send(chunk({"content": t}))
    send(chunk({}, "stop")); send(dict(head, object="chat.completion.chunk", choices=[], usage=used(b, all_))); send(b"[DONE]")
def used(b, t):
    m = shorten(b.get("messages") or []) or []; p, o = round(sum(size(x["content"]) for x in m)), round(size(t)); return {"prompt_tokens": p, "completion_tokens": o, "total_tokens": p + o}
