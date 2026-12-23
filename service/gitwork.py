#!/usr/bin/python3 -I
"""gitwork: safe git for bigger projects. Every task gets its own copy of the project, so your files are never touched until you finish it.

  gitwork start NAME        new working copy for a task; prints its folder
  gitwork list              open tasks, and what changed in each
  gitwork save "MESSAGE"    save point (commit everything)            [run inside the task's folder]
  gitwork test [COMMAND]    run the tests; a COMMAND given once is remembered for the project
  gitwork diff              everything changed since the task started
  gitwork update            bring in what changed in the main copy meanwhile
  gitwork undo              go back one save point (the undone work is kept, see gitwork list)
  gitwork finish [NAME]     test, then merge into the branch the task started from, and tidy up
  gitwork undo-finish       undo the last finish with a new commit
  gitwork drop NAME         close a task without merging (its work is kept in a backup)

Nothing here pushes, rewrites shared history or deletes work without a backup."""
import hashlib, os, re, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from config import HOME, COPIES

class Stop(Exception): pass
def git(d, *a, ok=False, raw=False):
    r = subprocess.run(["git", "-C", d, *a], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
    if ok: return r.returncode == 0
    if r.returncode: raise Stop(f"git {a[0]} failed: {(r.stderr or r.stdout).strip()[-600:]}")
    return r.stdout if raw else r.stdout.strip()
def slug(n): return re.sub(r"[^a-z0-9]+", "-", str(n).lower()).strip("-")[:40] or "task"
def ready(d):
    """An empty folder becomes a git project with an empty first version. A folder with anything in it is left alone. True when it did something."""
    if [f for f in os.listdir(d) if f not in (".git", ".DS_Store")]: return False
    if not os.path.exists(os.path.join(d, ".git")):
        if git(d, "rev-parse", "--is-inside-work-tree", ok=True): return False   # part of a bigger project
        git(d, "init", "-q")
    if git(d, "rev-parse", "--verify", "HEAD", ok=True) or git(d, "diff", "--cached", "--quiet", ok=True) is False: return False
    git(d, *who(d), "commit", "-q", "--allow-empty", "-m", "First version"); return True
SECRET = r"(^|/)(\.env(\.(?!example|sample)[\w.]+)?|id_[a-z0-9]+|.*\.(pem|p12|key)|credentials\.json)$"
JUNK = {"node_modules", ".venv", "venv", "__pycache__", ".DS_Store"}
LEFT_OUT = "\n# Added by gitwork: never saved in the project's history\n" + "\n".join(sorted(JUNK)) + "\n.env\n.env.*\n!.env.example\n!.env.sample\n*.pem\n*.p12\n*.key\nid_rsa*\nid_ed25519*\nid_ecdsa*\ncredentials.json\n"
def is_ready(d): return git(d, "rev-parse", "--is-inside-work-tree", ok=True) and git(d, "rev-parse", "--verify", "HEAD", ok=True)
def shelf(d):
    """A folder that holds several projects is not a project itself."""
    if os.path.exists(os.path.join(d, ".git")): return False
    try: return sum(os.path.exists(os.path.join(d, x, ".git")) for x in os.listdir(d)) >= 2
    except OSError: return False
def trouble(d, files=20000, size=1_000_000_000):
    """Why this folder should not be made a git project automatically, or ''."""
    if is_ready(d): return ""
    if not os.path.exists(os.path.join(d, ".git")) and git(d, "rev-parse", "--is-inside-work-tree", ok=True): return "It is inside another git project that has no saved version yet."
    n = b = 0
    for r, ds, fs in os.walk(d):
        if r != d and (".git" in ds or ".git" in fs): return f"It contains another git project ({os.path.relpath(r, d)})."
        ds[:] = [x for x in ds if x not in JUNK and x != ".git"]
        for f in fs:
            n += 1
            try: b += os.lstat(os.path.join(r, f)).st_size
            except OSError: pass
        if n > files or b > size: return f"It is very big (more than {files:,} files or {size // 1_000_000_000} GB)."
    return ""
def prepare(d):
    """Make any folder a git project with a first version, so it can be worked on safely. Files are only read. Returns the names left out, or None when nothing was needed."""
    if is_ready(d): return None
    why = trouble(d)
    if why: raise Stop("I did not make this folder a git project. " + why)
    if ready(d): return []
    mine = not os.path.exists(os.path.join(d, ".git"))
    try:
        if mine: git(d, "init", "-q", "-b", "main")
        ex = os.path.join(git(d, "rev-parse", "--absolute-git-dir"), "info", "exclude"); os.makedirs(os.path.dirname(ex), exist_ok=True)
        old = open(ex).read() if os.path.exists(ex) else ""
        if "Added by gitwork" not in old: open(ex, "a").write(LEFT_OUT)
        git(d, "add", "-A"); bad = [f for f in git(d, "-c", "core.quotepath=off", "diff", "--cached", "--name-only").splitlines() if re.search(SECRET, f, re.I)]
        if bad: git(d, "rm", "-q", "--cached", "--", *bad); open(ex, "a").write("".join("/" + re.sub(r"([\\*?\[ ])", r"\\\1", f) + "\n" for f in bad))
        out = [f for f in git(d, "ls-files", "-o", "-i", "--directory", "--exclude-standard").splitlines() if re.search(SECRET, f, re.I)]
        git(d, *who(d), "commit", "-q", "--allow-empty", "-m", "First version"); return sorted(set(out))
    except (Stop, OSError):
        if mine: shutil.rmtree(os.path.join(d, ".git"), ignore_errors=True)   # only what was made a moment ago
        raise
def new(shelf_, name):
    """A new project folder that did not exist before."""
    n, i = slug(name), 2; p = os.path.join(shelf_, n); os.makedirs(shelf_, exist_ok=True)
    while True:
        try: os.mkdir(p); break
        except FileExistsError: p = os.path.join(shelf_, f"{n}-{i}"); i += 1
    git(p, "init", "-q", "-b", "main"); git(p, *who(p), "commit", "-q", "--allow-empty", "-m", "First version"); return p
def main_copy(d):
    if not git(d, "rev-parse", "--is-inside-work-tree", ok=True): raise Stop("This folder is not a git project. To make it one: git init && git add -A && git commit -m \"First version\"")
    if not git(d, "rev-parse", "--verify", "HEAD", ok=True): raise Stop("This git project has no commits yet. Make the first one: git add -A && git commit -m \"First version\"")
    return re.search(r"^worktree (.+)$", git(d, "worktree", "list", "--porcelain"), re.M).group(1)
def home(m): return f"{COPIES}/{os.path.basename(m)}-{hashlib.sha1(m.encode()).hexdigest()[:6]}"
def cfg(m, k, v=None):
    if v is not None: git(m, "config", "--local", k, v); return v
    r = subprocess.run(["git", "-C", m, "config", "--local", "--get", k], stdout=subprocess.PIPE, text=True); return r.stdout.strip()
def dirty(d): return bool(git(d, "status", "--porcelain"))
def branch(d): return git(d, "rev-parse", "--abbrev-ref", "HEAD")
def who(d): return [] if git(d, "config", "user.email", ok=True) else ["-c", "user.name=Agent Hub", "-c", "user.email=agent-hub@localhost"]
def start(d, name, base=None):
    m = main_copy(d); n = slug(name); b = "task/" + n; p = f"{home(m)}/{n}"; i = 2
    while os.path.exists(p) or git(m, "rev-parse", "--verify", "refs/heads/" + b, ok=True): b, p = f"task/{n}-{i}", f"{home(m)}/{n}-{i}"; i += 1
    base = base or branch(m)
    if base == "HEAD": raise Stop("The project is not on a branch. Switch to one first, for example: git switch main")
    os.makedirs(home(m), exist_ok=True); git(m, "worktree", "add", "-q", "-b", b, p, base); cfg(m, f"branch.{b}.gitworkbase", base); cfg(m, f"branch.{b}.gitworkstart", git(p, "rev-parse", "HEAD"))
    return p
def task(d):
    m = main_copy(d); top = git(d, "rev-parse", "--show-toplevel"); b = branch(top); base = cfg(m, f"branch.{b}.gitworkbase")
    if os.path.realpath(top) == os.path.realpath(m) or not base: raise Stop("This is the main copy. Start a task first: gitwork start NAME, then work in the folder it prints")
    return m, top, b, base, cfg(m, f"branch.{b}.gitworkstart")
def save(d, msg):
    m, top, *_ = task(d)
    git(top, "add", "-A")
    if git(top, "diff", "--cached", "--quiet", ok=True): return ""
    names = [n for n in git(top, "diff", "--cached", "--name-only", "--diff-filter=A").splitlines() if re.search(SECRET, n)]
    if names: git(top, "reset", "-q"); raise Stop("These look like secrets and were not saved: " + ", ".join(names) + ". Add them to .gitignore first")
    git(top, *who(top), "commit", "-q", "-m", msg); return git(top, "rev-parse", "--short", "HEAD")
def find_tests(d):
    h = lambda *f: any(os.path.exists(f"{d}/{x}") for x in f)
    if h("package.json"):
        import json
        try: t = json.load(open(d + "/package.json")).get("scripts", {}).get("test", "")
        except ValueError: t = ""
        if t and "no test specified" not in t: return "npm test --silent"
    if h("Cargo.toml"): return "cargo test -q"
    if h("go.mod"): return "go test ./..."
    if h("Package.swift"): return "swift test"
    fs = [f for f in git(d, "ls-files", "-co", "--exclude-standard").splitlines() if re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", f)]
    if fs:
        if h("pytest.ini", "conftest.py") or any("import pytest" in open(f"{d}/{f}", errors="replace").read() for f in fs[:30]): return "python3 -m pytest -q"
        return "python3 -m unittest" if any("/" not in f for f in fs) else "python3 -m unittest discover -s " + os.path.dirname(fs[0])
    return ""
def test_command(d): return cfg(main_copy(d), "gitwork.test") or find_tests(git(d, "rev-parse", "--show-toplevel"))
def run_tests(d, command, timeout=900, on_start=None):
    p = subprocess.Popen(["/bin/bash", "-c", command], cwd=d, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True, env=dict(os.environ, CI="1", PYTHONDONTWRITEBYTECODE="1"))
    if on_start: on_start(p)
    try: out = p.communicate(timeout=timeout)[0]
    except subprocess.TimeoutExpired: os.killpg(p.pid, 9); return False, f"The tests did not finish in {timeout // 60} minutes"
    return p.returncode == 0, out[-6000:]
def merge(m, b, msg):
    """Merge branch b into the copy m; on a conflict everything is put back."""
    before = git(m, "rev-parse", "HEAD")
    if not git(m, *who(m), "merge", "-q", "--no-ff", "-m", msg, b, ok=True):
        files = git(m, "diff", "--name-only", "--diff-filter=U"); git(m, "merge", "--abort", ok=True); raise Stop("The same lines were changed in both places: " + (files.replace("\n", ", ") or "see git status"))
    return before
def close(m, p, b, keep):
    if keep: git(m, "update-ref", f"refs/gitwork/{b.split('/', 1)[1]}-{time.strftime('%Y%m%d-%H%M%S')}", b)
    git(m, "worktree", "remove", "--force", p); git(m, "branch", "-q", "-D", b)
def find(d, name):
    m = main_copy(d); b = "task/" + slug(name); p = f"{home(m)}/{slug(name)}"
    if not os.path.isdir(p): raise Stop(f"No open task called {name}. Open tasks: " + (", ".join(t[0] for t in tasks(m)) or "none"))
    return m, p, b
def tasks(m):
    out = []
    for p, b in re.findall(r"^worktree (.+)\nHEAD .+\nbranch refs/heads/(task/.+)$", git(m, "worktree", "list", "--porcelain"), re.M):
        s = cfg(m, f"branch.{b}.gitworkstart")
        if s: out.append((b[5:], p, git(p, "rev-list", "--count", s + "..HEAD"), dirty(p)))
    return out
def finish(d, name=None, test=True):
    m, top, b, base, _ = task(find(d, name)[1] if name else d)
    if dirty(top): raise Stop('There is unsaved work. Run: gitwork save "MESSAGE"')
    if branch(m) != base: raise Stop(f"The main copy is on '{branch(m)}', but this task started from '{base}'. Switch it first: git -C \"{m}\" switch {base}")
    if dirty(m): raise Stop(f"The main copy has uncommitted changes. Commit or stash them first in {m}")
    if not git(top, "merge-base", "--is-ancestor", base, "HEAD", ok=True): raise Stop("The main copy has newer work. Run: gitwork update, check the result, then finish again")
    c = test_command(top) if test else ""
    if c:
        ok, out = run_tests(top, c)
        if not ok: raise Stop(f"Not merged, because the tests failed ({c}):\n{out[-2500:]}")
        if dirty(top): raise Stop("The tests changed files in the task's folder. Save them or add them to .gitignore, then finish again")
    before = merge(m, b, f"Merge {b}"); cfg(m, "gitwork.lastfinish", git(m, "rev-parse", "HEAD")); close(m, top, b, True)
    return f"Merged {b} into {base}" + (f" (tests passed: {c})" if c else " (no tests found)") + ". To take it back: gitwork undo-finish"
def undo_finish(d):
    m = main_copy(d); s = cfg(m, "gitwork.lastfinish")
    if not s or not git(m, "merge-base", "--is-ancestor", s, "HEAD", ok=True): raise Stop("There is no finished task to undo here")
    if dirty(m): raise Stop("The main copy has uncommitted changes. Commit or stash them first")
    if not git(m, *who(m), "revert", "--no-edit", "-m", "1", s, ok=True): git(m, "revert", "--abort", ok=True); raise Stop("Later changes depend on it, so it cannot be undone automatically")
    git(m, "config", "--local", "--unset", "gitwork.lastfinish", ok=True); return "The last finish was undone with a new commit"
def undo(d):
    m, top, b, base, s = task(d)
    if git(top, "rev-parse", "HEAD") == s and not dirty(top): raise Stop("There is nothing to undo")
    ref = f"refs/gitwork/{b[5:]}-undo-{time.strftime('%Y%m%d-%H%M%S')}"
    if dirty(top): git(top, "add", "-A"); git(top, *who(top), "commit", "-q", "--no-verify", "-m", "Undone work"); 
    git(top, "update-ref", ref, "HEAD"); git(top, "reset", "-q", "--hard", "HEAD~1"); return f"Went back one step. The undone work is kept as {ref}"
def main(a):
    d = os.getcwd(); c = a[0] if a else "help"; rest = " ".join(a[1:]).strip()
    if c == "start" and rest: p = start(d, rest); return f"Work in this folder:\n{p}" + ("\nNote: the main copy has uncommitted changes; they are not in the task." if dirty(main_copy(d)) else "")
    if c == "list":
        m = main_copy(d); t = tasks(m); k = git(m, "for-each-ref", "--format=%(refname) %(committerdate:relative)", "refs/gitwork").splitlines()
        return "\n".join([f"{n}: {x} save points{', unsaved work' if u else ''}  {p}" for n, p, x, u in t] or ["No open tasks"]) + ("\nBackups:\n" + "\n".join(k[-10:]) if k else "")
    if c == "save" and rest: h = save(d, rest); return f"Saved as {h}" if h else "Nothing changed since the last save point"
    if c == "test":
        if rest: cfg(main_copy(d), "gitwork.test", rest)
        t = test_command(d)
        if not t: raise Stop('No tests found. Name the command once: gitwork test "COMMAND"')
        ok, out = run_tests(git(d, "rev-parse", "--show-toplevel"), t); print(out); 
        if not ok: raise Stop(f"Tests FAILED: {t}")
        return f"Tests passed: {t}"
    if c == "diff": m, top, b, base, s = task(d); git(top, "add", "-AN"); return git(top, "diff", "--stat", s) + "\n\n" + git(top, "diff", s)
    if c == "update":
        m, top, b, base, s = task(d)
        if dirty(top): raise Stop('There is unsaved work. Run: gitwork save "MESSAGE"')
        merge(top, base, f"Bring in {base}"); return f"Brought in the newest {base}. Run the tests again"
    if c == "undo": return undo(d)
    if c == "finish": return finish(d, rest or None)
    if c == "undo-finish": return undo_finish(d)
    if c == "drop" and rest:
        m, p, b = find(d, rest)
        if dirty(p): git(p, "add", "-A"); git(p, *who(p), "commit", "-q", "--no-verify", "-m", "Unsaved work when dropped")
        close(m, p, b, True); return f"Closed {rest}. Its work is kept under refs/gitwork"
    return __doc__
if __name__ == "__main__":
    try: print(main(sys.argv[1:]))
    except Stop as e: print(f"STOPPED: {e}"); sys.exit(1)
