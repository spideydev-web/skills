---
name: project-compact
description: "Cleans up a project's files and cuts its documentation down to what is current and useful."
argument-hint: "[project or subfolder]"
disable-model-invocation: true
license: MIT
compatibility: "Works in Claude Code, Codex, Antigravity. Needs: git."
---

# Project compact

Invoking this skill explicitly authorizes the cleanup within the stated perimeter.
Apply justified and verifiable changes without a preview or intermediate
confirmations. Talk to the user in their language.

<!-- doctor:start -->
## Before you start

Read `requirements.json` in this skill's folder and check it at every start, or when the user asks for a check.

1. If your environment or operating system is not listed, say the skill can't run here and where it can, link https://github.com/spideydev-web/skills#requirements, and stop.
2. Run each `check` command and see that each key's variable is set. Use no network and never test or print a key. If nothing is missing, go on without mentioning the check.
3. Otherwise show a "You need" list with ✓ and ✗, in the user's language and in plain words. Offer to install each missing item from its `guide`, and install it only after a yes; if you can't, give the steps one at a time. A missing required item stops the skill until it is installed: show the list and don't replace the item with a workaround of your own. A missing `optional` item doesn't stop the skill: say what won't work and go on.
4. Keys are never pasted in chat: say which file they go in.
<!-- doctor:end -->

## 1. Set the perimeter

Use the path given, otherwise the current project. Identify the root and read the
local instructions, the git status and the diffs already there. With a subfolder
given, limit the changes to it and search for references across the whole project.
If there is no identifiable project, ask for the path. Respect the boundaries of
monorepos, worktrees and symlinks.

## 2. Check the candidate artifacts

Look for specs, plans, research, handoffs, logs, dumps and temporary experiments.
Check closure, use and references before changing any candidate. Use code,
configuration, tests, canonical documents and the state of the work as evidence.
Also search the indirect references from tooling, CI and runners. Age, name and
absence from the versioned files are, on their own, not enough.

- Keep open work, pre-existing changes, regression tests, fixtures, operational
  inputs and required registers. Also keep constraints, decisions and debts that
  still matter.
- For a closed Superpowers plan to consolidate, read
  [the closed-plan procedure](references/closed-plan.md). For other closed
  artifacts, first move the still useful content to the canonical place already in
  use, or check that it is covered there. Check that what remains serves whoever
  resumes the project.
- Delete leftovers that are demonstrably superfluous or replaced, including
  exploratory tests outside the suites and temporary debug output. Also assess the
  already archived sources of closed plans when the final document replaces them
  and the project does not require keeping them. Keep the doubtful candidates and
  go on with the others.

## 3. Compress the text

Write the confirmed behaviour or rule in the present tense, and keep the reason
when it guides the work. Remove from operational documents and comments the diary
of changes, discarded alternatives, superseded instructions and repetitions. Keep
dates that change an operational decision, such as a deadline, and intentional
historical records such as changelogs and ADRs. If a confirmed decision concerns
future work, keep its status explicit.

## 4. Apply and check

Update references before removing the files they point to. Remove by explicit
paths. Rely on the copy in git for files already committed with no local changes,
and use the trash for files with no recoverable copy. If recovery is uncertain,
keep the file. Avoid indiscriminate recursive cleanups and changes to the
project's behaviour.

Reread the diff, check the references to removed paths and run the relevant checks
for files that take part in builds or tests. Verify that pre-existing changes are
intact. In the recap say what you removed or condensed, where the merged
information now lives, the checks you ran and any doubtful cases. The recap is the
report of the cleanup.
