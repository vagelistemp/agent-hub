#!/usr/bin/python3 -I
"""Agent Hub: set up, look after and remove it.

  ./install.sh                  set up everything (same as: manage.py install)
  agent-hub status              is it running, who is signed in
  agent-hub refresh             put the providers' current models into Hermes' picker
  agent-hub restart             restart the background service
  agent-hub uninstall           remove it; your settings, history and working copies stay
  agent-hub uninstall --all     also remove settings and history

Options for install:
  --vault DIR       let the agents use your notes (an Obsidian vault or any folder of .md files)
  --port N          local port (default 8010)          --app-dir DIR   where the menu bar app goes (default ~/Applications)
  --no-app          without the menu bar app           --no-open       do not start the app now
  --no-hermes       do not touch Hermes' settings      --yes           do not ask before starting

Everything it adds is written down in ~/.agent-hub/install.json, and only that is removed again."""
import argparse, http.client, json, os, plistlib, pwd, shutil, signal, socket, subprocess, sys, time
HERE = os.path.dirname(os.path.realpath(__file__)); sys.path.insert(0, HERE + "/service"); sys.dont_write_bytecode = True
import config
from config import HOME, C, FILE, path
CLOUD = {"claude": "Claude", "codex": "Codex", "grok": "Grok", "gemini": "Gemini"}
LOGIN = {"claude": "claude auth login", "codex": "codex login", "grok": "grok login", "gemini": "agy acp --login"}
HERMES = os.environ.get("HERMES_HOME") or HOME + "/.hermes"
BIN = HOME + "/.local/bin"

class Stop(Exception): pass
def say(*a): print(*a, flush=True)
def run(*a, **k): return subprocess.run(a, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **k)
def paths():
    r = path(C["root"]); return {"root": r, "program": r + "/program", "note": r + "/install.json", "plist": f"{HOME}/Library/LaunchAgents/{C['label']}.plist", "job": f"gui/{os.getuid()}/{C['label']}"}
def noted():
    try: return json.load(open(paths()["note"]))
    except (OSError, ValueError): return {}
def write(p, text, mode=0o644):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".new", "w") as f: os.fchmod(f.fileno(), mode); f.write(text)
    os.replace(p + ".new", p)
def note(d): write(paths()["note"], json.dumps(d, indent=1) + "\n", 0o600)
def hub(p, key="control"):
    c = http.client.HTTPConnection("127.0.0.1", C["port"], timeout=40); k = open(path(C["root"]) + f"/state/{key}.key").read().strip()
    c.request("GET", p, headers={"Authorization": "Bearer " + k}); r = c.getresponse(); d = json.loads(r.read())
    if r.status != 200: raise OSError(d)
    return d
def ours():
    """The running hub's state when it is this installation, else None."""
    try: return hub("/hub/state")
    except (OSError, ValueError, http.client.HTTPException): return None

# ---- before anything is changed
def check(a, old):
    p = paths(); bad = []
    if sys.platform != "darwin": raise Stop("Agent Hub runs on macOS only for now.")
    if run("/usr/bin/xcode-select", "-p").returncode: raise Stop("Apple's Command Line Tools are missing. Run  xcode-select --install  and then this again.")
    have = [k for k in CLOUD if os.path.exists(config.PROGRAM[k])]
    if not have: bad.append("None of Claude Code, Codex, Grok or Antigravity was found. Install at least one and sign in to it (README, step 1).")
    if not a.no_hermes and not os.path.exists(config.PROGRAM["hermes"]): bad.append("Hermes Agent was not found. Install it first, or use --no-hermes.")
    if not old:
        if os.path.exists(p["plist"]) or run("/bin/launchctl", "print", p["job"]).returncode == 0: bad.append(f"A background service named {C['label']} already exists. Choose another \"label\" in {FILE}.")
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", C["port"])) == 0: bad.append(f"Something else already uses port {C['port']}. Choose another one with --port.")
    app = path(a.app_dir) + "/Agent Hub.app"
    if not a.no_app and os.path.exists(app) and old.get("app") != app: bad.append(f"{app} already exists and was not put there by this installer.")
    if a.vault and not os.path.isdir(path(a.vault)): bad.append(f"There is no folder {a.vault}.")
    if bad: raise Stop("\n".join(bad))
    return have

def settings(a):
    """Writes only what was asked for; everything else in the file stays."""
    try: d = json.load(open(FILE))
    except FileNotFoundError: d = {}
    if a.port: d["port"] = a.port
    if a.vault: d["notes"] = dict(d.get("notes") or {}, vault=path(a.vault))
    extra = d.get("extra_path") or []   # programs in unusual places, as this Terminal finds them
    for k, cmd in config.COMMAND.items():
        f = shutil.which(cmd, path=os.environ.get("PATH", ""))
        if f and not shutil.which(cmd, path=config.PATH) and os.path.dirname(f) not in extra: extra.append(os.path.dirname(f))
    if extra: d["extra_path"] = extra
    return d

def install(a):
    global C
    new = settings(a); C.clear(); C.update({k: dict(v, **(new.get(k) or {})) if isinstance(v, dict) else new.get(k, v) for k, v in config.DEFAULT.items()})
    config.PLACES[:0] = [path(x) for x in C["extra_path"]]; config.PATH = ":".join(config.PLACES + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    old = noted(); p = paths(); a.app_dir = a.app_dir or os.path.dirname(old.get("app") or "~/Applications/x"); have = check(a, old)
    say("This sets up Agent Hub:"); say(f"  service   {p['program']}, on 127.0.0.1:{C['port']}, starts at login")
    if not a.no_app: say(f"  app       {path(a.app_dir)}/Agent Hub.app (built on this Mac, about a minute)")
    if not a.no_hermes: say(f"  Hermes    adds entries to its model picker; a copy of its settings is kept first")
    say(f"  commands  agent-hub, gitwork, ask-claude and others in {BIN}"); say("  found     " + ", ".join(CLOUD[k] for k in have))
    if not a.yes and input("Go on? [y/N] ").strip().lower() not in ("y", "yes"): raise Stop("Nothing was changed.")
    if new or not os.path.exists(FILE): write(FILE, json.dumps(new, indent=1) + "\n", 0o600)
    n = dict(old, version=1); os.makedirs(p["root"], mode=0o700, exist_ok=True); note(n)
    # program
    if HERE != p["program"]:
        for x in ("service", "bin", "hermes", "docs", "app"):
            shutil.rmtree(f"{p['program']}/{x}", ignore_errors=True); shutil.copytree(f"{HERE}/{x}", f"{p['program']}/{x}", symlinks=True, ignore=shutil.ignore_patterns("__pycache__", "build", ".DS_Store"))
        for x in ("manage.py", "install.sh", "README.md", "CHANGELOG.md", "VERSION", "LICENSE"): shutil.copy2(f"{HERE}/{x}", p["program"])
    # commands
    links = n.setdefault("links", {}); os.makedirs(BIN, exist_ok=True)
    for name, to in {"agent-hub": "manage.py", "gitwork": "service/gitwork.py", **{"ask-" + k: "bin/ask" for k in CLOUD}}.items():
        f, to = f"{BIN}/{name}", f"{p['program']}/{to}"
        if os.path.lexists(f) and links.get(f) != to: say(f"  kept your own {f}"); continue
        if os.path.lexists(f): os.unlink(f)
        os.symlink(to, f); links[f] = to
    note(n)
    # service
    os.makedirs(p["root"] + "/logs", exist_ok=True); env = {"HUB_CONFIG": FILE}
    if HOME != pwd.getpwuid(os.getuid()).pw_dir: env["HOME"] = HOME
    log = p["root"] + "/logs/hub.log"; n["plist"] = p["plist"]; note(n)
    write(p["plist"], plistlib.dumps({"Label": C["label"], "ProgramArguments": ["/usr/bin/python3", "-I", "-B", p["program"] + "/service/hub.py"], "EnvironmentVariables": env, "RunAtLoad": True, "KeepAlive": True,
                                      "ProcessType": "Interactive", "ExitTimeOut": 40, "StandardOutPath": log, "StandardErrorPath": log}).decode())
    start(p); say("The service is running.")
    # app
    if not a.no_app:
        app = path(a.app_dir) + "/Agent Hub.app"; r = run("/bin/bash", p["program"] + "/app/build.sh", "install", env=dict(os.environ, APP_DIR=path(a.app_dir), BUNDLE_ID=C["label"] + ".menu"))
        if r.returncode: raise Stop("The menu bar app could not be built:\n" + r.stdout[-1500:])
        shutil.rmtree(p["program"] + "/app/build", ignore_errors=True); quit_app(app)
        if old.get("app") not in (None, app): quit_app(old["app"]); shutil.rmtree(old["app"], ignore_errors=True)   # moved to another folder
        n["app"] = app; note(n); say(f"The app is in {app}.")
        if not a.no_open: run("/usr/bin/open", app)
    if not a.no_hermes: to_hermes(n)
    say("\nDone. " + status_text()); say("Next: open Hermes, pick Claude, Codex, Grok, Gemini or Together in the model list, and start a chat in a project. Guide: " + p["program"] + "/README.md")
    if BIN not in os.environ.get("PATH", "").split(":"): say(f"For the commands, add this line to ~/.zshrc:  export PATH=\"$HOME/.local/bin:$PATH\"")

def start(p):
    run("/bin/launchctl", "bootout", p["job"])
    for _ in range(100):   # it lets running work end first
        if run("/bin/launchctl", "print", p["job"]).returncode: break
        time.sleep(.5)
    r = run("/bin/launchctl", "bootstrap", f"gui/{os.getuid()}", p["plist"])
    for _ in range(60):
        time.sleep(.5)
        if ours(): return
    raise Stop(f"The service did not start. {r.stdout.strip()} See {p['root']}/logs/hub.log")

# ---- Hermes. Only its own `hermes config` command writes to its settings, so comments and the rest stay as they are.
def hermes(*a): return run(config.PROGRAM["hermes"], "config", *a, env=dict(os.environ, HERMES_HOME=HERMES, PATH=config.PATH))
def entries():
    """One entry per provider that is installed and signed in, with the models it offers now."""
    end = time.time() + 45; base = f"http://127.0.0.1:{C['port']}/agents"; out = {}; key = path(C["root"]) + "/state/client.key"
    while True:
        ag = ours()["agents"]; waiting = [k for k in CLOUD if ag[k]["installed"] and not ag[k]["models"] and not ag[k]["problem"]]
        if not waiting or time.time() > end: break
        time.sleep(1)
    common = {"key_cmd": f"cat '{key}'", "session_affinity_header": "X-Hermes-Session", "request_timeout_seconds": 7200, "stale_timeout_seconds": 7200}
    for k, name in list(CLOUD.items()) + [("together", "Together")]:
        if k in CLOUD and not ag[k]["models"]: continue
        ms = hub(f"/agents/{k}/v1/models", "client")["data"]; first = next((m["id"] for m in ms if m["default"]), ms[0]["id"])
        out["hub-" + k] = dict(common, name=name, base_url=f"{base}/{k}/v1", model=first, models={m["id"]: dict({"context_length": m["context_length"]}, **({"reasoning_efforts": m["reasoning_efforts"]} if m["reasoning_efforts"] else {})) for m in ms})
    out["hub-together"]["discover_models"] = False
    return out, [k for k in CLOUD if ag[k]["installed"] and not ag[k]["models"]]
def to_hermes(n):
    done = n.setdefault("hermes", {"home": HERMES, "providers": [], "copies": []}); conf = HERMES + "/config.yaml"; made = []
    if os.path.exists(conf): b = f"{paths()['root']}/backups/hermes-config-{time.strftime('%Y%m%d-%H%M%S')}.yaml"; os.makedirs(os.path.dirname(b), mode=0o700, exist_ok=True); shutil.copy2(conf, b); os.chmod(b, 0o600)
    all_, missing = entries()
    for k, e in all_.items():
        mine = k in done["providers"]; there = hermes("get", "providers." + k).returncode == 0
        if there and not mine: say(f"  Hermes already has its own entry {k}; it was left alone."); continue
        todo = [("models", e["models"]), ("model", e["model"]), ("base_url", e["base_url"]), ("key_cmd", e["key_cmd"])] if there else [("", e)]   # your own changes to the entry stay
        for f, v in todo:
            r = hermes("set", f"providers.{k}" + ("." + f if f else ""), v if isinstance(v, str) else json.dumps(v))
            if r.returncode: raise Stop(f"Hermes did not accept the entry {k}: {r.stdout.strip()[-400:]}")
        if not mine: done["providers"].append(k); note(n)
        made.append(e["name"])
    copies = [("skills/git-projects", "skills/software-development/git-projects")] + ([("plugins/pictures", "plugins/image_gen/agent-hub-pictures")] if C["pictures"]["command"] else [])
    for src, dst in copies:
        dst = f"{HERMES}/{dst}"
        if os.path.exists(dst) and dst not in done["copies"]: say(f"  kept your own {dst}"); continue
        shutil.rmtree(dst, ignore_errors=True); shutil.copytree(f"{paths()['program']}/hermes/{src}", dst)
        if dst not in done["copies"]: done["copies"].append(dst)
    note(n); say("In Hermes' model picker now: " + (", ".join(made) or "nothing new") + ". Restart Hermes if it is open.")
    for k in missing: say(f"  {CLOUD[k]} is not ready. Run  {LOGIN[k]}  once, then  agent-hub refresh")

# ---- later
def status_text():
    s = ours()
    if not s: return f"The service is not answering on port {C['port']}."
    say(""); [say(f"  {CLOUD[k]:8}{'not installed' if not s['agents'][k]['installed'] else 'not signed in: ' + LOGIN[k] if 'signed in' in s['agents'][k]['problem'] else s['agents'][k]['problem'] or 'ready' if s['agents'][k]['models'] else 'checking'}") for k in CLOUD]
    return f"Agent Hub {config.VERSION}. The service is running on port {C['port']}."
def need():
    n = noted()
    if not n: raise Stop("Agent Hub is not installed.")
    return n
def status(a): need(); say(status_text())
def restart(a): need(); start(paths()); say("Restarted.")
def refresh(a):
    n = need()
    if not ours(): raise Stop("The service is not running. Try  agent-hub restart")
    c = http.client.HTTPConnection("127.0.0.1", C["port"], timeout=40); k = open(path(C["root"]) + "/state/control.key").read().strip()
    c.request("POST", "/hub/refresh", "{}", {"Authorization": "Bearer " + k}); c.getresponse().read(); time.sleep(8); to_hermes(n)
def quit_app(app):
    for l in run("/bin/ps", "-axo", "pid=,comm=").stdout.splitlines():
        pid, _, exe = l.strip().partition(" ")
        if exe.strip().startswith(app + "/"): os.kill(int(pid), signal.SIGTERM); time.sleep(1)
def uninstall(a):
    n = need(); p = paths(); s = ours()
    if s and s["jobs"] and not a.yes: raise Stop("Work is still running. Stop it first, or add --yes.")
    h = n.get("hermes") or {}
    if h.get("providers") and os.path.exists(config.PROGRAM["hermes"]):
        global HERMES; HERMES = h["home"]
        used = hermes("get", "model.provider").stdout.strip()
        for k in list(h["providers"]):
            if hermes("get", "providers." + k).returncode == 0 and hermes("unset", "providers." + k).returncode: say(f"  could not remove providers.{k} from Hermes"); continue
            h["providers"].remove(k); note(n)
        if used.strip("'\"").startswith("hub-"): say(f"  Hermes still starts new chats with {used}. Pick another model there.")
    for d in h.get("copies", []): shutil.rmtree(d, ignore_errors=True)
    if n.get("app"): quit_app(n["app"]); shutil.rmtree(n["app"], ignore_errors=True); run("/usr/bin/defaults", "delete", C["label"] + ".menu")
    run("/bin/launchctl", "bootout", p["job"])
    for _ in range(100):
        if run("/bin/launchctl", "print", p["job"]).returncode: break
        time.sleep(.5)
    if n.get("plist") and os.path.exists(n["plist"]): os.unlink(n["plist"])
    for f, to in n.get("links", {}).items():
        if os.path.islink(f) and os.readlink(f) == to: os.unlink(f)
    if h.get("providers"): raise Stop("Removed, except for these Hermes entries: " + ", ".join(h["providers"]) + ". Run this again when Hermes works.")
    os.unlink(p["note"]); shutil.rmtree(p["program"], ignore_errors=True); shutil.rmtree(p["root"] + "/talk", ignore_errors=True); shutil.rmtree(p["root"] + "/splash-cache", ignore_errors=True); left = p["root"] + "/worktrees"
    if a.all:
        for x in ("state", "logs"): shutil.rmtree(f"{p['root']}/{x}", ignore_errors=True)
        if os.path.exists(FILE): os.unlink(FILE)
    say("Agent Hub is removed." + ("" if a.all else f" Your settings and history are still in {p['root']}/state and {FILE}."))
    if os.path.isdir(left) and any(os.scandir(left)): say(f"Kept: unfinished work in {left}")
    if os.path.isdir(p["root"] + "/backups"): say(f"Kept: copies of Hermes' settings in {p['root']}/backups")

def main():
    q = argparse.ArgumentParser(add_help=False); q.add_argument("what", nargs="?", default="help"); q.add_argument("--port", type=int); q.add_argument("--vault"); q.add_argument("--app-dir")
    for f in ("no-app", "no-open", "no-hermes", "yes", "all", "help"): q.add_argument("--" + f, action="store_true")
    a = q.parse_args(); do = {"install": install, "uninstall": uninstall, "status": status, "refresh": refresh, "restart": restart}.get(a.what)
    if a.help or not do: say(__doc__); return
    try: do(a)
    except Stop as e: say(f"\n{e}"); sys.exit(1)
    except (KeyboardInterrupt, EOFError): say("\nStopped."); sys.exit(1)
if __name__ == "__main__": main()
