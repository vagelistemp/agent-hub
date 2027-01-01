# Settings

Everyday settings are in the menu bar app. The file `~/.config/agent-hub/config.json` holds the rest: where things are. Only write the entries you want to change, then run `agent-hub restart`.

```json
{
  "port": 8010,
  "root": "~/.agent-hub",
  "projects": "~/Projects",
  "programs": {"codex": "/some/where/codex"},
  "extra_path": ["~/tools/bin"],
  "notes": {"vault": "~/Documents/MyVault", "folder": "Agent-Hub", "also_read": ["Projects"]}
}
```

| Entry | Meaning |
|---|---|
| `port` | the local port. Run `./install.sh` again after changing it, so Hermes gets it too |
| `label` | the name of the background service. Change it only before installing |
| `root` | settings, history, logs and working copies. Change it only before installing |
| `projects` | where Team makes new projects |
| `programs` | full paths, if a program is not found by itself. Names: `claude`, `codex`, `grok`, `gemini`, `hermes` |
| `extra_path` | more folders to look in. The installer adds what your Terminal finds |

## Notes

With `notes.vault` set to an Obsidian vault, or any folder with `.md` files, the agents can search and read notes, and keep a log per project.

- They write only in `<folder>/Projects/` inside it (`folder` is `Agent-Hub` unless you change it). A note you have edited is added to, never replaced.
- In the app (Settings) you choose what they may read: nothing, the project notes (`folder` and everything in `also_read`), or all notes, and which providers may do so. What they read goes to that provider.

### Your chats as notes

Off until you switch it on (Settings, "Write my Claude Code, Codex and Hermes chats into my notes"). The hub then writes every chat into your notes, also the ones you have directly in the Claude or Codex app or in the Terminal:

- `<folder>/logs/Chats/`: one note per chat and month, with your questions and the final answers, without the steps in between. `<folder>/logs/Days/`: what you did each day. `<folder>/logs/Projects/`: the same per project. Both link to the chats.
- It looks every two minutes at the logs these programs keep on your Mac. It uses no tokens and changes nothing in those programs. The first run goes back two weeks. For the whole history of one project, before you switch it on: `cd ~/.agent-hub/program/service && HUB_CONFIG=~/.config/agent-hub/config.json /usr/bin/python3 -c 'import journal; journal.catch_up("FOLDER NAME")'`.
- Jobs of the hub itself, scripts (`claude -p`, `codex exec`, `hermes -z`) and temporary folders are left out. To leave out Hermes chats with some models, put a part of their names in the settings file: `"notes": {"vault": "...", "leave_out": ["private"]}`.
- Notes are only added to. If you move or delete one, a new note starts with the next message.
- Common kinds of keys and passwords are removed, but no filter finds everything. Your chats become plain files in your notes; if the notes are synced or shared, so are they. The hub's note tools do not show `logs` to the agents, but an agent that may read the folder itself can open it.

## A local model (advanced)

The hub can load a local model for Hermes, keep only one in memory, unload it when idle, and give it small jobs in a team. It does not come with a model or a server. You give it a command of your own:

```json
"local": {"name": "My model", "command": "~/bin/ai", "models_file": "~/models.ini", "port": 8001}
```

| It runs | Your command must |
|---|---|
| `ai status` | print exactly `no model running` when nothing is loaded |
| `ai start NAME` | start a server on `port` with that model and return when it is ready (exit code 0). `AI_CHAT_INI` holds the path of `models_file` |
| `ai stop` | stop it |

`models_file` is the settings file of llama.cpp's server in router mode: one `[name]` section per model with a `model = /path/file.gguf` line. The server must answer `/models` and `/v1/chat/completions` the way llama.cpp does. MLX models are possible with `mlx_folder` and `mlx_port`; they are started with `ai start main`.

Then add the hub as a provider in Hermes, with the name `this-mac`, which Team uses:

```bash
hermes config set providers.this-mac '{"name": "This Mac", "base_url": "http://127.0.0.1:8010/v1", "model": "NAME", "models": {"NAME": {"context_length": 65536}}}'
```

### In the app

Each local model has a row on the page Models. Click it to choose its engine, divide it between GPU and CPU, wake it, or open the chat page of its server in your browser. An answer being written there is not cut off, and the model stays awake while you use the page.

- **Engine.** A model that both Splash and your own server can run has three choices. *Automatic* uses Splash, with the other as backup. *Splash* never uses the backup and shows a message instead. *llama.cpp* is your own server.
- **Test speed** measures how fast the model reads and writes, on every engine it can use. It takes about a minute, needs the model for itself, and puts the earlier model back afterwards.
- **Names.** To show a friendlier name and a few words, add them inside `"local"`. Hermes keeps using the short name:

```json
"titles": {"qwen4": ["Qwen 4", "Everyday work, tools and code"]}
```

### Faster new chats

Hermes sends about 10,000 tokens of instructions with every new chat, and a local model on a small Mac can need a minute or two to read them. The hub can let the model read them once and keep the result on disk. Add one line to the `[*]` section of `models_file`, with a full path (`~` does not work there):

```ini
[*]
np = 1
slot-save-path = /Users/you/.agent-hub/state/prompts
```

- The first chat after a change (a new Hermes, llama.cpp or models file) is still slow. The next ones only read what is new.
- It needs llama.cpp's server with one conversation at a time (`np = 1`). If it does not work with your model, requests simply go through as before, and the hub's log says `no shortcut`.
- Each saved file can take a few hundred MB; at most five are kept per model. While Hermes names a chat, the open chat is also saved there for a moment. You can delete the folder at any time.
- If reading is slow in general, try a larger `ub` (for example 1024) and watch the free memory.
- If video stutters or windows flash while the model works, it is probably taking too much graphics memory. With a mixture-of-experts model, pick Balanced or CPU heavy (see below). On a 16 GB M5 with a 12 GB model, a 60 fps video fell to 2-20 frames a second with 8 of 40 layers on the CPU and stayed smooth with 16.

### GPU heavy, Balanced, CPU heavy

For mixture-of-experts models the app shows the layers of each model (Models, click one) and three modes. They set how many layers keep their experts, the heavy part, on the processor (CPU) instead of the graphics chip (GPU): 40%, 70% or 100%.

- What the GPU uses is locked in memory. The CPU's part is read from the model file, so macOS can take that memory back for other apps (with `load-mode = mmap`).
- One 16 GB M5 MacBook Air, a 12 GB model with 40 layers (yours will differ):

| Mode | Layers on the CPU | Locked memory, whole Mac | Writing | Reading 7,000 characters |
|---|---|---|---|---|
| GPU heavy | 16 | 10.3 GB | 17-21 tokens/s | 5 s |
| Balanced | 28 | 7.8 GB | 18 tokens/s | 7.5 s |
| CPU heavy | 40 | 5.0 GB | 14-15 tokens/s | 8-10 s |

- An idle model is loaded again at once. One that is writing finishes first and changes with the next message.
- The mode is written as `n-cpu-moe` in the model's own section of `models_file`. Nothing changes until you pick one. Other models only show their layers.
- Other percentages, for example for a Mac with more memory: `"modes": {"gpu": 0, "balanced": 50, "cpu": 100}` inside `"local"`.

### Splash, a faster engine

[Splash](https://github.com/incoai/splash) is a separate, free program (Apache 2.0) that runs some models much faster on Apple silicon. It needs an M3 or newer and macOS 26.4 or newer, and only knows certain model families, such as Qwen 4, Qwen 3.8, Muse Glimmer and Inkling 2; its own page has the list. The hub starts and stops it for you. No other local model is needed.

Why it is faster:
- **It guesses ahead.** A small helper model proposes the next few words and the big model checks them together. The helper changes the speed, not what the model is likely to say.
- **It keeps only the needed parts of a mixture-of-experts model in memory** and reads the others from the SSD when a word needs them.

On one 16 GB M5 MacBook Air, with the same 2-bit Qwen4-35B-A3B file (yours will differ):

| | llama.cpp | Splash |
|---|---|---|
| Writing code | 19 tokens/s | 98 tokens/s |
| Writing a story | 23 tokens/s | 55 tokens/s |
| First word after 7,000 tokens | 27 s | 5 s |

To set it up:

1. `brew install incoai/tap/splash`
2. Run the model once by hand, which also downloads it with its helper (many GB): `splash serve --model unsloth/Qwen4-35B-A3B-GGUF:UD-Q2_K_XL`. Try it, then stop it with Ctrl+C.
3. Add the model inside `"local"` in the settings file, under the name you want to see, and run `agent-hub restart`:

```json
"splash": {
  "qwen4": {"model": "unsloth/Qwen4-35B-A3B-GGUF:UD-Q2_K_XL"}
}
```

4. Add that name to the models of `this-mac` in Hermes, as above.

Each model can have more entries:

| Entry | Meaning |
|---|---|
| `model` | a name on Hugging Face, or the full path of a file you have (the first one, if it is split) |
| `draft` | the helper model. With a file of your own this is the folder of the helper, for example `incoai/Qwen4-35B-A3B-DFlash2` downloaded from Hugging Face |
| `context` | 65536 unless you change it, which is also the least Hermes accepts |
| `effort` | how long it thinks when Hermes does not say: `low`, `medium`, `high` |
| `sampling` | for example `{"temperature": 1.0, "top_k": 20}` |
| `more` | a list of other options for `splash serve` |

- **Backup:** if the same name is also in `models_file`, that model answers when Splash does not start or gives an error, for 30 minutes. Without one you get a message with the reason. In the app you can also choose one of the two yourself.
- The hub keeps one local model in memory at a time, so Splash never runs beside another one. GPU heavy, Balanced and CPU heavy do not apply to it.
- Splash keeps recent chats on disk so they open fast: encrypted, in `~/.agent-hub/splash-cache`, at most 6 GB. Another size: `"splash_cache": "2G"`, or `"0"` for none. You can delete the folder while no model is loaded.
- Pictures cannot be sent to the model through the hub's Splash.
- If port 8003 is taken, set `"splash_port"`. Messages from Splash are in `~/.agent-hub/logs/splash.log`.

### Apple's own model on the NPU

Recent versions of macOS come with a small model and the command `fm`. On an M5 it wrote about 60 tokens a second while the GPU stayed idle, so it suits quick questions and short texts while the Mac is busy with something else. It works without any other local model:

1. Switch on Apple Intelligence, then run `fm respond "Hello"` once in Terminal. If it asks you to accept Apple's terms, do that first.
2. Add `"apple": true` inside `"local"` in the settings file and run `agent-hub restart`.
3. Add `apple-npu` to the models of `this-mac` in Hermes, as above. Use 65536 as its context length: Hermes does not accept less, and the hub shortens the chat itself.

It gets only the conversation, about 3,500 words, and the oldest parts drop off. It has no tools and cannot open files, its safety filter sometimes refuses harmless questions, and it is weaker in smaller languages. The hub never runs it beside another local model: together both became slow and video froze. If port 8002 is taken, set `"apple_port"`.

## Pictures

The page Media makes a picture, or changes one you have. You choose who makes it:

| | Cost | Needs |
|---|---|---|
| Nano Banana | free with a Google sign-in, with a limit | Gemini (`agy`) signed in |
| ChatGPT | part of your plan; a picture uses about 3 to 5 times as much as a normal message | Codex signed in |
| This Mac | free, nothing leaves the Mac | your own picture program, see below |

With the first two, your words and the picture you want to change go to Google or OpenAI. The programs work read-only for this: they can make the picture and nothing else. Results are kept in `~/Pictures/Agent Hub`. Another folder: `"pictures": {"folder": "~/somewhere"}` in the settings file.

**In Hermes.** Choose who makes pictures there under Media, "In Hermes", and choose *Agent Hub pictures* once in `hermes tools`. Then ask: "make a picture of ...". The agents use the same one. Nobody is chosen at first. The on and off switches and the cutoff of your limits count here.

### Your own picture program (advanced)

```json
"pictures": {"name": "Pictures", "command": "~/bin/img"}
```

It is called as `img "description" --width 1024 --height 1024`, or `img "description" --image-paths photo.png` to change a picture, and must print a line `saved /full/path.png`. The variable `IMG_BITS` is `8` or `4`, depending on free memory. Run `agent-hub restart` afterwards.
