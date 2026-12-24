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
- If video stutters or windows flash while the model works, it is probably taking too much graphics memory. With a mixture-of-experts model, raise `n-cpu-moe`: that many layers keep their experts on the processor (CPU) instead of the graphics chip (GPU). On a 16 GB M5 with a 12 GB model, a 60 fps video fell to 2-20 frames a second with 8 and stayed smooth with 16. Reading became about 20% slower, writing hardly changed.

## Pictures (advanced)

With a picture program set, Hermes and the agents can ask for pictures:

```json
"pictures": {"name": "Pictures", "command": "~/bin/img"}
```

It is called as `img "description" --width 1024 --height 1024`, or `img "description" --image-paths photo.png` to change a picture, and must print a line `saved /full/path.png`. The variable `IMG_BITS` is `8` or `4`, depending on free memory. Run `./install.sh` again, then choose *Pictures (this Mac)* for pictures in `hermes tools`.
