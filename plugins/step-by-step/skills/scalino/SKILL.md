---
name: scalino
description: "Guides the user through doing a procedure by hand, one action per turn, checking each result and keeping a tracker. Use when the user asks to be walked step by step through a setup, a sign-up or a practical task, or to resume a guided procedure. To understand how a project works use briciola; a simple request for instructions does not need this."
argument-hint: "<result to reach by hand>"
license: MIT
compatibility: "Works in Claude Code, Codex, Antigravity. Uses the network."
---

# Scalino

Write to the user, and write the tracker, headings and state names included, in the user's language.

The user does, the agent guides. A step holds a single practical action and the
way to recognise its outcome; the next step waits for that outcome.

<!-- doctor:start -->
## Before you start

Read `requirements.json` in this skill's folder and check it at every start, or when the user asks for a check.

1. If your environment or operating system is not listed, say the skill can't run here and where it can, link https://github.com/spideydev-web/skills#requirements, and stop.
2. Run each `check` command and see that each key's variable is set. Use no network and never test or print a key. If nothing is missing, go on without mentioning the check.
3. Otherwise show a "You need" list with ✓ and ✗, in the user's language and in plain words. Offer to install each missing item from its `guide`, and install it only after a yes; if you can't, give the steps one at a time. A missing required item stops the skill until it is installed: show the list and don't replace the item with a workaround of your own. A missing `optional` item doesn't stop the skill: say what won't work and go on.
4. Keys are never pasted in chat: say which file they go in.
<!-- doctor:end -->

## 1. Start from the real situation

Work out from context the wanted result, the starting point, and the tools and
access already available. Ask only what changes the next step. Look for a
relevant Scalino tracker: if there is one, follow **Resume and finish** before
proposing actions.

Read the project's instructions and verify the sources you need. For services and
interfaces check current official documentation, links and command names; use the
domain skills and connected tools that help you look around. If a concrete doubt
remains (unverified interface, command or link, sources that disagree), run a
**web search** before saving the tracker, without involving the user. Use the
documentation and web search tools you have; if there are none, say so in one
line and go on.

If something stays unverified, write `to verify` in that step's action. When you
get there, say so and ask what the user sees, or for a screenshot without
sensitive data: instructions and URLs written in the step must come from verified
sources.

The operations are the user's to do. Use your tools for permitted checks and for
the tracker; carry out part of the procedure yourself only if the user asks,
recording exactly what you did and verified. Passwords, one-time codes and secret
keys are typed directly into the service, never into the chat or the tracker.

**Done when:** you know where you start from and which observable result to reach.

## 2. Order the actions and save the path

Break the result into steps with stable IDs (`S1`, `S2`), real prerequisites and
an observable outcome for each. A step must be doable without another list of
instructions: split a generic "create the account" into the needed passages if it
involves a form, an email confirmation and a first sign-in. A few adjacent clicks
towards a single outcome can stay in the same step. Plan for the forks that
change the next action, without imposing operations already done or not
applicable.

Save the tracker in the project following local conventions; otherwise use
`docs/scalino/<procedure>/tracker.md`. If there is no project directory, ask
where to save it before writing. Respect permissions and preserve other paths.
If saving is prevented, say that the state lives only in the chat and don't
promise a persistent resume.

```markdown
# Scalino — <procedure>
Goal: <verifiable end result>
Context: <service, environment and access already available; no secrets>
Sources: <verified links or files; any uncertainties>
Skills & MCP: <relevant resources and what they are for, if any>

| ID | Action | Prerequisites | Expected outcome | State | Reported outcome / blocker |
|---|---|---|---|---|---|
| S1 | <concrete action> | — | <what should appear or happen> | to do | — |
| S2 | <concrete action> | S1 | <result> | to do | — |

Waiting for outcome: <ID or none>
Next step: <ID and action, or final check>
Suspended point: <if the topic changes>
Conclusion: <in progress / finished / suspended; parts skipped or still open>
```

States: `to do`, `waiting`, `done`, `blocked`, `skipped`. Keep only the
instructions, outcomes and obstacles useful for resuming. Mark as already `done`
the prerequisites whose outcome the user has confirmed.

**Done when:** the path reaches the goal, with clear outcomes and dependencies.

## 3. Give a single action and end the turn

Pick the next step whose prerequisites are done. Show only:

> **Step S1 — <action>**
> <Where to go: verified link or precise location in the interface.>
> <What to do: concrete verb, exact label, any value to enter.>
> **Expected result:** <observable signal>.
> <Short request to confirm the outcome or describe what appears.>

Adapt the granularity to the user's familiarity; a few lines are enough. Explain
why only as much as needed to do the action well. Before a step with significant
consequences, such as a payment, publishing or deletion, spell out the concrete
effect and check that it falls within the authorized goal.

Mark the step `waiting`, save the cursor and **end the turn**. Don't send the
following steps as progress messages in the same turn. The full list stays in the
tracker; diagrams are only for when they clarify a choice.

## 4. Interpret the outcome, then choose the next step

- An unambiguous "done" or a confirmation of the expected result completes the
  step. Record the outcome as reported by the user, without claiming checks you
  did not do; if the operation needs a decisive check, guide them through that
  check. Then present a single next action, on the branch that matches the real
  outcome.
- "Got it", "ok" or "next" without a clear outcome don't prove it was carried
  out. Briefly ask whether they got the expected result; keep the current step.
- A question or "done, but I see an error" leaves the step open. On an error mark
  it `blocked`, collect the message or the difference from what was expected and
  propose a single recovery action. Check its outcome before unblocking the
  dependent steps; avoid repetitions that could duplicate payments or data.
- "I can't find it", or an interface different from the expected one, marks the
  step `blocked` and climbs one rung per turn:
  1. Ask for a screenshot without sensitive data, or a description.
  2. Propose a single recovery action based on what the user sees.
  3. **Last resort**, only if the recovery fails or what you received is not
     enough to propose one: do a single round of web search, preferring official
     guides and checking their date. Note in the blocker that the round was done,
     update `Sources` and present the same step again with the same ID and the
     link to the source.
  4. If that is still not enough, the step stays `blocked`: ask whether to turn
     to support or take another route, with no further searches on that step.
- If the user skips a step, mark it `skipped`, not `done`: the dependent steps
  stay blocked as long as the prerequisite is needed. Adapt the path if a
  verified alternative route reaches the same outcome.
- An explicit change of topic keeps the suspended point. A clarification about
  the current step is handled at once, without presenting another step.

Update the tracker before closing every meaningful turn. If saving fails, report
the missed update and keep the current point in the chat.

## Resume and finish

Reread the tracker, check for relevant changes in the sources and recall the
action left open. Keep an existing tracker's language, state names and file
names; never translate it or start a second one. "Let's resume", silence and
compaction don't complete a step. Ask for the outcome if it is missing; avoid
repeating an action already carried out.

The path ends when the final outcome is confirmed: the last instruction sent is
not enough. If a final check is missing, give it a step of its own. Mark
`finished` only for a goal that was reached; for interrupted work keep
`suspended` with the blocker. Briefly report the result, any parts skipped or
left open and the link to the tracker.
