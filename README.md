# skills

Agent skills for Claude Code, Codex and Antigravity. A skill is a set of
instructions your agent loads when a task calls for it. Each one answers in the
language you write in.

## Skills

| Skill | What it does | Plugin |
|---|---|---|
| `briciola` | Explains a project in small steps, one idea per reply, and keeps a tracker so you can resume. | `step-by-step` |
| `scalino` | Guides you through something you do by hand, one action at a time, checking each result. | `step-by-step` |
| `pdf-to-md` | Turns a PDF into Markdown notes and keeps its figures. | `to-markdown` |
| `notion-to-md` | Saves a public Notion page as Markdown files, with images and attachments. | `to-markdown` |
| `mkv-to-mp4` | Converts videos to an MP4 that TVs, car stereos and consoles can play. | none |
| `project-compact` | Cleans up a project's files and trims its docs. It starts only when you ask for it by name. | none |
| `run-subagent` | Hands a task to another agent CLI and reviews the result. **The other agent runs without asking you to confirm anything.** | none |

On Antigravity, `project-compact` starts only when you call it as
`/project-compact`. It is meant to be started by hand everywhere.

## Install

`<plugin>` is `step-by-step` or `to-markdown`. `<name>` is a skill from the table
above.

| Where | What you get | Commands |
|---|---|---|
| Claude Code | a plugin | `claude plugin marketplace add spideydev-web/skills`<br>`claude plugin install <plugin>@spideydev-skills` |
| Claude Code | a skill without a plugin | `npx skills add spideydev-web/skills --skill <name> --agent claude-code` |
| Codex | a plugin | `codex plugin marketplace add spideydev-web/skills`<br>`codex plugin add <plugin>@spideydev-skills` |
| Codex | a skill without a plugin | `npx skills add spideydev-web/skills --skill <name> --agent codex` |
| Antigravity | any of the 7 skills | `npx skills add spideydev-web/skills --skill <name> --agent antigravity-cli` |

About the `npx skills` commands:

- They need [Node.js](https://nodejs.org). Run them inside your project folder:
  the skill is installed for that project.
- The installer sends anonymous usage statistics. To turn them off, set
  `DISABLE_TELEMETRY=1`.
- It may offer to add an extra skill called `find-skills`. That one is not part of
  this repository.

## Update

| Installed with | Commands |
|---|---|
| Claude Code plugins | `claude plugin marketplace update spideydev-skills`<br>`claude plugin update <plugin>@spideydev-skills` |
| Codex plugins | `codex plugin marketplace upgrade spideydev-skills` |
| `npx skills` | `npx skills update` |

By default Claude Code does not update third-party marketplaces on its own, so
run these when you want the latest version, then restart it.

## Requirements

All seven skills run on Claude Code, Codex and Antigravity. Each one checks what
it needs when it starts, tells you what is missing and offers to install it.

| Skill | Programs | Uses the network | Optional |
|---|---|---|---|
| `briciola` | none | no | |
| `scalino` | none | yes | |
| `pdf-to-md` | [`uv`](https://docs.astral.sh/uv/getting-started/installation/) | yes | |
| `notion-to-md` | [`uv`](https://docs.astral.sh/uv/getting-started/installation/) | yes | the `pdf-to-md` skill, for attached PDFs |
| `mkv-to-mp4` | [`ffmpeg`, `ffprobe`](https://ffmpeg.org/download.html) | no | |
| `project-compact` | [`git`](https://git-scm.com/downloads/) | no | |
| `run-subagent` | [`python3`](https://www.python.org/downloads/); **macOS or Linux only** | yes | at least one of `claude`, `codex`, `agy` other than the one you are using |

`pdf-to-md` downloads [PyMuPDF](https://pymupdf.readthedocs.io) on first use.
PyMuPDF is licensed under the AGPL and is not included in this repository.

## Licence

MIT. Each skill folder has its own `LICENSE` file.
