"""How much of a local model works on the graphics chip (GPU) and how much on the processor (CPU).
Models made of many small "experts" can keep the experts of some layers on the CPU: `n-cpu-moe` in the models file, the only place it is stored.
Memory used by the GPU is locked; the CPU's part is read from the model file, so macOS can take it back for other apps."""
import struct
from core import *

from config import INI
MODES = {k: max(0, min(100, int((config.C["local"]["modes"] or {}).get(k, p)))) for k, p in config.DEFAULT["local"]["modes"].items()}   # percent of the layers with their experts on the CPU
LINE = re.compile(r"^[ \t]*n-cpu-moe[ \t]*=.*$", re.M)
seen, lock = {}, threading.Lock()

def header(path):
    """(layers, experts per layer) from the start of a GGUF file. Extra layers that only guess ahead are not counted."""
    size = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}; code = {4: "<I", 5: "<i", 10: "<Q", 11: "<q"}; got = {}
    with open(path, "rb") as f:
        n = lambda c: struct.unpack(c, f.read(struct.calcsize(c)))[0]; word = lambda: f.read(n("<Q"))
        if f.read(4) != b"GGUF": return 0, 0
        n("<I"); n("<Q")
        def skip(t):
            if t == 8: f.seek(n("<Q"), 1)
            elif t == 9:
                k, c = n("<I"), n("<Q")
                if k in size: f.seek(size[k] * c, 1)
                else:
                    for _ in range(c): skip(k)
            else: f.seek(size[t], 1)
        for _ in range(n("<Q")):
            k, t = word().decode("utf-8", "replace"), n("<I")
            if k.startswith("tokenizer.") and "block_count" in got: break   # the long lists come last
            if t in code and k.rsplit(".", 1)[-1] in ("block_count", "expert_count", "nextn_predict_layers"): got[k.rsplit(".", 1)[-1]] = n(code[t])
            else: skip(t)
    return max(0, got.get("block_count", 0) - got.get("nextn_predict_layers", 0)), got.get("expert_count", 0)
def shape(path):
    try:
        k = path, os.path.getmtime(path)
        if k not in seen: seen[k] = header(path)
        return seen[k]
    except (OSError, ValueError, KeyError, struct.error, RecursionError): return 0, 0

def part(text, model):
    """Where the lines of [model] start and end."""
    m = re.search(r"^\[" + re.escape(model) + r"\][^\n]*\n?", text, re.M)
    if not m: return None
    e = re.search(r"^\[", text[m.end():], re.M); return m.end(), m.end() + e.start() if e else len(text)
def section(model):
    try: t = open(INI).read()
    except OSError: return ""
    p = part(t, model); return t[p[0]:p[1]] if p else ""
def on_cpu(model):
    m = re.search(r"^[ \t]*n-cpu-moe[ \t]*=[ \t]*(\d+)", section(model), re.M); return int(m.group(1)) if m else 0
def info(model):
    """For the menu: the layers, how many keep their experts on the CPU, and the mode that matches (empty: set by hand)."""
    m = re.search(r"^[ \t]*model[ \t]*=[ \t]*(\S.*?)[ \t]*$", section(model), re.M); layers, experts = shape(os.path.expanduser(m.group(1))) if m else (0, 0)
    if not experts: return {"layers": layers, "cpu": 0, "can_split": False, "split": ""}
    n = min(on_cpu(model), layers); return {"layers": layers, "cpu": n, "can_split": True, "split": next((k for k, p in MODES.items() if count(layers, p) == n), "")}
def count(layers, percent): return int(layers * percent / 100 + .5)
def put(path, model, n):
    t = open(path).read(); p = part(t, model)
    if not p: return
    s = t[p[0]:p[1]]; line = f"n-cpu-moe = {n}"
    s = LINE.sub(line, s, count=1) if LINE.search(s) else line + "\n" + s
    with open(path + ".new", "w") as f: f.write(t[:p[0]] + s + t[p[1]:])
    os.chmod(path + ".new", os.stat(path).st_mode & 0o777); os.replace(path + ".new", path)
def change(model, mode):
    """Writes the mode to the models file. The model takes it the next time it is loaded."""
    i = info(model)
    if mode not in MODES: raise ValueError("unknown mode")
    if not i["can_split"]: raise ValueError(f"{model} cannot be divided between GPU and CPU")
    with lock:
        put(INI, model, count(i["layers"], MODES[mode]))
