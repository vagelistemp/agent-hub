"""A local model reads Hermes' instructions once; later chats only read what is new."""
from harness import *
import harness
D = T + "/prompts"; use(); local_model(); c = json.load(open(T + "/config.json"))
with socket.socket() as x: x.bind(("127.0.0.1", 0)); c["local"].update(command=S + "/fakellama", port=x.getsockname()[1])
json.dump(c, open(T + "/config.json", "w")); INI = "[*]\nslot-save-path = %s\n\n[tiny]\nmodel = /nowhere/tiny.gguf\n"; open(T + "/models.ini", "w").write(INI % D)
atexit.register(lambda: subprocess.run([S + "/fakellama", "stop"], stdout=-3)); start()
RULES = " ".join(f"rule{i}" for i in range(3000)); TOOLS = [{"name": "t"}]
def ask(hist, where="/a", tools=TOOLS, day="Thursday"):
    s_, r = req("POST", "/v1/chat/completions", {"model": "tiny", "messages": [{"role": "system", "content": f"{RULES} folder {where} " + "end " * 400 + f"\nConversation started: {day}\nModel: tiny"}] + hist if tools else hist, **({"tools": tools} if tools else {})})
    return int(r["choices"][0]["message"]["content"]) if s_ == 200 else (s_, r)
def model(name): req("POST", "/hub/model", {"name": name}, harness.ok); time.sleep(1.2)
files = lambda: sorted(f for f in os.listdir(D) if f.endswith(".bin"))
one = ask([U("first question")]); check("the first chat works and its instructions are kept", one < 15 and len(files()) == 1, (one, files()))
check("the folder is private", os.stat(D).st_mode & 0o77 == 0)
two = ask([U("another one")]); check("a new chat reads only what is new", two < 15, two)
long = [U("another one"), A("word " * 500), U("more")]; ask(long)
title = ask([U("Give this chat a title")], tools=None); back = ask(long + [A("yes"), U("and now")])
check("a chat goes on after its title was made", title < 20 and back < 15, (title, back)); check("the chat itself does not stay on disk", not os.path.exists(D + "/chat.bin"))
ask([U("x")], "/b"); check("another folder: the shared part and its own are kept", len(files()) == 3, files())
check("both folders are fast now", max(ask([U("y")], "/a"), ask([U("z")], "/b")) < 15)
model(None); check("fast after the model was unloaded", ask([U("w")], "/b") < 15)
k = files(); r = ask([U("next day")], day="Friday"); check("the next day is fast too", r < 15 and files() == k, r)
open(D + "/tiny-mine.bin", "w").write("x"); model(None); open(T + "/models.ini", "a").write("; changed\n"); old = files(); r = ask([U("v")])
check("new settings: old files go, other people's stay", r < 15 and len(files()) == 2 and "tiny-mine.bin" in files() and files() != old, (r, files()))
model(None); shutil.rmtree(D); check("works after the folder was deleted", ask([U("u")]) < 15 and len(files()) == 1)
open(T + "/broken", "w").close(); r = ask([U("t")], "/c"); check("if saving fails the answer still comes", isinstance(r, int), r); os.remove(T + "/broken")
model(None); open(T + "/models.ini", "w").write("[tiny]\nmodel = /nowhere/tiny.gguf\n"); shutil.rmtree(D); r = ask([U("s")]); check("without the setting nothing is kept", r > 3000 and not os.path.exists(D), r)
done()
