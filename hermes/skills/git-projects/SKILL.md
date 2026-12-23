---
name: git-projects
description: "Safe git for coding projects with the `gitwork` command: a separate working copy per task, save points, tests before merging, undo. Use when starting, saving, testing, finishing or undoing work in a git project."
version: 1.0.0
---

# Git projects

`gitwork` keeps the user's own files untouched until a task is finished. Run it with the terminal inside the project.

| Step | Command |
|---|---|
| Start a task | `gitwork start short-name`, then work only in the folder it prints |
| Save point after each working step | `gitwork save "Add login form"` |
| Run the tests | `gitwork test` (first time, if none are found: `gitwork test "npm test"`) |
| See everything changed | `gitwork diff` |
| Bring in newer work from the main copy | `gitwork update`, then test again |
| Go back one save point | `gitwork undo` |
| Finish: test, merge, tidy up | `gitwork finish` |
| Take the last finish back | `gitwork undo-finish` |
| Open tasks and backups | `gitwork list` |
| Give up a task (a backup is kept) | `gitwork drop short-name` |

Rules
- One task per change the user would describe in one sentence. Several tasks can be open at once.
- Finish only when the user agrees. If a command prints `STOPPED`, tell the user what it says; do not work around it.
- Never push, force, rewrite history or delete branches unless the user asks for exactly that.
- Not a git project yet? Ask first, then: `git init && git add -A && git commit -m "First version"`. Check that a `.gitignore` covers secrets and build folders before that.
- Pull requests and issues on GitHub: in Hermes use the `github` skill; elsewhere use `gh`. Finish the task's tests first.
