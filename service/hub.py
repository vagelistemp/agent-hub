#!/usr/bin/python3 -I
"""Agent Hub: one local address (127.0.0.1, port 8010 unless changed) for Hermes and the menu bar app.
/v1        local models, when set up
/agents/<provider>/v1 its models, /agents/together/v1 team and compare; needs the client key (/agents/v1: all in one)
/tool      what running agents may ask for (their own one-time token)
/hub/...   handoffs and pictures (client key); state, approvals and settings (control key, used only by the menu bar app)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hmac, http.client, json, select, signal, socket, subprocess, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from core import *
import catalog, journal, models, sessions, speed, tools, usage
from models import board, Busy
from media import picture, MAKERS, OUT
from warm import warm
board.prepare = warm.prepare
from agents import refresh_codex

HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
errors = []  # what went wrong with the local models, for the menu

def state():
    pct, gb = models.memory(); all_ = models.everything()
    return {"rev": signal_.rev, "loaded": board.model, "active": board.active, "switching": board.switching and not board.picture, "picture": board.picture, "used": board.used,
            "models": [dict(models.about(n), name=n, gb=round(models.size_gb(n), 1)) for n in all_], "memory": {"percent": pct, "free_gb": gb, "total_gb": round(models.TOTAL)},
            "settings": settings.d, "approvals": approvals.list(), "jobs": [dict(j.info(), session=getattr(j, "session", None)) for j in list(Job.live.values())],
            "limits": {a: limits.get(a) for a in CLOUD}, "blocked": {a: limits.blocked(a) for a in CLOUD}, "agents": catalog.info(), "setups": catalog.setups(),
            "sessions": db.run("select key,agent,cwd,mode,title,updated from sessions order by updated desc limit 12"),
            "recent": db.run("select id,kind,agent,title,status,started,ended,note from jobs where ended is not null order by ended desc limit 8"), "version": config.VERSION, "notes": {"vault": config.VAULT, "folder": config.NOTES}, "pictures": bool(config.IMG), "picture_folder": OUT, "logs": config.ROOT + "/logs", "guide": os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/README.md", "error": errors[-1] if errors and time.time() - errors[-1]["at"] < 600 else None}

def later(f, *a):
    def go():
        try: f(*a)
        except (Busy, subprocess.TimeoutExpired) as e: errors[:] = [{"at": time.time(), "text": str(e)}]; bump()
    threading.Thread(target=go, daemon=True).start()

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(s, *a): pass
    def reply(s, code, obj):
        b = json.dumps(obj).encode()
        s.send_response(code); s.send_header("Content-Type", "application/json"); s.send_header("Content-Length", str(len(b))); s.send_header("Connection", "close"); s.end_headers()
        s.close_connection = True; s.wfile.write(b)
    def fail(s, code, msg): log("error", code, msg); s.reply(code, {"error": {"message": msg, "type": "hub_error", "code": code}})
    def allowed(s, need=None):  # web pages must not reach this
        if s.headers.get("Host") not in HOSTS or s.headers.get("Origin"): s.fail(403, "not allowed"); return False
        if need and not any(hmac.compare_digest((s.headers.get("Authorization") or "").encode(), b"Bearer " + k.encode()) for k in need): s.fail(401, "wrong key"); return False
        return True
    def body(s):
        n = int(s.headers.get("Content-Length") or 0)
        if n > 80_000_000: raise ValueError("too big")
        return s.rfile.read(n)
    def do_GET(s):
        u = urllib.parse.urlsplit(s.path); q = dict(urllib.parse.parse_qsl(u.query)); p = u.path
        if not s.allowed((CONTROL_KEY,) if p.startswith("/hub/") else None): return
        try:
            if p == "/v1/models": s.reply(200, {"object": "list", "data": [{"id": n, "object": "model", "owned_by": "this-mac", "context_length": 64000 if n in models.mlx_models() else models.splash.context(n) if n not in models.file_models() else 65536} for n in models.everything()]})
            elif p == "/agents/v1/models": s.reply(200, {"object": "list", "data": [{"id": n, "object": "model", "owned_by": "ai-hub", "context_length": 1000000} for n in sessions.all_models()]})
            elif re.fullmatch(r"/agents/(claude|codex|grok|gemini|together)/v1/models", p): s.reply(200, {"object": "list", "data": sessions.described(p.split("/")[2])})
            elif p == "/health": s.reply(200, {"status": "ok", "loaded": board.model, "active": board.active})
            elif p == "/hub/state":
                if "rev" in q: signal_.wait(int(q["rev"]), min(30, float(q.get("wait", 25))))
                s.reply(200, state())
            elif p == "/hub/usage": s.reply(200, usage.summary(max(1, min(365, int(q.get("days", 7))))))
            elif p == "/hub/history": s.reply(200, {"jobs": db.run("select * from jobs where ended is not null order by ended desc limit ?", min(500, int(q.get("n", 100))))})
            else: s.fail(404, "not found")
        except ValueError: s.fail(400, "bad request")
        except OSError: pass
    def do_POST(s):
        p = s.path
        need = (CLIENT_KEY,) if p.startswith("/agents/") or p in ("/hub/ask", "/hub/image", "/hub/local") else (CONTROL_KEY,) if p.startswith("/hub/") else None
        if not s.allowed(need): return   # /tool checks the session's own token
        try: raw = s.body(); b = json.loads(raw); assert isinstance(b, dict)
        except (ValueError, AssertionError): return s.fail(400, "bad request")
        try:
            if p in ("/v1/chat/completions", "/v1/completions"): s.local(p, raw, b.get("model"))
            elif re.fullmatch(r"/agents/((claude|codex|grok|gemini|together)/)?v1/chat/completions", p): s.agents(b)
            elif p == "/tool": s.reply(200, tools.call(b.get("token"), str(b.get("tool") or ""), b.get("args") if isinstance(b.get("args"), dict) else {}))
            elif p.startswith("/hub/"): s.hub(p[5:], b)
            else: s.fail(404, "not found")
        except (BrokenPipeError, ConnectionResetError): s.close_connection = True
    # ---- control and helpers
    def hub(s, p, b):
        ok = lambda **k: s.reply(200, dict(ok=True, **k))
        if p == "approve": return ok() if approvals.answer(b.get("id"), b.get("decision")) else s.fail(404, "already answered")
        if p == "settings":
            try: settings.update(b)
            except ValueError as e: return s.fail(400, str(e))
            if b.get("bypass"): approvals.wake()
            return ok()
        if p == "model":
            if b.get("name") in models.everything(): later(board.load, b["name"])
            elif b.get("name") is None:
                if board.active and not b.get("force"): return s.fail(409, "The model is writing an answer.")
                later(board.unload, True)
            else: return s.fail(404, "unknown model")
            return ok()
        if p == "split":
            if b.get("name") not in models.chat_models(): return s.fail(404, "unknown model")
            try: models.split.change(b["name"], b.get("mode"))
            except (ValueError, OSError) as e: return s.fail(400, str(e))
            log("split", b["name"], b["mode"]); bump()
            if board.model == b["name"] and not board.active: later(board.load, b["name"])   # while it writes, the next request takes the change
            return ok()
        if p == "engine":
            if b.get("name") not in models.everything(): return s.fail(404, "unknown model")
            try: models.choose(b["name"], b.get("engine"))
            except ValueError as e: return s.fail(400, str(e))
            log("engine", b["name"], b["engine"])
            if board.model == b["name"] and not board.active and board.old(b["name"]): later(board.load, b["name"])   # while it writes, the next request takes the change
            return ok()
        if p == "speed":
            if b.get("name") not in models.everything(): return s.fail(404, "unknown model")
            try: speed.start(b["name"], PORT)
            except Busy as e: return s.fail(409, str(e))
            return ok()
        if p == "chat":   # the engine's own chat page, with this model loaded
            if b.get("name") not in models.chat_models(): return s.fail(404, "this model has no chat page")
            if board.active or board.switching: return s.fail(409, "The local model is busy. Try again when it is finished.")
            try: board.load(b["name"])
            except (Busy, subprocess.TimeoutExpired) as e: return s.fail(503, str(e))
            return ok(url=f"http://127.0.0.1:{board.port()}/")
        if p == "setup":
            if b.get("name") not in list(catalog.SETUPS) + ["undo"]: return s.fail(400, "unknown setup")
            catalog.apply_setup(b["name"]); return ok()
        if p == "stop":
            for j in list(Job.live.values()):
                if b.get("job") in (j.id, "all"): j.stop()
            if b.get("job") == "all": later(board.unload, True)
            return ok()
        if p == "mode":
            l = sessions.Live.all.get(b.get("key"))
            if b.get("mode") not in MODES: return s.fail(400, "bad mode")
            if l: l.mode = b["mode"]
            db.run("update sessions set mode=? where key=?", b["mode"], b.get("key")); bump(); return ok()
        if p == "refresh": later(refresh_codex, 60); later(catalog.refresh, 20); return ok()
        if p == "picture": later(picture, b.get("prompt"), b.get("aspect") or "square", b.get("image") or None, None, None, b.get("by") or "local"); return ok()
        if p == "ask":
            if b.get("id"): a = sessions.Ask.all.get(b["id"]); why = "that job is not known any more"
            elif b.get("agent") in CLOUD and b.get("brief"): a, why = sessions.ask(b["agent"], str(b.get("folder") or ""), str(b["brief"]))
            else: return s.fail(400, "bad request")
            if not a: return s.reply(200, {"done": True, "ok": False, "text": why})
            a.done.wait(min(3000, float(b.get("wait") or 560)))
            return s.reply(200, {"done": a.done.is_set(), "ok": a.ok, "text": a.text, "id": a.id})
        if p == "image":
            h = []
            try: by = settings["picture_by"]; return ok(path=picture(b.get("prompt"), b.get("aspect") or "square", b.get("image"), os.environ.get("HUB_IMAGE_DIR"), h, by, True), by=MAKERS[by], maker=by)
            except (Busy, subprocess.TimeoutExpired, OSError) as e: return s.reply(200, {"ok": False, "error": str(e)})
        s.fail(404, "not found")
    # ---- Claude, Codex, Team
    def gone(s):
        try: return bool(select.select([s.connection], [], [], 0)[0]) and s.connection.recv(1, socket.MSG_PEEK) == b""
        except OSError: return True
    def agents(s, b):
        if not sessions.find_model(b.get("model")): return s.fail(404, f"unknown model {b.get('model')!r}")
        if not b.get("messages"): return s.fail(400, "no messages")
        if not b.get("tools"): return s.fail(400, "The cloud agents are not used for Hermes background jobs")
        t = sessions.chat(b, s.headers.get("X-Hermes-Session")); t.join(); head = {"id": "hub-" + t.mark[:16], "created": int(time.time()), "model": b["model"]}; n = 0
        chunk = lambda d, end=None, **k: s.wfile.write(b"data: " + json.dumps(dict(head, object="chat.completion.chunk", choices=[{"index": 0, "delta": d, "finish_reason": end}], **k)).encode() + b"\n\n")
        use = lambda: {"prompt_tokens": len(json.dumps(b["messages"])) // 4, "completion_tokens": n // 4, "total_tokens": len(json.dumps(b["messages"])) // 4 + n // 4}
        s.close_connection = True
        try:
            if not b.get("stream"):
                out = "".join(x for k, x in t.read() if k == "text"); n = len(out)
                return s.reply(200, dict(head, object="chat.completion", choices=[{"index": 0, "message": {"role": "assistant", "content": out}, "finish_reason": "stop"}], usage=use()))
            s.send_response(200); s.send_header("Content-Type", "text/event-stream"); s.send_header("Cache-Control", "no-cache"); s.send_header("Connection", "close"); s.end_headers()
            chunk({"role": "assistant", "content": ""})
            beat = time.time()
            for k, x in t.read():
                if k == "wait":
                    if s.gone(): break
                    if time.time() - beat < 10: continue
                beat = time.time()
                if k == "text": n += len(x); chunk({"content": x})
                elif k == "note": chunk({"reasoning_content": x})
                else: chunk({"reasoning_content": ""})
                s.wfile.flush()
            if not t.done: return
            chunk({}, "stop", usage=use()); s.wfile.write(b"data: [DONE]\n\n")
        finally: t.leave()
    # ---- local models
    def local(s, path, raw, model):
        if model not in models.everything(): return s.fail(404, f"unknown model {model!r}")
        try: board.acquire(model)
        except (Busy, subprocess.TimeoutExpired) as e: return s.fail(503, str(e))
        if model == models.apple.NAME:
            try: return models.apple.reply(s, raw)
            except (OSError, ValueError, http.client.HTTPException) as e: log("connection ended", model, repr(e)); s.close_connection = True; return
            finally: board.release()
        c = http.client.HTTPConnection("127.0.0.1", board.port(), timeout=1800); started = False; fast = board.engine == "splash"
        keep = path.endswith("/chat/completions") and model in models.chat_models() and not fast; aside = None
        if keep: warm.lock.acquire()
        try:
            if keep: aside = warm.before(model, raw, board.starts)
            c.request("POST", path, raw, {"Content-Type": "application/json"}); r = c.getresponse()
            if fast and r.status >= 500: models.splash.give_up(model, f"answered {r.status}")   # the next try goes to the backup
            started = True; s.close_connection = True
            s.send_response(r.status); s.send_header("Content-Type", r.getheader("Content-Type", "application/json")); s.send_header("Connection", "close"); s.end_headers()
            while True:
                x = r.read1(65536)
                if not x: break
                s.wfile.write(x); s.wfile.flush()
        except (OSError, http.client.HTTPException) as e:
            log("connection ended", model, repr(e)); s.close_connection = True
            if fast and not started: models.splash.give_up(model, repr(e))
            if not started: s.fail(502, f"{model} stopped answering: {e!r}")
        finally:
            c.close()
            if keep:
                try: warm.after(model, aside)
                finally: warm.lock.release()
            board.release()

def sweeper():
    while True:
        time.sleep(20)
        for f in (board.unload, sessions.sweep, catalog.refresh, journal.update):
            try: f()
            except Exception as e: log("sweep failed", repr(e))
def quit_(*_):
    def go():
        for j in list(Job.live.values()): j.stop()
        for l in list(sessions.Live.all.values()): l.close()
        board.unload(force=True); os._exit(0)
    threading.Thread(target=go, daemon=True).start()

if __name__ == "__main__":
    models.splash.stop()   # one that a crash left behind
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H); srv.daemon_threads = True
    signal.signal(signal.SIGTERM, quit_); signal.signal(signal.SIGINT, quit_)
    threading.Thread(target=catalog.refresh, daemon=True).start(); threading.Thread(target=sweeper, daemon=True).start(); log("ready on", PORT, models.everything()); srv.serve_forever()
