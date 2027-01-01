# How it works

```
Hermes ──────────┐                       ┌─ claude   (stream-json)
menu bar app ────┤  Agent Hub service    ├─ codex    (app-server)
ask-... commands ┘  127.0.0.1:8010       ├─ grok     (ACP)
                                         └─ agy      (ACP)
```

To Hermes the hub looks like ordinary model servers, one per provider. Behind each chat it keeps the provider's own program running in the project folder, passes messages on, and turns the program's permission requests into questions for you.

| File | What it does |
|---|---|
| `service/config.py` | where everything is |
| `service/hub.py` | the local web address, keys, who may ask what |
| `service/core.py` | settings, history, approvals, which commands are always asked |
| `service/agents.py` | speaks to the four programs |
| `service/catalog.py` | their models and effort levels, quick setups |
| `service/sessions.py`, `talk.py` | Hermes chats, approvals inside a chat |
| `service/team.py`, `compare.py` | teamwork and Compare |
| `service/gitwork.py` | working copies, save points, merge and undo; also a command |
| `service/journal.py` | chats in Claude Code, Codex and Hermes as notes |
| `service/tools.py`, `hub_tools.py` | notes, pictures and advisor, offered to the agents |
| `service/models.py` | optional local model and your own picture program |
| `service/media.py` | pictures through the Gemini and Codex programs |
| `service/warm.py` | keeps Hermes' instructions, already read by the local model, so new chats start fast |
| `service/split.py` | how a local model is divided between GPU and CPU |
| `service/splash.py` | optional: Splash, a faster engine for local models |
| `service/speed.py` | the speed test of a local model |
| `service/apple.py` | optional: Apple's small model on the NPU |
| `app/` | the menu bar app |
| `manage.py` | install, refresh, uninstall |

There are two keys in `~/.agent-hub/state`. The *client* key lets Hermes chat and hand over jobs. The *control* key answers approvals and changes settings; only the menu bar app and `agent-hub` use it, and commands that touch it are always asked.

## Test a change

```bash
tests/run.py
```

Seventeen suites run at the same time, in under a minute, each with its own hub, home folder and stand-in programs. They use no subscription and do not touch an installed hub. `tests/run.py codex team` runs only those and shows everything.

```bash
tests/install_check.py
```

Installs into a throwaway home, chats through your real Hermes with a stand-in provider, and removes everything again. It takes about a minute and registers a background service meanwhile. `tests/real/claude.py` uses your own signed-in Claude Code for a few short messages.

Work from this folder, then run `./install.sh` again to put your version in place.

## Make a version

1. Change the number in `VERSION`: the last part for corrections, the middle for something new, the first when people must change their settings.
2. Describe it at the top of `CHANGELOG.md`, in words a user understands.
3. Run both tests above, commit, then `git tag -a v1.2.3 -m "Agent Hub 1.2.3"` and push the tag.

The app, `agent-hub status` and the service all read `VERSION`.

## Windows and Linux

Not supported yet. The service is mostly portable Python; tied to macOS are the background service (`launchctl`), the menu bar app, idle time (`ioreg`), memory (`memory_pressure`, `sysctl`), process groups, and some fixed paths such as `/usr/bin/git`.
