# Versions

The newest is on top. To update: `git pull`, then `./install.sh`. Your settings stay.

## 1.6.0 (1 January 2027)

**New**
- The page Media: make or change a picture with Nano Banana (free with a Google sign-in, with a limit) or ChatGPT (part of your plan). It uses the programs you are already signed in to, so there is no key and no extra bill. Hermes and the agents can use it too, once you choose who makes their pictures. [Details](docs/SETTINGS.md#pictures)

**Changed**
- The picture plugin for Hermes is now called *Agent Hub pictures* and is always installed. It does nothing until you choose it in `hermes tools`.

## 1.5.0 (1 January 2027)

**New**
- A clearer app. Four pages, Home, Models, Agents and Activity, with the settings behind the gear. Each provider and model is one row, and its details open with a click. Nothing was removed.
- Choose the engine of a local model: Automatic, Splash or llama.cpp, where it can run on both. [Details](docs/SETTINGS.md#in-the-app)
- Test speed: measures a local model on every engine it can use, on your own Mac.
- Open the chat page of a local model from the app. Another request no longer cuts off an answer being written in the chat page of Splash.
- Friendlier names for local models, with `titles`.

**Corrected**
- The size of local models in the models file was read as 0, so the app did not warn when memory was short. It now warns when little memory is free.

## 1.4.0 (1 January 2027)

**New**
- Splash, a faster engine for some local models on Apple silicon, as an option. On a 16 GB M5 MacBook Air it wrote 2 to 5 times as fast as llama.cpp with the same Qwen 4 file. The hub starts and stops it, and your usual local model can be its backup. Off until you add a model. [How it works](docs/SETTINGS.md#splash-a-faster-engine)

## 1.3.1 (25 December 2026)

**Safer**
- Chats as notes: more forms of passwords are recognised and removed, such as `Name@1234`, passwords in quotes, and "the password x7#...". If you used 1.3.0 with this switched on, look through the notes it already made; they are not changed.

**Better**
- A chat that goes on for months gets a new note every month, with a link to the one before.
- A page per project lists its chats by day, with what you asked. A folder inside a project counts as that project.
- The older chats of one project can be brought in. [How](docs/SETTINGS.md#your-chats-as-notes)

## 1.3.0 (25 December 2026)

**New**
- Your chats in Claude Code, Codex and Hermes can be written into your notes (Obsidian or any folder): one note per chat, one per day. No tokens, nothing to install in those programs. Off until you switch it on. [How it works](docs/SETTINGS.md#your-chats-as-notes)
- Versions: this list, and `agent-hub status` shows the version you have.

## 1.2.0 (25 December 2026)

**New**
- The app shows the layers of each local model. Mixture-of-experts models have three modes, GPU heavy, Balanced and CPU heavy, to leave more memory for other apps. [Details](docs/SETTINGS.md#gpu-heavy-balanced-cpu-heavy)
- Apple's own small model on the NPU as a local model for quick questions. Off by default. [Details](docs/SETTINGS.md#apples-own-model-on-the-npu)

**Better**
- Changing a note or the mode in the models file no longer makes the model read Hermes' instructions again.

## 1.1.0 (25 December 2026)

**New**
- Local models keep Hermes' instructions on disk, already read, so new chats start much faster. [Details](docs/SETTINGS.md#faster-new-chats)

**Corrected**
- A chat goes on where it was after Hermes made its title; before, the model had to read all of it again.
- The guide says what to do when video stutters while a local model works.

## 1.0.0 (23 December 2026)

The first public version, for macOS.

- Claude Code, Codex, Grok and Gemini inside Hermes Agent, with your own subscriptions
- Team: a plan first, separate copies for each worker, tests, reviews, and merging only when you say so
- Compare, advisor, one-click setups, and handing over single jobs
- A menu bar app for approvals, limits, usage and history
