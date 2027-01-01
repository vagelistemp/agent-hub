"""Where everything is. One file, ~/.config/agent-hub/config.json, is read by the service, the commands and the menu bar app.
A HUB_... environment variable comes first, then the file, then the defaults below. docs/SETTINGS.md explains every entry."""
import json, os, re, shutil, sys
HOME = os.path.expanduser("~")
FILE = os.environ.get("HUB_CONFIG") or HOME + "/.config/agent-hub/config.json"
DEFAULT = {
    "port": 8010, "label": "local.agent-hub", "root": "~/.agent-hub", "projects": "~/Projects",
    "programs": {}, "extra_path": [],                                    # programs are found by themselves in the usual places
    "notes": {"vault": "", "folder": "Agent-Hub", "also_read": [], "leave_out": []},      # an Obsidian vault, or any folder of .md files
    "local": {"name": "Local model", "command": "", "models_file": "", "mlx_folder": "", "mlx_port": 8000, "port": 8001,
              "modes": {"gpu": 40, "balanced": 70, "cpu": 100},           # percent of the layers with their experts on the CPU
              "apple": False, "apple_command": "/usr/bin/fm", "apple_port": 8002,
              "titles": {},                                                # names and a few words for the app, per model
              "splash": {}, "splash_command": "", "splash_port": 8003, "splash_cache": "6G"},
    "pictures": {"name": "Pictures", "command": "", "folder": "~/Pictures/Agent Hub"},   # a picture program of your own; where the other pictures are kept
}
try: VERSION = open(os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/VERSION").read().strip()
except OSError: VERSION = "?"
def load():
    try: d = json.load(open(FILE))
    except FileNotFoundError: d = {}
    except ValueError as e: sys.exit(f"There is a mistake in {FILE}: {e}. Correct it, then run: agent-hub restart")
    try: return {k: dict(v, **(d.get(k) or {})) if isinstance(v, dict) else d.get(k, v) for k, v in DEFAULT.items()}
    except (AttributeError, TypeError, ValueError): sys.exit(f"There is a mistake in {FILE}: an entry has the wrong form. See docs/SETTINGS.md")
C = load()
def path(p): return os.path.abspath(os.path.expanduser(p)) if p else ""
def at(env, p): return os.environ[env] if env in os.environ else path(p)

ROOT = path(C["root"]); STATE = at("HUB_STATE", ROOT + "/state"); PORT = int(os.environ.get("HUB_PORT") or C["port"]); LABEL = C["label"]
PROJECTS = at("HUB_PROJECTS", C["projects"])      # where the team makes new projects
DESK = at("HUB_DESK", ROOT + "/talk")             # an empty folder for talking before there is a project
COPIES = at("GITWORK_DIR", ROOT + "/worktrees")   # the separate working copies
VAULT = at("HUB_VAULT", C["notes"]["vault"]); VAULT = os.path.realpath(VAULT) if VAULT else ""; NOTES = C["notes"]["folder"].strip("/") or "Agent-Hub"
AI, INI, MLX = path(C["local"]["command"]), path(C["local"]["models_file"]), path(C["local"]["mlx_folder"])
IMG = at("HUB_IMG", C["pictures"]["command"])

PLACES = [path(p) for p in C["extra_path"]] + [HOME + "/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", HOME + "/.npm-global/bin", HOME + "/.bun/bin"]
PATH = ":".join(PLACES + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"])
COMMAND = {"claude": "claude", "codex": "codex", "grok": "grok", "gemini": "agy", "hermes": "hermes"}
class Programs:
    """Looked up each time, so a program installed later is found without a restart."""
    def __getitem__(s, a): return os.environ.get("HUB_" + a.upper()) or path(C["programs"].get(a)) or shutil.which(COMMAND[a], path=PATH) or HOME + "/.local/bin/" + COMMAND[a]
PROGRAM = Programs()

def own_places():
    """A pattern for commands that touch the hub's own keys and settings, wherever they are kept. These are always asked."""
    out = []
    for p in {STATE, os.path.realpath(STATE), os.path.abspath(FILE), HOME + "/.config/agent-hub", ROOT + "/program"}: out.append(re.escape(p[len(HOME) + 1:] if p.startswith(HOME + "/") else p))
    return "|".join(out + [r"(127\.0\.0\.1|localhost|\[::1\]):%d\b" % PORT, re.escape(LABEL) + r"\b", r"\b(agent-hub|manage\.py)\s+(install|uninstall|restart|refresh)\b"])
