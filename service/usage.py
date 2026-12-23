"""Token counts from the logs Claude Code, Codex and Hermes keep on this Mac. Only numbers, model names and folders are read."""
import glob
from core import *
_cache, _lock = {}, threading.Lock()

def claude_rows(f):
    rows = []; cwd = ""
    for l in open(f, errors="replace"):
        if '"usage"' not in l: continue
        try: d = json.loads(l)
        except ValueError: continue
        m = d.get("message") if isinstance(d.get("message"), dict) else {}; u = m.get("usage")
        if d.get("type") != "assistant" or not u or m.get("model") == "<synthetic>": continue
        cwd = d.get("cwd") or cwd
        rows.append((m.get("id"), stamp(d.get("timestamp")), m.get("model"), cwd, (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0), u.get("cache_read_input_tokens") or 0, u.get("output_tokens") or 0))
    return rows
def codex_rows(f):
    rows, cwd, model, last = [], "", "codex", None
    for n, l in enumerate(open(f, errors="replace")):
        if '"token_count"' not in l and '"turn_context"' not in l and '"session_meta"' not in l: continue
        try: d = json.loads(l)
        except ValueError: continue
        p = d.get("payload") or {}
        if d.get("type") in ("turn_context", "session_meta"): cwd, model = p.get("cwd") or cwd, p.get("model") or model
        elif p.get("type") == "token_count" and p.get("info"):
            t = p["info"].get("total_token_usage") or {}; u = p["info"].get("last_token_usage") or {}
            if t.get("total_tokens") == last: continue  # the same count repeated
            last = t.get("total_tokens"); c = u.get("cached_input_tokens") or 0
            rows.append((f"{f}:{n}", stamp(d.get("timestamp")), model, cwd, (u.get("input_tokens") or 0) - c, c, u.get("output_tokens") or 0))
    return rows
def stamp(t):
    from datetime import datetime
    try: return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError: return 0
def hermes_rows():
    """Only what the local models of this hub did. Chats with the providers are counted from their own logs; what Hermes uses elsewhere is not ours to count."""
    import models
    mine = models.everything()
    if not mine: return []
    try:
        c = sqlite3.connect(f"file:{os.environ.get('HERMES_HOME') or HOME + '/.hermes'}/state.db?mode=ro", uri=True, timeout=2)
        try: return [("h" + r[0], r[1], r[2], r[3] or "", r[4] or 0, r[5] or 0, r[6] or 0) for r in c.execute(f"select id,started_at,model,cwd,input_tokens,cache_read_tokens,output_tokens from sessions where model in ({','.join('?' * len(mine))})", mine)]
        finally: c.close()
    except sqlite3.Error as e: log("usage", repr(e)); return []
def nice(cwd):
    cwd = cwd or "?"; m = re.match(re.escape(config.COPIES) + r"/([^/]+)-[0-9a-f]{6}(/|$)", cwd) or re.match(re.escape(os.path.realpath(config.COPIES)) + r"/([^/]+)-[0-9a-f]{6}(/|$)", cwd)
    return m.group(1) if m else "temporary folder" if cwd.startswith(("/private/tmp", "/tmp", "/private/var")) else "home" if cwd == HOME else os.path.basename(cwd.rstrip("/")) or cwd
def rows():
    with _lock:
        for src, pat, f in (("claude", HOME + "/.claude/projects/**/*.jsonl", claude_rows), ("codex", HOME + "/.codex/sessions/**/*.jsonl", codex_rows)):
            for p in glob.glob(pat, recursive=True):
                try: st = os.stat(p); k = (st.st_size, st.st_mtime)
                except OSError: continue
                if (_cache.get(p) or [None])[0] != k:
                    try: _cache[p] = (k, src, f(p))
                    except OSError: pass
        seen = set()
        for k, src, rs in list(_cache.values()):
            for r in rs:
                if r[0] in seen: continue
                seen.add(r[0]); yield (src,) + r[1:]
        for r in hermes_rows(): yield ("local",) + r[1:]
        for r in db.run("select agent,started,cwd,tokens_in,tokens_cached,tokens_out from jobs where agent in ('grok','gemini') and tokens_out>0"): yield (r['agent'], r['started'], NAMES[r['agent']], r['cwd'] or '', r['tokens_in'], r['tokens_cached'], r['tokens_out'])   # only what ran through the hub
def summary(days):
    start = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) - (days - 1) * 86400; by = {"day": {}, "model": {}, "project": {}}
    for src, t, model, cwd, i, c, o in rows():
        if t < start or not (i or c or o): continue
        for k, g in (("day", time.strftime("%Y-%m-%d", time.localtime(t))), ("model", model or "?"), ("project", nice(cwd))):
            a = by[k].setdefault((g, src), [0, 0, 0]); a[0] += i; a[1] += c; a[2] += o
    out = lambda d: [{"name": k[0], "source": k[1], "input": v[0], "cached": v[1], "output": v[2]} for k, v in d.items()]
    return {"days": days, "day": sorted(out(by["day"]), key=lambda r: r["name"]), "model": sorted(out(by["model"]), key=lambda r: -(r["input"] + r["output"])), "project": sorted(out(by["project"]), key=lambda r: -(r["input"] + r["output"]))[:40]}
