# Agent Hub

Use Claude Code, Codex, Grok and Gemini inside [Hermes Agent](https://hermes-agent.nousresearch.com/docs), on your own Mac, with the subscriptions you already have. One place to chat, one menu bar app that asks before anything risky happens, and a team mode in which they plan, build and review together.

- **Every provider in Hermes' model picker.** Each chat gets its own real Claude Code, Codex, Grok or Antigravity session in your project folder, and keeps it between messages.
- **Approvals in the menu bar**, or in the chat when you are away from the Mac.
- **Team.** Talk an idea through, say *go*, and several models do parts of the work in separate copies of your project. Another one reviews. Your files change only when you say *merge*.
- **Compare.** One question, everybody answers side by side; one of them can judge without knowing who wrote what.
- **Advisor.** The model doing the work can ask another one for a second opinion.
- **Usage and limits** of all of them in one view, with a cutoff so automatic work stops before a limit is used up.

It runs only on your Mac. There is no account, no telemetry and no server of ours. The service is plain Python without any packages, the app is a small SwiftUI program built on your machine.

> **macOS only for now.** Built for macOS 14 or newer; tested so far on macOS 27 with an Apple silicon Mac only.
> This is an independent project. It is not made or endorsed by Nous Research, Anthropic, OpenAI, xAI or Google.

## Install

**1. The programs you want to use.** You need Hermes Agent and at least one of the others. Install them from their makers and sign in to each one yourself:

| Program | Where | Sign in once with |
|---|---|---|
| Hermes Agent | [documentation](https://hermes-agent.nousresearch.com/docs) | |
| Claude Code | [setup](https://code.claude.com/docs/en/setup) | `claude auth login` |
| Codex | [Codex CLI](https://developers.openai.com/codex/cli) | `codex login` |
| Grok | [Grok Build](https://docs.x.ai/build/overview), or `brew install --cask grok-build` | `grok login` |
| Gemini | [Antigravity](https://antigravity.google), or `brew install --cask antigravity-cli` | `agy acp --login` |

You also need Apple's Command Line Tools: `xcode-select --install`

**2. Agent Hub.** In the Terminal:

```bash
git clone https://github.com/vagelistemp/agent-hub.git
cd agent-hub
./install.sh
```

(macOS may block the script if you download the ZIP in a browser instead.)

It shows what it will add and asks before it starts. If you want the agents to be able to use your notes, add the folder: `./install.sh --vault ~/Documents/MyVault`

**3. Restart Hermes**, open the model picker, and choose a model under Claude, Codex, Grok, Gemini or Together. A brain icon in the menu bar shows that the hub is running.

What it adds: a background service (starts at login), the app in `~/Applications` (it also opens at login; Settings turns that off), a few commands in `~/.local/bin`, one skill and new entries in Hermes' settings. A copy of those settings is kept first, and your own entries, comments and default model stay as they are.

## Use

**Chat.** Pick a model, open a project in Hermes and write. Without a project, start the message with its folder: `~/Projects/site` *fix the login page*. The effort you choose in Hermes is what runs.

**Team** (under Together). Just start talking, with or without a project.

1. It discusses first. Ask "what do the others think?" to hear the other models.
2. When you want something made (code, but also a text or a study), it shows a plan with who does what.
3. Reply **go**. Each task runs in its own copy of the project; tests run if there are any; another model reviews.
4. For a new idea, a project folder is made in `~/Projects` and the result is simply there. For an existing project, look at the result and reply **merge**, or say what to change.

Who takes part is up to you: menu bar app, Agents, then a provider, then Team. Claude and Codex are on at first, Grok and Gemini are off. One provider alone works too; then it also reviews its own work.

A folder that is not a git project yet becomes one when you say go. Passwords, keys and build folders are left out of it.

**Compare** (under Together). Ask one question. Reply **judge** to have the answers weighed without names. Everybody only reads.

**Menu bar app**

| Page | What it is for |
|---|---|
| Home | questions waiting for you, running work, who is on, limits, bypass permissions |
| Models | only with a [local model](docs/SETTINGS.md#a-local-model-advanced): its engine, GPU and CPU, a speed test, its chat page |
| Agents | one card per provider: model, effort, advice and what it may do, for single jobs, Team and Compare. Also quick setups, and who leads and reviews a team |
| Media | make or change a picture with [Nano Banana, ChatGPT or your own program](docs/SETTINGS.md#pictures) |
| Activity | tokens per day, model and project; finished work and what it changed |
| Settings (the gear) | permissions, limits, notes, start at login |

**Commands**

| Command | |
|---|---|
| `agent-hub status` | is it running, who is signed in |
| `agent-hub refresh` | update the model lists in Hermes, or add a provider you signed in to later |
| `agent-hub restart` | restart the service |
| `gitwork help` | separate working copies, save points, tests and undo for any git project |
| `ask-claude FOLDER "JOB"` | hand over a single job (also `ask-codex`, `ask-grok`, `ask-gemini`) |

## What it may do, and what it asks

By default reading files in the project is silent; changes and commands are asked. You can set each provider to *Plan only*, *Ask me* or *Edit freely, ask for commands*.

**Bypass permissions** (off until you switch it on, page Home) lets ordinary commands, edits inside the project and web reading run without asking. These are asked even then:

- deleting, changing file permissions, and stopping programs
- pushing, publishing, and rewriting git history
- files outside the project, and the project's own git settings
- passwords and keys, Hermes' settings, and this hub's own keys, settings, program and `agent-hub` commands
- connected tools and apps, and starting a plan

> This is a filter, not a wall. The hub judges the command it is shown; a script can do more than its name says. Leave bypass off for projects you do not trust.

Limits are respected: at 80% of a provider's limit (you can change it) handoffs and teamwork stop. Chats you open yourself are never cut off. Team and Compare use tokens at every provider that takes part.

## Privacy and your accounts

- The hub starts the makers' own, unchanged programs, which use the login **you** gave them. It never reads, copies or sends those logins.
- What you write, and the files an agent reads, go to the provider you picked. In Team, Compare and Advisor that can be more than one.
- The service listens on `127.0.0.1` only, refuses requests from web pages, and needs a key that only your user account can read. Programs running under your account can read that key.
- The log holds times, names, errors and the beginning of commands that bypass let through. Your messages are not written to it.
- If you switch on "Write my chats into my notes", your questions and the answers are saved as plain files in your notes folder. It is off at first.
- Use one account per person, your own. Each provider has its own terms for using its program from another app, and they change; check them before you rely on this.

## Update

```bash
cd agent-hub && git pull && ./install.sh
```

Your settings, history and notes stay. [CHANGELOG.md](CHANGELOG.md) says what is new in each version; `agent-hub status` shows which one you have.

## Remove it

```bash
agent-hub uninstall
```

This removes the service, the app, the commands and exactly the entries it added to Hermes. Changes you made to Hermes' settings meanwhile are kept. Your hub settings, history and working copies stay in `~/.agent-hub`; `agent-hub uninstall --all` removes the settings and history too. Unfinished working copies are never deleted.

## If something does not work

| What you see | What to do |
|---|---|
| "not signed in" | run the sign-in command from the table above once, then `agent-hub refresh` |
| A provider is missing in Hermes | `agent-hub refresh`, then restart Hermes |
| "The hub is not running" | `agent-hub restart`; the reason is at the end of `~/.agent-hub/logs/hub.log` |
| Port already in use | `./install.sh --port 8020` |
| A program is installed but not found | give its path in the settings file, see [docs/SETTINGS.md](docs/SETTINGS.md) |
| No question appears | the menu bar app must be running; open *Agent Hub* from `~/Applications` |
| Grok or Gemini says nothing for a while | usually their servers are full; the chat tells you and it keeps trying |

## More

- [Settings, notes, local models and pictures](docs/SETTINGS.md)
- [What changed in each version](CHANGELOG.md)
- [How it works, and how to test a change](docs/DEVELOPING.md)

## Licence

[MIT](LICENSE). It covers Agent Hub itself; Hermes and the providers' programs have their own licences and terms.
