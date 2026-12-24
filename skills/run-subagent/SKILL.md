---
name: run-subagent
description: "Launches an external subagent (Claude, Codex or Agy, from any other CLI) headless with every permission already granted, then reviews its result. Use when the user asks for a worker or subagent from another CLI, or when a plan or instructions delegate work to an external subagent."
license: MIT
compatibility: "Works in Claude Code, Codex, Antigravity. Systems: macOS, Linux. Needs: python3. Optional: claude, codex, agy. Uses the network."
---

# run-subagent

The **worker** is a headless process of another CLI: it starts, works without
asking anyone for confirmation, returns its final message and exits. You are the
**orchestrator**: you prepare the assignment, launch, review. Talk to the user in
their language.

**The worker implements, the orchestrator reviews.** You do the review, in this
session, even when a plan or a skill (e.g. `superpowers:requesting-code-review`,
`subagent-driven-development`) calls for a delegated reviewer: no external worker
and no reviewer subagent, unless the user explicitly asks.

<!-- doctor:start -->
## Before you start

Read `requirements.json` in this skill's folder and check it at every start, or when the user asks for a check.

1. If your environment or operating system is not listed, say the skill can't run here and where it can, link https://github.com/spideydev-web/skills#requirements, and stop.
2. Run each `check` command and see that each key's variable is set. Use no network and never test or print a key. If nothing is missing, go on without mentioning the check.
3. Otherwise show a "You need" list with ✓ and ✗, in the user's language and in plain words. Offer to install each missing item from its `guide`, and install it only after a yes; if you can't, give the steps one at a time. A missing required item stops the skill until it is installed: show the list and don't replace the item with a workaround of your own. A missing `optional` item doesn't stop the skill: say what won't work and go on.
4. Keys are never pasted in chat: say which file they go in.
<!-- doctor:end -->

## Configuration

Right after the check above, read it:

```bash
bash <skill>/scripts/run-subagent show
```

`<skill>` is the folder holding this `SKILL.md`.

- Exit 0: it is valid, go on.
- Exit 2, there is none yet: ask one question, "Use each CLI's own default model
  (recommended), or choose models on a local page?" → the same command with
  `init` or `config` in place of `show`.
- Exit 1: show the message and use each CLI's default model.

Model and effort come from `-m`/`-e`, otherwise from
`~/.config/run-subagent/config.json`, otherwise the CLI's own default. Use the
file's values without passing `-m`/`-e`, unless the user explicitly asks.

```json
{"version": 1, "profiles": {"codex": {"model": "…", "effort": "…"}}, "env": {"NAME": "value"}}
```

`env` is added to every worker's environment. It is for settings, not for keys:
`show` prints it.

`config` starts a local page (run it in the background; it prints its address)
where the user picks model and effort per CLI. Codex and Agy lists are read live
from the CLIs; for Claude it offers the aliases `opus`, `sonnet`, `haiku` and
`fable`, which always point to the latest model. A precise model goes in the file
or in `-m`.

## Launcher

**Before the first launch, tell the user plainly: the worker has full access to
disk and network, and asks for no confirmation.**

```bash
bash <skill>/scripts/run-subagent <claude|codex|agy> [-m MODEL] [-e EFFORT] [-C DIR] <prompt | @file>
```

| CLI | Flag that removes every permission |
| --- | --- |
| `claude` | `--dangerously-skip-permissions` |
| `codex` | `--dangerously-bypass-approvals-and-sandbox` |
| `agy` | `--dangerously-skip-permissions` (the effort is part of the model name) |

The script already carries what a headless worker needs to run smoothly: stdin
closed, the prompt attached to `-p=` for agy, `CLAUDECODE` removed for a nested
Claude. Stdout gets only the final message; stderr gets the path of the full log.
A worker cannot launch other workers. There is no timeout: the worker runs as long
as it works. The exception is a tool command that runs on a terminal and uses no
CPU for 3 minutes: it is usually waiting for input that will never come, like a
`$(cat)` on agy's pty. The script terminates it, the command fails and the worker
goes on; stderr shows `stalled worker command`. `RUN_SUBAGENT_IDLE` changes the
threshold, in seconds. As soon as the CLI emits its end event, the script returns
the message and closes the worker with its MCP servers, even if they don't exit on
their own.

## Sessions

Every launch is a new session. Follow the plan's execution line if it has one.
Otherwise: one worker for a small job with one final review; one worker per task,
each reviewed before the next, when tasks build on each other. Say which you
chose.

## 1. Assignment

The worker starts cold: it does not see this conversation. Write the assignment in
a file in a temporary directory and pass it as `@file`. It must be
self-contained: goal, assigned files, constraints, acceptance criteria, checks to
run with their expected outcome. The assignment is implementation only: the worker
runs the checks and stops, the review stays with you (write that in it). Ask for a
final message that lists the files touched and the outcome of the checks.

The bypass gives the worker full access to disk and network: set `-C` to the
project directory and name in the assignment the only files it may write to. Also
state that the worker never sends notifications and, facing a manual action only
the user can do, stops at once and closes with `BLOCKED:` followed by the numbered
actions.

**Done when:** another agent, reading only the file, would know what to do and how
to show it did it.

## 2. Launch

Run the script in the host's background (Claude: `run_in_background`; Codex and
Agy: their equivalent, or a long timeout): a worker can take many minutes.
Parallel workers only on disjoint files.

Exit code other than 0 → read the log lines the script prints on stderr, fix the
cause and launch again. Exit 127 means the chosen CLI is not installed: tell the
user.

**Done when:** the worker exited with 0 and you have its final message.

## 3. Review

The final message is a claim, not a proof. Check yourself: `git diff` or the
assigned files, every acceptance criterion, the checks run again by you. Look for
changes outside the assigned files too. Open the full log only if diff, message and
checks are not enough to explain a result.

If the final message starts with `BLOCKED:`, don't launch again: handle the block
at once. Ask the user with the host's question tool, with the options **"Done,
resume"** and **"I can't right now"** ("Done, resume" → verify the outcome and
resume; "I can't right now" → stop and wait for the user).

Findings to fix → a new assignment to the same worker, with the same profile,
quoting the findings; then repeat the review.

**Done when:** you have verified every criterion yourself, or you report to the
user what is still open and why.
