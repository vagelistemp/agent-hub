"""Usage counts, and a mistake in the settings file."""
from harness import *
import sqlite3
def hermes_db():
    os.makedirs(H + "/.hermes"); c = sqlite3.connect(H + "/.hermes/state.db"); c.execute("create table sessions(id text, started_at real, model text, cwd text, input_tokens int, cache_read_tokens int, output_tokens int, billing_provider text)")
    for i, (m, p) in enumerate((("tiny", "custom"), ("team", "custom"), ("gpt-9", None), ("grok-4", "custom"), ("some/cloud-model", "openrouter"))): c.execute("insert into sessions values(?,?,?,?,?,?,?,?)", (str(i), time.time(), m, P, 100, 0, 10, p))
    c.commit(); c.close()
def local(): return subprocess.run(["/usr/bin/python3", "-I", "-Bc", f"import sys; sys.path.insert(0, {SERVICE!r}); import usage, json; print(json.dumps(usage.summary(7)['model']))"], stdout=-1, text=True).stdout
hermes_db(); check("without a local model nothing counts as local", json.loads(local()) == [], local())
local_model(); m = json.loads(local()); check("with one, only its own chats do", [(x["name"], x["input"], x["output"]) for x in m] == [("tiny", 100, 10)], m)
open(T + "/config.json", "w").write('{"port": 80'); r = subprocess.run(["/usr/bin/python3", "-I", "-B", SERVICE + "/hub.py"], stdout=-1, stderr=-2, text=True, timeout=20)
check("a typing mistake in the settings is named in one line", r.returncode == 1 and "mistake in" in r.stdout and "Traceback" not in r.stdout and r.stdout.count("\n") == 1, r.stdout)
done()
