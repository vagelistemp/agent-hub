"""Run the official Claude Code, Codex, Grok and Antigravity (Gemini) programs as long-lived, resumable sessions with live approvals.
Each uses the user's own login inside its own unmodified program; this file never reads their credentials."""
import json, os, queue, subprocess, threading, time
from core import *
import catalog, tools

from config import PATH, PROGRAM
LOGIN = {"claude": "claude auth login", "codex": "codex login", "grok": "grok login", "gemini": "agy acp --login"}
TOOLS = os.path.dirname(os.path.abspath(__file__)) + "/hub_tools.py"
ABOUT = ("You are used from the Hermes app, through the user's Agent Hub. The user reads only your chat text, so ask questions as plain text and end your turn. "
         "Commands that need approval are shown to the user by the hub; if one is denied, do not look for a way around it. "
         "For larger work in a git project, `gitwork help` lists commands for separate working copies, save points, tests and merging. "
         "The ai_hub tools give you what the user has switched on: for example their notes, pictures, or an advisor.")
ADVISOR = (" The user has switched on an advisor for you: {name}. Call the ai_hub tool ask_advisor before you settle on an approach for work that is not trivial, when you are stuck, "
           "and before you say a larger task is finished. Say in your answer what you took from the advice. Do not call it for simple questions or tiny changes.")
ASK = ["rm *", "rmdir *", "unlink *", "sudo *", "chmod *", "chown *", "kill *", "pkill *", "killall *", "find * -delete*", "git push*", "git reset*", "git clean*",
       "git restore*", "git rebase*", "git branch -D*", "git checkout -- *", "git stash drop*", "git stash clear*", "gh *", "npm publish*", "mv *", "launchctl *", "osascript *"]

def child_env():
    keep = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "OPENAI", "CODEX", "HUB_", "HERMES", "AI_"))}
    keep["PATH"] = PATH; keep["CLAUDE_CODE_DISABLE_ADVISOR_TOOL"] = "1"  # the hub has its own advisor, for every provider
    keep.update({k: v for k, v in os.environ.items() if k.startswith("FAKE_") or k == "HUB_CONFIG"}); return keep

class Gone(Exception): pass

class Agent:
    """Common parts. turn() blocks until the agent has finished and calls emit(kind, text) with 'text' or 'note'."""
    def __init__(s, cwd, native=None, mode="ask", model=None, effort=None, advisor=None, advisor_effort=None, helpers=False):
        s.cwd, s.native, s.mode, s.model, s.effort, s.grants, s.p, s.used = cwd, native, mode, model, effort, set(), None, time.time()
        s.advisor, s.advisor_effort, s.helpers, s.job, s.emit, s.story, s.asked = advisor, advisor_effort, helpers, None, None, [], 0
        s.token = uuid.uuid4().hex + uuid.uuid4().hex; s.pictures = []
    def setup(s): return (s.mode, s.model, s.effort, s.advisor, s.advisor_effort, s.helpers)
    def about(s): return ABOUT + (ADVISOR.format(name=tools.label(s.advisor)) if s.advisor and s.helpers else "")
    def tool_env(s): return {"AI_HUB_TOKEN": s.token, "AI_HUB_PORT": str(PORT)}
    def run(s, job, text, images, emit):
        """turn(), while keeping a short record of it for the advisor."""
        last = [None]
        def told(k, t):
            s.story.append(t if k == last[0] == "text" else f"\n[{'it says' if k == 'text' else 'step'}] {t}"); last[0] = k; emit(k, t)
            if len(s.story) > 4000: s.story[:] = ["".join(s.story)[-80000:]]
        s.job, s.emit, s.asked = job, told, 0; s.story.append(f"\n[user] {text}\n")
        try: s.turn(job, text, images, told)
        finally: s.job = None
    def start(s, args, **env):
        if s.helpers: tools.RUNNING[s.token] = s
        s.q = queue.Queue(); s.err = []
        s.p = subprocess.Popen(args, cwd=s.cwd, env=dict(child_env(), **env), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
        p = s.p
        def out():
            for l in p.stdout:
                try: s.q.put(json.loads(l))
                except ValueError: s.err.append(l.strip()[:300])
            s.q.put(None)
        def err():
            for l in p.stderr: s.err.append(l.strip()[:300]); del s.err[:-20]
        for f in (out, err): threading.Thread(target=f, daemon=True).start()
    def send(s, o):
        try: s.p.stdin.write(json.dumps(o) + "\n"); s.p.stdin.flush()
        except (OSError, ValueError): raise Gone(s.tail())
    def tail(s): return " ".join(s.err[-3:]) or "the program ended unexpectedly"
    def alive(s): return s.p is not None and s.p.poll() is None
    def next(s, job, deadline=None):
        """Next message; interrupts politely when the job is stopped."""
        while True:
            if job.cancel.is_set() and not s.stopping: s.stopping = time.time(); s.interrupt()
            if s.stopping and time.time() - s.stopping > 10: s.close(); raise Cancelled()
            if deadline and time.time() > deadline: raise Gone("no answer from the program")
            try: m = s.q.get(timeout=0.5)
            except queue.Empty: s.silent(); continue
            if m is None: raise Gone(s.tail())
            s.last = time.time(); return m
    patience, last = None, 0
    def silent(s):
        if s.patience and s.last and not s.stopping and time.time() - s.last > s.patience: raise Gone(f"no sign of life for {s.patience} seconds")
    def close(s):
        p, s.p = s.p, None; tools.RUNNING.pop(s.token, None)
        if p and p.poll() is None:
            try: p.stdin.close()
            except OSError: pass
            try: p.wait(3)
            except subprocess.TimeoutExpired:
                try: os.killpg(p.pid, 15); p.wait(3)
                except (OSError, subprocess.TimeoutExpired):
                    try: os.killpg(p.pid, 9)
                    except OSError: pass
    def easy(s, kind, detail, command):
        """What 'bypass permissions' may allow: work inside the project, ordinary commands, reading the web. Never in read-only mode."""
        if s.mode == "plan": return bool(command and only_reads(command, s.cwd))
        if kind == "edit": return True
        return not DANGER.search(str(detail)) and (kind in ("command", "network") or kind in ("tool:" + t for t in ("WebFetch", "WebSearch", "Read", "Glob", "Grep", "Skill", "Task", "Agent", "TodoWrite", "ToolSearch")))
    def permit(s, job, emit, kind, title, detail, command=None, easy=False):
        """True when allowed. Commands are matched against this session's grants."""
        danger = bool(command and DANGER.search(command)) or kind == "delete"
        grant = grant_for(command) if command else kind + ":" + title if kind == "outside" else kind
        if not danger and (covered(command, s.grants) if command else grant in s.grants): return True
        easy = not danger and (s.easy(kind, detail, command) or (easy and s.mode != "plan" and not DANGER.search(str(detail))))
        if approvals.waved(job, easy, title, detail): return True
        emit("text", f"\n\n*Waiting for your OK in the menu bar: {title}*\n\n")
        r = approvals.ask(job, kind, title, detail, danger, easy)
        if r == "session": s.grants.add(grant)
        if r == "deny": emit("text", "*Not allowed.*\n\n")
        return r != "deny"

class Claude(Agent):
    name = "claude"
    FLAG = {"plan": "plan", "ask": "manual", "edits": "acceptEdits"}
    def open(s):
        a = [PROGRAM["claude"], "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
             "--permission-prompt-tool", "stdio", "--permission-mode", s.FLAG[s.mode], "--disallowedTools", "AskUserQuestion",
             "--append-system-prompt", s.about(), "--settings", json.dumps({"permissions": {"ask": [f"Bash({x})" for x in ASK]}})]
        if s.helpers:
            a += ["--mcp-config", json.dumps({"mcpServers": {"ai_hub": {"command": "/usr/bin/python3", "args": ["-I", TOOLS], "env": s.tool_env(), "alwaysLoad": True}}}), "--allowedTools", "mcp__ai_hub"]
            if settings["claude_chrome"]: a += ["--chrome"]
        if s.model: a += ["--model", s.model]
        if s.effort: a += ["--effort", s.effort]
        if s.native: a += ["--resume", s.native]
        s.start(a)
    def catalog(s):
        s.start([PROGRAM["claude"], "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]); s.stopping = 0
        s.send({"type": "control_request", "request_id": "1", "request": {"subtype": "initialize"}}); quiet = Job.__new__(Job); quiet.cancel = threading.Event()
        while True:
            m = s.next(quiet, time.time() + 30)
            if m.get("type") == "control_response": break
        ms = ((m.get("response") or {}).get("response") or {}).get("models") or []; top = next((x.get("resolvedModel") for x in ms if x["value"] == "default"), None)
        return [{"id": x["value"], "real": x.get("resolvedModel"), "name": x.get("displayName") or x["value"], "about": (x.get("description") or "") + (" May use paid extra credits." if "fable" in x["value"] else ""), "efforts": x.get("supportedEffortLevels") or [],
                 "older": x["value"] not in ("opus", "sonnet", "haiku", "fable"), "default": x["value"] == "opus" and x.get("resolvedModel") == top} for x in ms if x["value"] != "default"]
    def interrupt(s): s.send({"type": "control_request", "request_id": uuid.uuid4().hex, "request": {"subtype": "interrupt"}})
    def turn(s, job, text, images, emit):
        s.stopping = 0
        if not s.alive(): s.open()
        content = [{"type": "text", "text": text}] + [{"type": "image", "source": {"type": "base64", "media_type": m, "data": d}} for m, d in images]
        s.send({"type": "user", "message": {"role": "user", "content": content}}); wrote = False
        while True:
            m = s.next(job); t = m.get("type"); s.used = time.time()
            if m.get("session_id"): s.native = m["session_id"]
            if t == "stream_event" and not m.get("parent_tool_use_id"):
                e = m.get("event", {})
                if e.get("type") == "content_block_start" and e.get("content_block", {}).get("type") == "text" and wrote: emit("text", "\n\n")
                d = e.get("delta", {})
                if d.get("type") == "text_delta" and d.get("text"): emit("text", d["text"]); wrote = True
            elif t == "assistant":
                for b in m.get("message", {}).get("content", []):
                    if b.get("type") == "tool_use":
                        i = b.get("input", {}); what = i.get("command") or i.get("file_path") or i.get("pattern") or i.get("description") or i.get("url") or ""
                        emit("note", f"{b.get('name')}: {str(what)[:200]}\n"); job.say(f"{b.get('name')} {what}")
                        if b.get("name") in ("Edit", "Write", "NotebookEdit") and i.get("file_path") and "/.claude/plans/" not in i["file_path"] and i["file_path"] not in job.files: job.files.append(i["file_path"])
            elif t == "rate_limit_event":
                w = (m.get("rate_limit_info") or {}).get("unifiedWindows") or {}
                f = lambda k: [round(100 * w[k]["utilization"], 1), w[k].get("resetsAt")] if w.get(k) and w[k].get("utilization") is not None else None
                if w: limits.set("claude", {"5h": f("five_hour"), "week": f("seven_day")})
            elif t == "control_request": s.control(job, m, emit)
            elif t == "result":
                u = m.get("usage") or {}
                job.tin += (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0); job.tcached += u.get("cache_read_input_tokens") or 0; job.tout += u.get("output_tokens") or 0
                if job.cancel.is_set(): raise Cancelled()
                if m.get("is_error") or m.get("subtype") != "success":
                    raise Gone(str(m.get("result") or "; ".join(map(str, m.get("errors") or [])) or m.get("subtype"))[:600])
                if not wrote and m.get("result"): emit("text", m["result"])
                return
    def control(s, job, m, emit):
        r = m.get("request", {}); reply = lambda x: s.send({"type": "control_response", "response": {"subtype": "success", "request_id": m["request_id"], "response": x}})
        if r.get("subtype") != "can_use_tool":
            return s.send({"type": "control_response", "response": {"subtype": "error", "request_id": m.get("request_id"), "error": "not supported"}})
        tool, i = r.get("tool_name", "?"), r.get("input") or {}
        if job.cancel.is_set(): return reply({"behavior": "deny", "message": "The user stopped the work.", "interrupt": True})
        try:
            if s.helpers and tool.startswith("mcp__ai_hub__"): return reply({"behavior": "allow", "updatedInput": i})
            if tool == "ExitPlanMode":
                if job.kind in ("team", "compare"): return reply({"behavior": "deny", "message": "Do not ask here. Finish now with the answer in the format you were asked for; the user decides about it in the chat."})
                emit("text", "\n\n" + str(i.get("plan") or "") + "\n\n")
                if s.permit(job, emit, "plan", "Start working on this plan", i.get("plan") or "The plan is in the chat."):
                    s.mode = "ask"; return reply({"behavior": "allow", "updatedInput": i, "updatedPermissions": [{"type": "setMode", "mode": "default", "destination": "session"}]})
                return reply({"behavior": "deny", "message": "The user wants to discuss the plan first. End your turn and wait."})
            if tool == "Bash": ok = s.permit(job, emit, "command", "run a command", i.get("command", ""), i.get("command", ""))
            elif tool in ("Edit", "Write", "NotebookEdit"):
                f = i.get("file_path") or i.get("notebook_path") or "?"
                d = i.get("content") if tool == "Write" else f"- {i.get('old_string', '')}\n+ {i.get('new_string', i.get('new_source', ''))}"
                inside = os.path.realpath(os.path.join(s.cwd, f)).startswith(os.path.realpath(s.cwd) + "/") and ".git" not in os.path.normpath(f).lower().split("/")
                ok = s.permit(job, emit, "edit" if inside else "outside", ("change " if inside else "change a file outside the project or in git's own folder: ") + (os.path.relpath(f, s.cwd) if inside else f), f"{f}\n\n{d}")
            else: ok = s.permit(job, emit, "tool:" + tool, "use " + str(r.get("display_name") or tool), json.dumps(i, indent=1, ensure_ascii=False))
        except Cancelled: return reply({"behavior": "deny", "message": "The user stopped the work.", "interrupt": True})
        reply({"behavior": "allow", "updatedInput": i} if ok else {"behavior": "deny", "message": "The user said no. Do not try another way; continue without it or explain and stop."})

class Codex(Agent):
    name = "codex"
    def rpc(s, method, params, job=None, wait=True):
        s.n += 1; n = s.n; s.send({"id": n, "method": method, "params": params})
        if not wait: return
        end = time.time() + 60; held = []
        while True:
            m = s.next(job or s.nojob, end)
            if m.get("id") == n and "method" not in m:
                for h in held: s.q.put(h)
                if "error" in m: raise Gone(str(m["error"].get("message"))[:600])
                return m["result"]
            held.append(m)
    def boot(s):
        s.nojob = type("J", (), {"cancel": threading.Event()})(); s.stopping = 0; s.n = 0; s.start([PROGRAM["codex"], "app-server"])
        s.rpc("initialize", {"clientInfo": {"name": "ai-hub", "title": "Agent Hub", "version": config.VERSION}}); s.send({"method": "initialized"})
    def catalog(s):
        s.boot(); r = s.rpc("model/list", {})["data"]
        return [{"id": m.get("model") or m["id"], "name": m.get("displayName") or m["id"], "about": m.get("description") or "", "efforts": [e.get("reasoningEffort") for e in m.get("supportedReasoningEfforts") or [] if e.get("reasoningEffort") in EFFORTS],
                 "older": bool(re.search("previous|legacy", m.get("description") or "", re.I)), "default": bool(m.get("isDefault"))} for m in r if not m.get("hidden")]
    def policy(s): return ("never", "read-only") if s.mode == "plan" else ("untrusted", "workspace-write")
    def open(s, job):
        s.boot(); a, b = s.policy(); p = {"cwd": s.cwd, "approvalPolicy": a, "sandbox": b, "developerInstructions": s.about()}
        if s.model: p["model"] = s.model
        if s.helpers: p["config"] = {"mcp_servers": {"ai_hub": {"command": "/usr/bin/python3", "args": ["-I", TOOLS], "env": s.tool_env(), "tool_timeout_sec": 1800, "default_tools_approval_mode": "approve"}}}
        if s.native: p["threadId"] = s.native
        s.native = s.rpc("thread/resume" if s.native else "thread/start", p, job)["thread"]["id"]
    def interrupt(s): s.rpc("turn/interrupt", {"threadId": s.native, "turnId": s.turn_id or ""}, wait=False)
    def turn(s, job, text, images, emit):
        s.stopping, s.turn_id = 0, None
        if not s.alive(): s.open(job)
        p = {"threadId": s.native, "input": [{"type": "text", "text": text}] + [{"type": "image", "url": f"data:{m};base64,{d}"} for m, d in images]}
        if s.effort: p["effort"] = s.effort
        s.turn_id = s.rpc("turn/start", p, job)["turn"]["id"]; items, wrote = {}, False
        while True:
            m = s.next(job); t, x = m.get("method", ""), m.get("params") or {}; s.used = time.time()
            if "id" in m and t: s.control(job, m, t, x, items, emit)
            elif t == "item/agentMessage/delta": emit("text", x.get("delta", "")); wrote = True
            elif t == "item/started":
                i = x.get("item", {}); items[i.get("id")] = i; k = i.get("type")
                if k == "agentMessage" and wrote: emit("text", "\n\n")
                elif k == "commandExecution": emit("note", f"Command: {str(i.get('command'))[:200]}\n"); job.say(i.get("command"))
                elif k == "fileChange": emit("note", "Editing: " + ", ".join(s.paths(i)) + "\n"); job.say("editing " + ", ".join(s.paths(i)))
            elif t == "item/completed" and x.get("item", {}).get("type") == "fileChange" and x["item"].get("status") in (None, "completed"):
                job.files += [f for f in s.paths(x["item"]) if f not in job.files]
            elif t == "item/completed" and x.get("item", {}).get("type") == "imageGeneration": s.pictures.append(x["item"])
            elif t == "thread/tokenUsage/updated":
                u = x.get("tokenUsage", {}).get("last", {}); c = u.get("cachedInputTokens") or 0
                job.tin += (u.get("inputTokens") or 0) - c; job.tcached += c; job.tout += u.get("outputTokens") or 0
            elif t == "account/rateLimits/updated": codex_limits(x)
            elif t == "turn/completed" and x.get("threadId", s.native) == s.native:
                r = x.get("turn", {})
                if job.cancel.is_set() or r.get("status") == "interrupted": raise Cancelled()
                if r.get("status") == "failed": raise Gone(str((r.get("error") or {}).get("message") or "failed")[:600])
                return
    @staticmethod
    def paths(i): return [c.get("path", "?") for c in i.get("changes") or []]
    def control(s, job, m, t, x, items, emit):
        answer = lambda r: s.send({"id": m["id"], "result": r})
        try:
            if t == "item/commandExecution/requestApproval":
                c = x.get("command") or (items.get(x.get("itemId")) or {}).get("command") or ""; net = x.get("networkApprovalContext")
                c = plain(c); at = os.path.realpath(x.get("cwd") or s.cwd); here = (at + "/").startswith(os.path.realpath(s.cwd) + "/")
                if not net and here and only_reads(c, at): return answer({"decision": "accept"})
                ok = s.permit(job, emit, "network", "use the internet", json.dumps(net, indent=1) + "\n\n" + c) if net else s.permit(job, emit, "command", "run a command", (x.get("reason") or "") + "\n\n" + c if x.get("reason") else c, c or "?")
                answer({"decision": "accept" if ok else "decline"})
            elif t == "item/fileChange/requestApproval":
                i = items.get(x.get("itemId")) or {}; ch = i.get("changes") or []; root = os.path.realpath(s.cwd) + "/"
                gone = [c["path"] for c in ch if (c.get("kind") or {}).get("type") == "delete"]
                out = [c["path"] for c in ch if not os.path.realpath(os.path.join(s.cwd, c.get("path", ""))).startswith(root)]
                out += [p for p in s.paths(i) if p not in out and ".git" in os.path.normpath(p).lower().split("/")]   # git's own settings can start programs: always ask
                names = ", ".join(os.path.relpath(p, s.cwd) if p not in out else p for p in s.paths(i)) or "files"
                if s.mode == "edits" and ch and not gone and not out and not x.get("grantRoot"): ok = True
                else: ok = s.permit(job, emit, "delete" if gone else "outside" if out or x.get("grantRoot") else "edit", ("delete " + ", ".join(gone)) if gone else "change " + names, "\n\n".join(f"{c.get('path')}\n{c.get('diff', '')}" for c in ch) or str(x.get("reason") or ""))
                answer({"decision": "accept" if ok else "decline"})
            elif t == "mcpServer/elicitation/request":   # one of the user's own Codex tools or plugins wants an OK
                q, who = x.get("request") if isinstance(x.get("request"), dict) else x, str(x.get("serverName") or "a tool"); need = ((q.get("requestedSchema") or {}).get("required")) or []
                if s.helpers and who == "ai_hub": ok = True
                elif need or q.get("mode") == "url" or s.mode == "plan": ok = False   # it wants typed answers or a web page: not possible from here
                else:   # a session-long OK counts for this exact question only: one app, not every app the tool can reach
                    said = str(q.get("message") or ""); app = re.fullmatch(r'Allow Computer Use to use "([^"\n]{1,80})"\?', said.strip())
                    ok = s.permit(job, emit, f"tool:{who}:{said}", f"use the app {app.group(1)}" if app else f"use {who}", said + "\n\n" + json.dumps(q.get("_meta") or {}, indent=1, ensure_ascii=False)[:3000])
                answer({"action": "accept" if ok else "decline", "content": {} if ok else None})
            else: s.send({"id": m["id"], "error": {"code": -32601, "message": "not supported; ask the user in plain text"}})
        except Cancelled: answer({"decision": "cancel"}) if "requestApproval" in t else answer({"action": "cancel", "content": None}) if "elicitation" in t else None

def codex_limits(x):
    r = x.get("rateLimits") or {}; w = {}
    for k in ("primary", "secondary"):
        v = r.get(k)
        if v: w["5h" if (v.get("windowDurationMins") or 0) <= 1440 else "week"] = [v.get("usedPercent") or 0, v.get("resetsAt")]
    if w: limits.set("codex", w)

_checking = threading.Lock()
def refresh_codex(max_age=300):
    """Ask Codex for its limits; this uses no tokens."""
    if time.time() - (limits.d.get("codex") or {}).get("at", 0) < max_age or not _checking.acquire(False): return
    c = Codex(STATE)
    try: c.boot(); codex_limits(c.rpc("account/rateLimits/read", {}))
    except (Gone, OSError) as e: log("codex limits", repr(e))
    finally: c.close(); _checking.release()

QUIET = int(os.environ.get("HUB_QUIET", 45))
class ACP(Agent):
    """Any program that speaks the open Agent Client Protocol: Grok Build (`grok agent stdio`) and Google Antigravity (`agy acp`)."""
    def boot(s):
        s.n, s.sent, s.stopping = 0, {}, 0; s.start(s.args(), **s.env()); s.lost = False
        r = s.rpc("initialize", {"protocolVersion": 1, "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}, "clientInfo": {"name": "ai-hub", "title": "Agent Hub", "version": "2.0"}})
        s.can = r.get("agentCapabilities") or {}
        # Grok wants to be told to use the login it saved itself. Only that one: the other methods open a browser or bill per use.
        if any(m.get("id") == "cached_token" for m in r.get("authMethods") or []): s.rpc("authenticate", {"methodId": "cached_token"})
    def env(s): return {}
    moved = False
    heard, hush, calls = 0, True, {}
    def silent(s):
        """Both programs retry quietly when their company's servers are full. Say so, and give up when somebody else is waiting (patience)."""
        gone = time.time() - s.heard
        if not s.heard or s.stopping or any(c.get("kind") == "execute" and c.get("status") == "in_progress" for c in s.calls.values()): return
        if s.patience and gone > s.patience: raise Gone(f"no sign of life for {s.patience} seconds; its servers may be busy. Try again later")
        if gone > QUIET and not s.hush: s.hush = True; s.job and s.job.say("quiet, its servers may be busy"); s.emit and s.emit("text", f"\n\n*Nothing from {NAMES[s.name]} for {QUIET} seconds. Its servers may be busy; it keeps trying. Press Stop to end it.*\n\n")
    locked = False   # True when the program itself cannot write in plan mode
    def rpc(s, method, params, job=None, on=None, quiet=60):
        """Send a request and wait for its answer; anything else that arrives goes to on()."""
        s.n += 1; i = s.n; s.send({"jsonrpc": "2.0", "id": i, "method": method, "params": params}); end = time.time() + quiet if quiet else None
        if job is None: job = Job.__new__(Job); job.cancel = threading.Event()
        while True:
            m = s.next(job, end); end = time.time() + quiet if quiet else None
            if m.get("id") == i and "method" not in m:
                e = m.get("error")
                if e:
                    t = str(e.get("message") or e); d = e.get("data"); t += f" ({d})"[:300] if d and str(d) not in t else ""
                    if e.get("code") == -32000 or re.search(r"auth|sign.?in|log.?in", t, re.I): t = f"{NAMES[s.name]} is not signed in. Run `{LOGIN[s.name]}` in the Terminal once. ({t})"
                    raise Gone(t)
                return m.get("result") or {}
            if on: on(m)
            elif "id" in m and "method" in m: s.send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "not supported"}})
    def session(s, job=None):
        p = {"cwd": s.cwd, "mcpServers": [{"name": "ai_hub", "command": "/usr/bin/python3", "args": ["-I", TOOLS], "env": [{"name": k, "value": v} for k, v in s.tool_env().items()]}] if s.helpers else []}
        p.update(s.extra()); r = None
        if s.native and s.can.get("loadSession"):
            try: r = s.rpc("session/load", dict(p, sessionId=s.native), job)   # it replays the old chat; that is not shown again
            except Gone as e:
                if not s.alive() or "signed in" in str(e): raise
                log(s.name, "could not reopen the chat", str(e)[:200])
        if r is None: s.lost = bool(s.native) or s.moved; r = s.rpc("session/new", p, job); s.native = r["sessionId"]
        s.options = r.get("configOptions") or []; s.modes = [m.get("id") for m in (r.get("modes") or {}).get("availableModes") or []]; s.old_models = r.get("models") or {}
        return r
    def option(s, *names): return next((o for o in s.options if o.get("id") in names or o.get("category") in names), None)
    @staticmethod
    def values(o): return [v for g in (o or {}).get("options") or [] for v in (g.get("options") or [g])]
    def choose(s, o, value, job):
        if not o or value in (None, "", o.get("currentValue")): return
        have = [v.get("value") for v in s.values(o)]
        if value not in have:
            low = {str(v).lower().replace("_", "").replace("-", ""): v for v in have}; extra = ("xhigh", "extra", "extrahigh"); order = {"minimal": ("low",), "none": ("minimal", "low"), "xhigh": extra + ("high",), "max": extra + ("high",), "ultra": ("max",) + extra + ("high",)}
            near = next((low[x] for x in (value.lower(),) + order.get(value, ()) if x in low), None)
            if near is None:
                if o.get("category") == "thought_level" or o.get("id") in ("thought_level", "reasoning_effort"): return log(s.name, "has no effort", value)   # keep its own
                raise Gone(f"{NAMES[s.name]} does not offer {value!r}. Pick another in the Agent Hub menu")
            value = near
        ask = lambda v: s.rpc("session/set_config_option", {"sessionId": s.native, "configId": o["id"], "value": v}, job)
        try: r = ask(value)
        except Gone:
            if not s.alive(): raise
            r = ask({"value": value})   # Grok's guide shows this form
        s.options = r.get("configOptions") or s.options
    def open(s, job):
        s.boot(); s.session(job)
        if s.model:
            o = s.option("model")
            if o: s.choose(o, s.model, job)
            else: s.rpc("session/set_model", {"sessionId": s.native, "modelId": s.model}, job)
        s.choose(s.option("thought_level", "reasoning_effort"), s.effort, job)
        want = "plan" if s.mode == "plan" else "default"; o = s.option("mode")
        if o and want in [v.get("value") for v in s.values(o)]: s.choose(o, want, job)
        elif want in s.modes: s.rpc("session/set_mode", {"sessionId": s.native, "modeId": want}, job)
        elif want == "plan" and not s.locked: s.close(); raise Gone(f"{NAMES[s.name]} offers no read-only mode here, so it was not started")
    def catalog(s):
        s.boot(); s.session(); o, e = s.option("model"), s.option("thought_level", "reasoning_effort")
        ms = [{"id": v["value"], "name": v.get("name") or v["value"], "about": v.get("description") or ""} for v in s.values(o)] or [{"id": m["modelId"], "name": m.get("name") or m["modelId"], "about": m.get("description") or ""} for m in s.old_models.get("availableModels") or []]
        now = (o or {}).get("currentValue") or s.old_models.get("currentModelId"); out = []
        for m in ms[:24]:
            if o and e is not None:
                try: s.choose(s.option("model"), m["id"], None); e = s.option("thought_level", "reasoning_effort")
                except Gone: pass
            lv = {"extra": "xhigh", "extra_high": "xhigh", "extrahigh": "xhigh"}; out.append(dict(m, efforts=[x for x in (lv.get(str(v.get("value")).lower(), str(v.get("value")).lower()) for v in s.values(e)) if x in EFFORTS and x], older=False, default=m["id"] == now))
        if o and now: s.choose(s.option("model"), now, None)   # leave it as it was
        return out
    def interrupt(s): s.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": s.native}})
    def turn(s, job, text, images, emit):
        s.stopping = 0
        if not s.alive():
            s.open(job)
            if s.lost: text = "<context>\nThe earlier chat, as text:\n" + "".join(s.story)[-40000:] + "\n</context>\n\n" + text
            if s.name != "grok": text = f"<about>\n{s.about()}\n</about>\n\n{text}"   # Grok takes this as a rule of its own
        ok = (s.can.get("promptCapabilities") or {}).get("image"); calls = s.calls = {}; wrote = [False]; s.heard, s.hush = time.time(), False
        def on(m):
            try: return heard(m)
            finally: s.heard = time.time()   # after an answer to a question too: waiting for the user is not silence
        def heard(m):
            s.used = time.time(); k, x = m.get("method"), m.get("params") or {}
            if k == "session/request_permission": return s.control(job, m, x, calls, emit)
            if "id" in m and k: return s.send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "not supported; ask the user in plain text"}})
            if k != "session/update" or x.get("sessionId") not in (None, s.native): return
            u = x.get("update") or {}; t = u.get("sessionUpdate")
            if t == "agent_message_chunk" and (u.get("content") or {}).get("type") == "text": emit("text", u["content"].get("text", "")); wrote[0] = True
            elif t in ("tool_call", "tool_call_update"):
                c = calls.setdefault(u.get("toolCallId"), {}); c.update({a: b for a, b in u.items() if b is not None})
                if t == "tool_call":
                    if wrote[0]: emit("text", "\n\n"); wrote[0] = False
                    job.say(c.get("title") or c.get("kind")); emit("note", f"{str(c.get('title') or c.get('kind'))[:200]}\n")
                if c.get("kind") in ("edit", "delete", "move") and c.get("status") == "completed": job.files += [f for f in s.touched(c) if f not in job.files]
        r = s.rpc("session/prompt", {"sessionId": s.native, "prompt": [{"type": "text", "text": text}] + ([{"type": "image", "mimeType": a, "data": b} for a, b in images] if ok else [])}, job, on, None); s.heard = 0
        q = r.get("usage") or (r.get("_meta") or {}).get("usage") or {}; c = q.get("cachedReadTokens") or 0; i = q.get("inputTokens") or 0
        job.tin += max(0, i - c) if i >= c else i; job.tcached += c; job.tout += (q.get("outputTokens") or 0) + (q.get("thoughtTokens") or 0)
        if images and not ok: emit("text", f"\n\n*{NAMES[s.name]} could not see the attached picture.*")
        if job.cancel.is_set() or r.get("stopReason") == "cancelled": raise Cancelled()
        if r.get("stopReason") == "refusal": emit("text", f"\n\n*{NAMES[s.name]} declined this request.*")
    @staticmethod
    def touched(c):
        i = c.get("rawInput") if isinstance(c.get("rawInput"), dict) else {}
        fs = [b.get("path") for b in c.get("content") or [] if b.get("type") == "diff"] + [l.get("path") for l in c.get("locations") or []] + [i.get(k) for k in ("path", "file_path", "filePath", "target_file", "destination", "new_path")]
        return list(dict.fromkeys(str(f) for f in fs if f))
    def control(s, job, m, x, calls, emit):
        c = dict(calls.get((x.get("toolCall") or {}).get("toolCallId"), {})); c.update({k: v for k, v in (x.get("toolCall") or {}).items() if v is not None})
        i = c.get("rawInput") if isinstance(c.get("rawInput"), dict) else {}; kind = c.get("kind") or "other"; title = str(c.get("title") or kind); opts = x.get("options") or []
        def answer(ok):
            o = next((o for want in (("allow_once",) if ok else ("reject_once", "reject_always")) for o in opts if o.get("kind") == want), None)
            s.send({"jsonrpc": "2.0", "id": m["id"], "result": {"outcome": {"outcome": "selected", "optionId": o["optionId"]} if o else {"outcome": "cancelled"}}})
        cmd = i.get("command") or i.get("cmd") or i.get("CommandLine"); cmd = " ".join(map(str, cmd)) if isinstance(cmd, list) else cmd
        try:
            if job.cancel.is_set(): raise Cancelled()
            if c.get("name") == "call_mcp_tool" and i.get("ServerName") and not cmd:   # how Antigravity calls a connected tool
                who = str(i["ServerName"]); ok = True if s.helpers and who == "ai_hub" else False if s.mode == "plan" else s.permit(job, emit, "tool:" + who, f"use {who}: {i.get('ToolName')}", json.dumps(i.get("Arguments"), indent=1, ensure_ascii=False))
            elif cmd or kind == "execute":
                cmd = plain(str(cmd or title)); at = os.path.realpath(os.path.join(s.cwd, str(i.get("cwd") or i.get("Cwd") or "."))); here = (at + "/").startswith(os.path.realpath(s.cwd) + "/")
                ok = True if here and only_reads(cmd, at) else False if s.mode == "plan" else s.permit(job, emit, "command", "run a command", cmd if here else f"{cmd}\n\nin {at}", cmd)
            elif kind in ("edit", "delete", "move"):
                fs = s.touched(c); root = os.path.realpath(s.cwd) + "/"; far = [f for f in fs if not os.path.realpath(os.path.join(s.cwd, f)).startswith(root) or ".git" in os.path.normpath(f).lower().split("/")]
                names = ", ".join(f if f in far else os.path.relpath(os.path.realpath(os.path.join(s.cwd, f)), root) for f in fs) or title
                text = "\n\n".join(f"{b.get('path')}\n- {b.get('oldText') or ''}\n+ {b.get('newText') or ''}" for b in c.get("content") or [] if b.get("type") == "diff") or json.dumps(i, indent=1, ensure_ascii=False)
                if s.mode == "plan": ok = False
                elif s.mode == "edits" and kind == "edit" and fs and not far: ok = True
                else: ok = s.permit(job, emit, "delete" if kind == "delete" else "outside" if far or not fs else "edit", f"{'delete' if kind == 'delete' else 'move' if kind == 'move' else 'change'} {names}", text)
            elif s.helpers and re.match(r"(mcp__)?ai_hub(__|[ :/.-])", title): ok = True
            elif kind in ("search", "think") or (kind == "read" and all(os.path.realpath(os.path.join(s.cwd, f)).startswith(os.path.realpath(s.cwd) + "/") for f in s.touched(c)) and s.touched(c)): ok = True
            else: ok = s.permit(job, emit, "tool:" + title[:60], {"fetch": "open a web page"}.get(kind, "use " + title[:90]), json.dumps(i, indent=1, ensure_ascii=False) if i else title, easy=kind in ("fetch", "read"))
        except Cancelled: return s.send({"jsonrpc": "2.0", "id": m["id"], "result": {"outcome": {"outcome": "cancelled"}}})
        answer(ok)

class Grok(ACP):
    name = "grok"
    locked = True
    def args(s): return [PROGRAM["grok"], "agent", "--no-leader", "stdio"]
    def env(s): return dict({"GROK_DISABLE_AUTOUPDATER": "1"}, **({"GROK_SANDBOX": "read-only"} if s.mode == "plan" else {}))
    def extra(s): return {"_meta": {"rules": s.about()}}
class Gemini(ACP):
    name = "gemini"
    def args(s): return [PROGRAM["gemini"], "acp"]
    def extra(s): return {}

KINDS = {"claude": Claude, "codex": Codex, "grok": Grok, "gemini": Gemini}
def make(who, cwd, native, mode, use="solo", model=None, effort=None, helpers=True):
    """An agent set up the way the user chose in the menu. model and effort given here come first."""
    p = settings.pick(who, use); model = model or (os.environ.get("HUB_TEAM_MODEL") if use == "team" and who == "claude" else None) or p["model"] or None
    adv = p["advisor"] if p["advisor_on"] and helpers else None
    return KINDS[who](cwd, native, mode, model, catalog.fit(who, model, effort or p["effort"]), adv, catalog.fit(adv.split(":")[0], adv.partition(":")[2], p["advisor_effort"]) if adv else None, helpers)
