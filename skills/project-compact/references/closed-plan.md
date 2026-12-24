# Consolidating a closed Superpowers plan

Work only on the repository and the plan you identified; `<slug>` is the plan's
file name without `.md`. Sources and destinations must resolve inside the
perimeter of the cleanup.

1. **Closed?** Every checkbox of the plan is ticked, or every task is `complete`
   in the ledger in `.superpowers/sdd/`, and the spec belongs to the same work. In
   doubt, keep everything. If you find only already archived sources and the final
   document, check that the consolidation is complete and close the step.
2. **Write `docs/features/<slug>.md`** from the spec, plan, ledger, code and
   tests: what it does, how it works, the constraints and decisions in force, the
   limits and the open debts (including the `minor (deferred)` ones). An existing
   document is extended, keeping what is still valid. Reread the result before
   moving the sources.
3. **Archive** spec and plan with `git mv` into `docs/superpowers/archive/<slug>/`,
   after checking for collisions, local changes and links to the sources; update
   the links that matter. The ledger stays. Check that each source arrived and that
   the final document reads well, and report a partial archive with its reason. A
   commit, if the surrounding workflow calls for one, covers only the document,
   the moved sources and the link updates.
