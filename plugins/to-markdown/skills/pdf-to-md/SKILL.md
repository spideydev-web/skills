---
name: pdf-to-md
description: "Use when converting a PDF into readable Markdown study notes - lecture slides, papers, handouts, university course material - especially when the figures and charts matter and must end up as linked images rather than being lost. Extracts native text and raster images locally with PyMuPDF (no OCR, no API), then rewrites the raw extract into thematic notes in the user's language. Use for requests in any language to convert a PDF to Markdown, turn slides into notes, or extract the text and images from a PDF."
license: MIT
compatibility: "Works in Claude Code, Codex, Antigravity. Needs: uv. Uses the network."
---

# pdf-to-md

Converts PDFs into readable Markdown notes, with the images extracted into
`images/` and linked. Talk to the user in their language.

Two separate phases, of very different cost: **extraction**, deterministic and
free, and **rework**, done by a model. Keep them apart: the raw extract can
always be regenerated in half a second, the rework can't.

<!-- doctor:start -->
## Before you start

Read `requirements.json` in this skill's folder and check it at every start, or when the user asks for a check.

1. If your environment or operating system is not listed, say the skill can't run here and where it can, link https://github.com/spideydev-web/skills#requirements, and stop.
2. Run each `check` command and see that each key's variable is set. Use no network and never test or print a key. If nothing is missing, go on without mentioning the check.
3. Otherwise show a "You need" list with ✓ and ✗, in the user's language and in plain words. Offer to install each missing item from its `guide`, and install it only after a yes; if you can't, give the steps one at a time. A missing required item stops the skill until it is installed: show the list and don't replace the item with a workaround of your own. A missing `optional` item doesn't stop the skill: say what won't work and go on.
4. Keys are never pasted in chat: say which file they go in.
<!-- doctor:end -->

## Phase 1 — Extraction (local, about 0.2s per document)

`<skill>` is the folder holding this `SKILL.md`.

```bash
uv run <skill>/scripts/pdf2md.py "course/Lecture 6.pdf"   # one file
uv run <skill>/scripts/pdf2md.py "course/"                # the whole folder
uv run <skill>/scripts/pdf2md.py --self-check             # internal check
```

It produces `Lecture 6.raw.md` next to the PDF and the images in `course/images/`,
named `lecture-6-p03-1.png` (prefix from the file name, so several lectures share
the folder without colliding).

What it does and what it doesn't:

- reads **native text only**: no Tesseract, no OCR, no network once `uv` has
  fetched PyMuPDF on the first run;
- extracts raster images over 80px (below that they are icons and spacers);
- **drops images that recur on more than 2 pages**: they are the template's logos,
  bands and frames. A deterministic criterion on the xref, not a heuristic.
  Measured: on one course document it takes 90 extracted images down to 41
  without losing a figure;
- **interleaves images with the text by vertical position**, instead of piling
  them at the bottom of the page: "as the following figure shows" must stay next
  to the right figure, or whoever reworks it pairs them at random when there are
  two;
- removes running headers repeated on over 60% of the pages and isolated page
  numbers;
- does **not** remove a number stuck at the end of a line: it can't be told apart
  from data, and the rework ignores it on its own;
- if more than half the pages have very little text **and** a large image, it
  warns that the PDF is probably scanned: run an OCR tool on it first. There is no
  automatic fallback: no API, by choice;
- a PDF that can't be read or is password protected is reported as
  `skipped <name>: <reason>`; the others are still converted and the exit code is
  1. Tell the user which ones were skipped.

On the two kinds of document: in slides exported from PowerPoint the template is
vector and doesn't end up among the images, so everything that comes out is
content. In text documents the template is often raster and repeated on every
page: there the recurrence filter does the work. Neither case needs a model to
decide relevance.

## Phase 2 — Rework (one subagent per document, in parallel)

The raw extract is faithful but indigestible: many pages, little content per page.
For each document launch a subagent with a mid-tier model (on Claude Code:
Sonnet; this is rewriting, not reasoning) and pass it the style prompt below. Fill
in `<file>` and `<language>`, the language the user asked for, otherwise the one
they write in, and change nothing else, so that N documents don't drift apart.

### Style prompt (pass it word for word)

> Read `<file>.raw.md`. Write `<file>.md`: study notes in <language>, keeping the
> technical vocabulary in its original language.
>
> Merge the pages into **thematic blocks**, not one section per page. Each block is
> a `##` with a title of your own; inside it, the original slide titles stay as
> points in **bold**, so the source can be found again later.
>
> Don't change the meaning and don't add notions that aren't there. Fix obvious
> typos of the original. If a statement is ambiguous, report it as it is instead
> of interpreting it.
>
> The images: **open them all and look at them**, one by one.
>
> If the content is **entirely** text or a table (a screenshot of a definition, of
> code, of a list), transcribe it in Markdown in place of the `![...]` link and
> **delete the file** from `images/`. The transcription is faithful: same
> formulas, same terms, no summary.
>
> If it is a schema, a diagram, a chart or a figure, **leave it linked** even if it
> contains words: without the drawing those words mean nothing. Put it at the end
> of the block it belongs to, with a one-line caption saying what it shows (the
> values, the comparison, the trend).
>
> Other documents share `images/`. Yours are only the images named like the links in
> `<file>.raw.md`: the same prefix, then `-p`, a page number and an index
> (`lecture-6-p03-1.png`). Never delete or move any other file there.
>
> When you finish, no link may point to a file that isn't there, and none of this
> document's images may be left orphan in `images/`.
>
> End with `## References`, collecting the bibliographic citations scattered in the
> slides. At the top, a YAML frontmatter: `title`, `author`, `converted` (date of
> conversion), `source_pdf`.

### Orchestration

- 1 document → do it in this session, without a subagent.
- Several documents → one subagent per document, all in parallel, same prompt.
  Without subagents, do the work in this session, one document at a time.
- The `.raw.md` stays on disk: it is the verifiable source if the rework gets
  something wrong.
- Images deleted because they were transcribed are not lost: `pdf2md.py`
  regenerates them from the PDF in half a second. Same transcription rule as the
  sister skill `notion-to-md`.

## Why not Marker, Docling, MinerU or OCR APIs

Measured on native university slides (exported from PowerPoint): the text comes out
perfectly with PyMuPDF in 0.2s and the figures are rasters that can already be
extracted. Marker, MinerU and Docling solve a problem that isn't there (complex
layout, scans) at the price of models, GPU and a setup to maintain. Real scans
need an OCR tool first, run by hand.
