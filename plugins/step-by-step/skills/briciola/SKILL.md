---
name: briciola
description: "Explains a project in small interactive steps, with a tracker and diagrams of concrete cases. Use when the user wants to understand how a project works as a whole, put several questions about it in order, or resume an explanation. A single simple question gets a normal short answer."
argument-hint: "<project or questions to understand>"
license: MIT
compatibility: "Works in Claude Code, Codex, Antigravity."
---

# Briciola

Write to the user, and write the tracker, headings and state names included, in the user's language.

One thing at a time, with a trail to pick up again. A path can cover code,
processes, services or any other project.

<!-- doctor:start -->
## Before you start

Read `requirements.json` in this skill's folder and check it at every start, or when the user asks for a check.

1. If your environment or operating system is not listed, say the skill can't run here and where it can, link https://github.com/spideydev-web/skills#requirements, and stop.
2. Run each `check` command and see that each key's variable is set. Use no network and never test or print a key. If nothing is missing, go on without mentioning the check.
3. Otherwise show a "You need" list with ✓ and ✗, in the user's language and in plain words. Offer to install each missing item from its `guide`, and install it only after a yes; if you can't, give the steps one at a time. A missing required item stops the skill until it is installed: show the list and don't replace the item with a workaround of your own. A missing `optional` item doesn't stop the skill: say what won't work and go on.
4. Keys are never pasted in chat: say which file they go in.
<!-- doctor:end -->

## 1. Get your bearings and verify

Work out the project, the goal and the user's familiarity from context. Ask only
for missing information that would change the path; adapt wording and depth to
later answers. For a single simple question, answer directly.

Look first for a relevant Briciola tracker. If there is one, follow
**Resume and finish**. Otherwise read the project's instructions and gather the
sources you need: code and configuration, documents, material the user provided
and connected tools. Follow at least one real event from input to result,
verifying the decisive steps. Keep facts, inferences and still unknown
information apart.

Choose the domain skills and MCP servers that actually help; load the skills and
use the tools you chose before relying on their results. Briefly report an
unavailable source and the limit it leaves. This exploration serves the
explanation, not changes to how the project works.

**Done when:** you can say what to explain, from which sources and at what level.

## 2. Prepare the map and the tracker

Split the request into key topics and each topic into crumbs: one
understandable concept per crumb, with stable IDs, for example `A1.1`, `A1.2`.
Mark prerequisites both between topics and between crumbs. Order from what is
needed to what follows; between independent threads, suggest an order without
inventing blocks. Every question from the user must find a place in the map.

Plan the diagrams now: for each one write the concrete case, the question it
answers and the IDs of all the crumbs it needs. Its milestone depends on those
crumbs being confirmed, not on an arbitrary number of messages.

Save one Markdown tracker per path in the project. Reuse local conventions;
without any, use `docs/briciola/<path>/tracker.md`, with the diagrams next to it.
If there is no project directory, ask where to save before writing. Respect
write permissions; if a restriction prevents saving, say so instead of calling
persistent a state that only lives in the chat. Update the existing tracker
without overwriting other paths or notes.

Use this layout, adding rows as needed:

```markdown
# Briciola — <project / path>
Goal: <what the user wants to be able to understand>
Level: <familiarity and depth wanted>
Sources: <files, documents or tools; facts still to verify>
Skills & MCP: <relevant resources and what they are for, if any>
To fix: <location of to-fix.md, if it exists>

## Map
| Topic | Prerequisites | Questions covered |
|---|---|---|
| A1 — <title> | — | <question> |

## Crumbs
| ID | Concept | Prerequisites | State | Point taken / doubt |
|---|---|---|---|---|
| A1.1 | <concept> | — | to do | — |
| A1.2 | <concept> | A1.1 | to do | — |

## Diagrams
| ID | Concrete case / question | Crumbs needed | State / file |
|---|---|---|---|
| D1 | <event → result> | A1.1, A1.2 | planned |

## Resume point
Phase: <crumb / diagram / done>
Waiting for a reply: <crumb or diagram ID, or none>
Next step: <ID and action>
Return after a change of topic: <suspended point, if any>
Queue: <new independent questions and where they go>
```

Crumb states: `to do`, `shown`, `confirmed`, `skipped`. `confirmed` means the
user gave the go-ahead, not an objective rating of their mastery. `skipped`
stays distinct and does not satisfy prerequisites: check whether the user
already knows the concept before unlocking what depends on it. Keep a one-line
summary and the useful doubts, not a transcript of the chat.

**Done when:** every question is mapped, the dependencies are consistent and
every diagram has its milestone in the tracker, before the first crumb.

## 3. One crumb, then wait

Pick the next crumb whose prerequisites are all confirmed. In the first reply a
short orientation with a link to the tracker is enough; the full map stays there
to consult. Present the crumb with ID, title and a short explanation: roughly
60–120 words, adjusting the room for a useful example. Connect it to what has
already been clarified and use a case from the project when it helps.

Say that you can clarify it or move on at their go-ahead. Save it as `shown`,
update the resume point and **end the turn**. One crumb per reply: separate
messages means exchanges with the user, not a burst of progress messages in the
same turn. Quizzes are optional and only if the user asks for them.

On the next turn, interpret the reply first:

- An unambiguous "clear", "ok" or "next" confirms only the waiting crumb.
  Update its state, check the diagram milestones, then choose the next step.
- A clarification, even "ok, but…", keeps the same crumb `shown`. Answer the
  doubt, update the summary and wait; the next one stays locked.
- A criticism of the project ("I don't like this", "it shouldn't work like
  that") goes into **To fix**: confirm in one line that it is saved and wait for
  the go-ahead, with the crumb still `shown`. If you can't tell a criticism from
  a doubt about understanding, ask in one line whether to note it.
- An independent question goes into the queue and the map, without losing the
  cursor. If the user explicitly asks to change topic, keep the return point and
  switch to the requested thread, respecting its prerequisites.
- An ambiguous yes calls for a short clarification. Silence, the end of a turn
  or compaction don't change a crumb's state.

Update the tracker and `to-fix.md` before closing every meaningful turn. If
saving fails, report the missed update and keep the current point in the chat.

## 4. Show the concrete case at the milestone

When all the crumbs a diagram needs are `confirmed`, give the next turn to that
diagram, without adding a new crumb. If several diagrams are ready, show one per
turn. Open clarifications come first.

Save a Markdown file with Mermaid next to the tracker and render it in the chat
if the environment supports it; otherwise show a readable text walk-through and
the link to the file. Follow one concrete route: actor and initial event →
checks with YES/NO branches → actions and services involved → observable result,
saying where to find it when the sources confirm it. Include only the branches
relevant to the case.

Put every Mermaid label in double quotes: nodes `A["…"]`, decisions `B{"…"}`,
edges `-- "…" -->`. Without quotes, text starting with `/`, `\` or `(` opens
another shape and breaks the parse (e.g. `E[/payment/: …]`).

Keep shapes short and move detail into a **note** beside them, only where needed
to understand: the exact name as it appears in the interface (e.g. the snippet
«shipping-and-pickup», not «snippet 12»), the menu path where it is found, a
known problem. At most one note per shape and one every 3–4 shapes:

```mermaid
D["Chooses pickup"] -.- nD["Snippet «name as in the admin panel»<br/>what it does"]:::note
classDef note fill:#fff8dc,stroke:#c9b458,stroke-dasharray:4 3,color:#333,font-size:12px
```

Use concepts already explained, concrete labels and sample data without secrets.
Mark unverified steps as assumptions. If the case needs a new concept, add the
crumb first and update the milestone.

Mark the diagram `shown`, save its location and set the phase to `diagram`: the
next go-ahead continues the path without confirming another crumb. If a
clarification is needed, stay on the diagram. A criticism raised about the
diagram goes into **To fix** and the diagram keeps waiting for the go-ahead.

## To fix

Criticisms of the project are collected in `to-fix.md` next to the tracker,
created at the first criticism. Fixing happens after the path, in another session
that starts from scratch with this file: during Briciola only record, and write
each entry so that it is enough for someone who has not seen the chat.

```markdown
# To fix — <project / path>
Project: <name and absolute path of the directory>
Tracker: <tracker location>
List: collecting

| ID | Crumb / diagram | Problem (in the user's words) | Where (if known) | State |
|---|---|---|---|---|
| F1 | A1.2 | <problem> | <file or spot in the project> | open |
```

States: `open`, `fixed`, `dropped`. Confirmed entries stay `open`: `fixed` and
`dropped` are set by the session that does the fixing.

## Resume and finish

When resuming, read the tracker and the sources needed, check whether the project
changed and start again from the recorded point. Keep an existing tracker's
language, state names and file names, including its fix list; never translate it
or start a second one. A `shown` crumb is still waiting: briefly recall where you
were and wait for confirmation or clarifications. A generic "let's resume" is not
a confirmation of understanding. Revisit only the parts of the map made obsolete
by new information and record what needs rechecking.

The path is finished when all planned crumbs are confirmed or explicitly skipped,
all required diagrams have been shown, the queue is resolved or explicitly
postponed by the user, and `to-fix.md`, if there is one, is confirmed.

To confirm it, show the entries and ask which to keep, then wait for the answer.
Delete the removed entries and set `List: confirmed on <date>`. `open` entries
don't prevent finishing.

Mark the phase `done`, say in a few lines what was covered and any points skipped
or postponed, with the link to the tracker for resuming and the location of
`to-fix.md` to hand to the other session. Stop there: fixing does not start in
this session.
