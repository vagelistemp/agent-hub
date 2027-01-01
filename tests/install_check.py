#!/usr/bin/python3 -B
"""Installs into a throwaway home (own service name, port, app folder and Hermes settings), uses it, and removes it again. Needs Hermes installed; uses stand-ins, no subscriptions.
Not part of run.py because it registers a background service for a minute:  tests/install_check.py"""
import os, sys; home = os.path.expanduser("~"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
import re, shutil as sh, stat
hermes = home + "/.local/bin/hermes"; assert os.path.exists(hermes), "Hermes is not installed"
CONF = H + "/.config/agent-hub/config.json"; HH = T + "/hermes"; L = f"test.agent-hub.{os.getpid()}"; R = H + "/.agent-hub"; APP = T + "/Apps"; YAML = HH + "/config.yaml"
for w, f in (("claude", "fakeclaude"), ("grok", "fakegrok"), ("agy", "fakeagy")): open(f"{S}/{w}", "w").write(f"#!/bin/bash\nexport FAKE_DIR='{T}'\nexec '{S}/{f}' \"$@\"\n"); os.chmod(f"{S}/{w}", 0o755)
os.makedirs(os.path.dirname(CONF)); json.dump({"label": L, "port": PORT, "programs": {"claude": S + "/claude", "codex": S + "/none", "grok": S + "/grok", "gemini": S + "/agy", "hermes": hermes}}, open(CONF, "w"))
ORIG = '# my own comment\nmodel:\n  default: "mine-1"   # keep me\n  provider: "mine"\n\nproviders:\n  mine:            # my provider\n    name: "Mine"\n    base_url: "http://127.0.0.1:1/v1"\n    model: "mine-1"\n'
os.makedirs(HH); open(YAML, "w").write(ORIG); env = {k: v for k, v in os.environ.items() if not k.startswith(("HUB_", "FAKE_", "GITWORK"))}; env.update(HOME=H, HERMES_HOME=HH, PATH="/usr/bin:/bin:/usr/sbin:/sbin")
def sh_(*a, **k): r = subprocess.run(a, env=env, stdin=subprocess.DEVNULL, stdout=-1, stderr=-2, text=True, timeout=300, **k); return r.returncode, r.stdout
before = ORIG
ME = REPO + "/install.sh"; opts = ["--yes", "--no-open", "--app-dir", APP]; loaded = lambda: subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{L}"], stdout=-3, stderr=-3).returncode == 0
try:
    with socket.socket() as s: s.bind(("127.0.0.1", PORT)); s.listen(); c, o = sh_(ME, *opts)
    check("port in use: refused, nothing changed", c == 1 and "already uses port" in o and not os.path.exists(R) and open(YAML).read() == before and not loaded(), o)
    c, o = sh_(ME, "--no-open", "--app-dir", APP); check("asks before it starts", c == 1 and "Go on?" in o and not os.path.exists(R), o)
    os.makedirs(H + "/.local/bin", exist_ok=True); open(H + "/.local/bin/gitwork", "w").write("mine\n")
    t = time.time(); c, o = sh_(ME, *opts); print(o); check(f"installs ({time.time() - t:.0f} s)", c == 0 and "Done." in o, o[-1500:]); y = open(YAML).read()
    check("Hermes: entries added, the rest is as it was", all(x in y for x in ("hub-claude:", "hub-grok:", "hub-gemini:", "hub-together:")) and "hub-codex" not in y and "# my own comment" in y and "# keep me" in y and "# my provider" in y and 'default: "mine-1"' in y, y)
    check("your own command of the same name is kept", open(H + "/.local/bin/gitwork").read() == "mine\n" and os.path.islink(H + "/.local/bin/ask-grok"))
    check("keys are private", all(stat.S_IMODE(os.stat(f"{R}/state/{k}.key").st_mode) == 0o600 for k in ("client", "control")) and stat.S_IMODE(os.stat(R).st_mode) == 0o700)
    check("signed app", subprocess.run(["codesign", "--verify", APP + "/Agent Hub.app"]).returncode == 0); pics = T + "/pics"; os.makedirs(pics)
    r = subprocess.run([APP + "/Agent Hub.app/Contents/MacOS/AIHub"], env=dict(env, HUB_RENDER=pics), stdout=-1, stderr=-2, text=True, timeout=90); check("app talks to this service, not another", os.path.exists(pics + "/Agents-team.png") and f"connected on port {PORT}, {R}/program/" in r.stdout, r.stdout[-900:])   # drawn only with data from the service
    if os.environ.get("KEEP_PICS"): sh.copytree(pics, os.environ["KEEP_PICS"], dirs_exist_ok=True) if sys.version_info >= (3, 8) else None
    d = project("demo"); c, o = sh_(hermes, "-z", "hello there", "-m", "grok-m-fast", "--provider", "hub-grok", "--in", d); check("a real Hermes chat reaches the provider", c == 0 and "m-fast" in o, o[-900:])
    c, o = sh_(H + "/.local/bin/ask-gemini", d, "say hi"); check("handoff command works", c == 0 and "Done by Gemini" in o, o)
    c, o = sh_(H + "/.local/bin/agent-hub", "status"); check("status", c == 0 and re.search(r"Codex +not installed", o) and re.search(r"Grok +ready", o), o)
    open(YAML, "a").write("\n# added later\nmy_own_later_edit: 1\n"); c, o = sh_(ME, *opts); y = open(YAML).read(); check("installing again works and changes nothing of yours", c == 0 and y.count("hub-grok:") == 1 and "added later" in y and open(H + "/.local/bin/gitwork").read() == "mine\n", (o[-900:], y))
    c, o = sh_(H + "/.local/bin/agent-hub", "refresh"); check("refresh", c == 0 and "Grok" in o, o)
    os.makedirs(R + "/worktrees/open-task"); open(R + "/worktrees/open-task/x", "w").write("x")
    c, o = sh_(H + "/.local/bin/agent-hub", "uninstall"); print(o); y = open(YAML).read(); check("uninstall", c == 0 and "removed" in o and not loaded(), o)
    y = re.sub(r"plugins:\n(  .*\n)+_default_plugins_installed:\n(  .*\n)+", "", y)   # Hermes adds this block itself at its first chat
    check("Hermes' settings are the original plus your later edit", y.replace("\n# added later\nmy_own_later_edit: 1\n", "") .strip() == before.strip(), y)
    check("nothing of ours is left, your things are", not os.path.exists(APP + "/Agent Hub.app") and [f for f in os.listdir(H + "/.local/bin") if not f.startswith("hermes")] == ["gitwork"]   # Hermes puts its own commands there
           and not os.listdir(H + "/Library/LaunchAgents") and os.path.exists(R + "/worktrees/open-task/x") and os.path.exists(R + "/state") and not os.path.exists(R + "/program"), os.listdir(R))
    c, o = sh_(ME, *opts, "--no-app", "--no-hermes"); c2, o2 = sh_(H + "/.local/bin/agent-hub", "uninstall", "--all"); check("without app and Hermes; uninstall --all", c == 0 and c2 == 0 and not os.path.exists(R + "/state") and not os.path.exists(CONF) and os.path.exists(R + "/worktrees/open-task/x"), (o, o2))
finally:
    subprocess.run(["pkill", "-f", T + "/hermes/"]); subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{L}"], stdout=-3, stderr=-3)
done()
