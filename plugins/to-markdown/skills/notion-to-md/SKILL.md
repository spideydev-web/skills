---
name: notion-to-md
description: "Use when a public Notion page has to become Markdown files on disk - university notes, a wiki, a shared page with subpages, images and PDF attachments. Use for requests in any language to export a Notion page to Markdown or to download notes from Notion. Also use when a Notion export must keep its images, LaTeX equations and attachments instead of losing them."
license: MIT
compatibility: "Works in Claude Code, Codex, Antigravity. Needs: uv. Optional: pdf-to-md. Uses the network."
---

# notion-to-md

Exports a **public** Notion page to Markdown, with images and attachments on disk.
Talk to the user in their language.

Two phases of very different cost: **extraction**, deterministic and free, and the
**images phase**, done by a model. Keep them apart.

<!-- doctor:start -->
## Before you start

Read `requirements.json` in this skill's folder and check it at every start, or when the user asks for a check.

1. If your environment or operating system is not listed, say the skill can't run here and where it can, link https://github.com/spideydev-web/skills#requirements, and stop.
2. Run each `check` command and see that each key's variable is set. Use no network and never test or print a key. If nothing is missing, go on without mentioning the check.
3. Otherwise show a "You need" list with ✓ and ✗, in the user's language and in plain words. Offer to install each missing item from its `guide`, and install it only after a yes; if you can't, give the steps one at a time. A missing required item stops the skill until it is installed: show the list and don't replace the item with a workaround of your own. A missing `optional` item doesn't stop the skill: say what won't work and go on.
4. Keys are never pasted in chat: say which file they go in.
<!-- doctor:end -->

## Phase 1 — Extraction (local, no model)

`<skill>` is the folder holding this `SKILL.md`.

```bash
uv run <skill>/scripts/notion2md.py "<url>" --tree            # tree, writes nothing
uv run <skill>/scripts/notion2md.py "<url>" --dest "FOLDER"   # export
uv run <skill>/scripts/notion2md.py --self-check              # internal check, offline
```

**Always show `--tree` and stop for confirmation before writing.** The tree lists
the chapters grouped by the page's headings ("Notes", "Homework", "Useful
material"): that is where you see what you are about to export and what you
aren't.

`--dest` is mandatory: there is no default path, and a wrong default writes files
somewhere you find months later.

What it does:

- calls `loadCachedPageChunkV2` on the page's `notion.site` domain, **without a
  token**; if the page isn't public it exits with an explicit message, not with a
  traceback;
- **the direct children become one file each**, with an order prefix
  (`08 - Derivatives.md`): the file system sorts alphabetically and the sequence
  of a course is real information. Deeper subpages go **inline** as subsections:
  on their own they don't stand up;
- images go in `images/`, with names prefixed by the page's slug; attachments in
  `files/`;
- equations `$$…$$`, inline equations `$…$`, `<details>` toggles, blockquote
  callouts, columns flattened into sequence, all rendered natively by Obsidian;
- a block of an unexpected type **doesn't disappear**: the text stays, with
  `<!-- notion: block 'x' rendered as text -->` above it. At the end of the run
  the types found are listed;
- frontmatter with `notion_url`, `notion_id`, `notion_section`, `order`,
  `content_hash`.

### Exporting the same page again

`content_hash` protects work done by hand: if the file on disk no longer matches
the exported one, the script **skips** the file and says so. `--force`
overwrites. The case to avoid is exactly this: you export, add to the notes,
export again for a fix and eat your additions.

### Traps already paid for

- The API schema changed: records are now `block[id].value.value`, before they
  were `block[id].value`. A script assuming only one reads **zero blocks without
  an error**. The script handles both.
- The page id is the **last** 32 hexadecimal digits of the URL. A free match picks
  them up shifted, because the title holds hexadecimal letters too (`calculus` →
  c, a): the id comes out plausible and the API answers 400.
- Without a browser `User-Agent` → 403.

## Phase 2 — Images (one subagent, mid-tier model; on Claude Code: Sonnet)

The text **is not rewritten**: those notes were already structured by whoever
wrote them, and rewriting is the only way to make them worse. The model phase is
only for the images.

### Prompt to pass word for word

Fill in `<file>`, the exported document.

> Open `<file>.md` and every image it links in `images/`, and look at each one.
>
> Other documents share `images/`. Yours are only the images named like the links
> in `<file>.md`: the same page slug, then `-img-` and a number
> (`derivatives-img-01.png`). Never delete or move any other file there.
>
> If the content is **entirely** text or a table (a screenshot of slides, of code,
> of a definition), transcribe it in Markdown in place of the `![...]` link and
> **delete the file**. The transcription is faithful: same formulas, same terms,
> no summary.
>
> If the image is a schema, a diagram, a chart or a geometric figure, **leave it
> linked** even if it contains words: without the drawing those words mean
> nothing. Add a one-line caption, in the language of the text, if there is none.
>
> When you finish, check that every image link points to an existing file and that
> none of this document's images is left orphan in `images/`.

Several documents → one subagent per document, in parallel, same prompt. Without
subagents, do the work in this session, one document at a time.

## Attachments

PDFs downloaded into `files/` are converted with **`pdf-to-md`**, the sister
skill. Other formats (zip, xlsx, docx) stay as they are: that is how you want
them.
