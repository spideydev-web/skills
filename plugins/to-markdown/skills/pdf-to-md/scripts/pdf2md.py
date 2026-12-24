#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pymupdf"]
# ///
"""PDF -> raw Markdown, faithful, with images extracted and linked.

Extracts the native text (no OCR) and the raster images of every page.
It does not rework: the output is an intermediate that an agent rewrites afterwards.

    uv run pdf2md.py "course/Lecture 6.pdf"   # one file
    uv run pdf2md.py "course/"                # the whole folder
    uv run pdf2md.py --self-check             # internal check
"""

import re
import sys
import unicodedata
from pathlib import Path

import pymupdf as fitz  # PyMuPDF

# A skipped file is reported once, by name, instead of through MuPDF's own messages.
fitz.TOOLS.mupdf_display_errors(False)

MIN_CHARS_SCANNED = 50   # below this the page has no useful text
MIN_IMG_PX = 80          # icons/spacers under this size are not content
MIN_PAGE_AREA = 0.08     # a content figure takes at least 8% of the page
FRAGMENTS_HINT = 4       # many discarded fragments = one figure split into pieces
TEXT_ENOUGH = 400        # over these characters the page explains itself
MAX_IMG_PAGES = 2        # the same image on more pages than this is template
REPEAT_RATIO = 0.6       # a line on more than 60% of the pages is a running header


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def boilerplate_lines(pages_lines: list[list[str]]) -> set[str]:
    """Lines repeated on almost every page: template, not content."""
    if len(pages_lines) < 4:
        return set()
    counts: dict[str, int] = {}
    for lines in pages_lines:
        for line in set(lines):
            counts[line] = counts.get(line, 0) + 1
    threshold = len(pages_lines) * REPEAT_RATIO
    return {line for line, n in counts.items() if n > threshold and len(line) < 120}


def clean(lines: list[str], page_no: int, boilerplate: set[str]) -> list[str]:
    out = []
    for line in lines:
        line = line.strip()
        if not line or line in boilerplate:
            continue
        if line == str(page_no):          # isolated page number
            continue
        out.append(line)
    # A slide number stuck at the end of a line ("...Proc. 2013 2") stays.
    # It can't be told apart from a content number ("topologies: 3") and whoever
    # reworks the text ignores it harmlessly, while data removed by mistake is gone.
    return out


def template_images(doc) -> set[int]:
    """Images found on too many pages: logo, band, frame. They are not content."""
    from collections import Counter
    pages_per_xref: Counter = Counter()
    for page in doc:
        for xref in {info[0] for info in page.get_images(full=True)}:
            pages_per_xref[xref] += 1
    return {x for x, n in pages_per_xref.items() if n > MAX_IMG_PAGES}


def blocks_with_y(page, keep: list[str]) -> list[tuple[float, str]]:
    """Text blocks with their height, keeping only the already cleaned lines."""
    survivors = set(keep)
    out = []
    for x0, y0, x1, y1, text, _, btype in page.get_text("blocks"):
        if btype != 0:
            continue
        lines = [l.strip() for l in text.splitlines() if l.strip() in survivors]
        if lines:
            out.append((y0, "\n".join(lines)))
    return out


def extract_images(doc, page, slug: str, images_dir: Path,
                   skip: set[int]) -> tuple[list[tuple[float, str]], int]:
    """Save the page's figures. Returns (y, name) pairs and how many fragments it dropped.

    The criterion is not the file's pixels but the area taken on the page: slides
    paste icons and text-as-image that are large at source but rendered at a few
    points. Measured on real slides: true figures 14-54% of the page,
    decorations 3-6%.
    """
    page_area = page.rect.width * page.rect.height
    saved, fragments = [], 0
    for idx, info in enumerate(page.get_images(full=True), start=1):
        if info[0] in skip:
            continue
        if info[2] < MIN_IMG_PX or info[3] < MIN_IMG_PX:
            continue

        rects = page.get_image_rects(info[0])
        rect = rects[0] if rects else None
        if rect and (rect.width * rect.height) / page_area < MIN_PAGE_AREA:
            fragments += 1
            continue

        raw = doc.extract_image(info[0])
        name = f"{slug}-p{page.number + 1:02d}-{idx}.{raw['ext']}"
        (images_dir / name).write_bytes(raw["image"])
        y = rect.y0 if rect else float("inf")   # no known position: at the bottom
        saved.append((y, name))
    return saved, fragments


def convert(pdf_path: Path) -> tuple[Path, list[str]]:
    """Write <name>.raw.md next to the PDF. Returns (output, warnings)."""
    doc = fitz.open(pdf_path)
    if doc.needs_pass:
        raise ValueError("password protected")
    if not len(doc):
        raise ValueError("no readable pages")

    slug = slugify(pdf_path.stem)
    images_dir = pdf_path.parent / "images"
    images_dir.mkdir(exist_ok=True)
    skip = template_images(doc)
    pages_lines = [p.get_text("text").splitlines() for p in doc]
    boilerplate = boilerplate_lines(pages_lines)

    chunks, warnings, empty_pages = [], [], []
    for page in doc:
        n = page.number + 1
        lines = clean(pages_lines[page.number], n, boilerplate)
        images, fragments = extract_images(doc, page, slug, images_dir, skip)

        # Scan = little text AND a picture covering the page. Little text alone
        # means instead "slide with a title and a chart", which is normal.
        chars = sum(len(l) for l in lines)
        if chars < MIN_CHARS_SCANNED and images:
            empty_pages.append(n)

        # Text and images interleaved in the page's vertical order: the text says
        # "as the following figure shows" and must stay next to the right one.
        flow = [(y, f"![p{n}](images/{name})") for y, name in images]
        # Only where the text is not enough: on an already explicit slide those
        # fragments are underlines and highlights, not a missing figure.
        if not images and fragments >= FRAGMENTS_HINT and chars < TEXT_ENOUGH:
            flow.append((float("inf"), f"_(this page contains a figure made of "
                                       f"{fragments} separate fragments: it can't be rebuilt "
                                       f"automatically, look at the original slide)_"))
        flow += [(y, text) for y, text in blocks_with_y(page, lines)]
        body = "\n\n".join(t for _, t in sorted(flow, key=lambda item: item[0]))
        chunks.append(f"## Page {n}\n\n{body or '_(no extractable text)_'}\n")

    if len(empty_pages) > len(doc) * 0.5:
        warnings.append(
            f"{pdf_path.name}: {len(empty_pages)}/{len(doc)} pages without extractable text. "
            "It looks like a scan: run an OCR tool on it first."
        )

    out_path = pdf_path.with_suffix(".raw.md")
    header = f"<!-- extracted from {pdf_path.name} — {len(doc)} pages — faithful text, not reworked -->\n\n"
    out_path.write_text(header + "\n".join(chunks), encoding="utf-8")
    doc.close()
    return out_path, warnings


def self_check() -> None:
    """Synthetic 5-page PDF with a repeated header and page numbers."""
    import contextlib
    import io
    import tempfile

    logo = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 200), 0)
    logo.set_rect(logo.irect, (255, 0, 0))
    figure = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 300, 300), 0)
    figure.set_rect(figure.irect, (0, 128, 255))

    doc = fitz.open()
    for i in range(1, 6):
        page = doc.new_page()
        page.insert_image(fitz.Rect(300, 40, 400, 140), pixmap=logo)   # on every page
        if i == 2:
            page.insert_image(fitz.Rect(150, 300, 450, 600), pixmap=figure)  # only here, large
        page.insert_text((50, 50), "Computer Science Course")    # boilerplate: on every page
        page.insert_text((50, 90), f"Unique content of page number {i}")
        page.insert_text((50, 130), str(i))                      # isolated page number
    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / "Test 1.pdf"
        doc.save(pdf)
        out, warns = convert(pdf)
        text = out.read_text(encoding="utf-8")

        assert "Computer Science Course" not in text, "repeated header not removed"
        assert "Unique content of page number 3" in text, "content lost"
        assert "\n3\n" not in text, "isolated page number not removed"
        assert text.count("page number") == 5, "a page went missing"
        assert "## Page 5" in text, "page headings missing"
        assert out.name == "Test 1.raw.md", f"wrong output name: {out.name}"
        assert not warns, f"unexpected warning: {warns}"
        assert slugify("Lecture 6") == "lecture-6"

        extracted = sorted(q.name for q in (pdf.parent / "images").iterdir())
        assert len(extracted) == 1, f"repeated logo or decoration not filtered: {extracted}"
        assert extracted[0].startswith("test-1-p02"), f"unique figure lost: {extracted}"

        # one broken and one password-protected PDF must not stop the others
        folder = Path(tmp) / "mixed"; folder.mkdir()
        doc.save(folder / "good.pdf")
        doc.save(folder / "locked.pdf", encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
        (folder / "broken.pdf").write_bytes(b"not a pdf")
        errors = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
            assert run([str(folder)]) == 1
        assert (folder / "good.raw.md").exists()
        assert not (folder / "locked.raw.md").exists() and not (folder / "broken.raw.md").exists()
        assert "skipped locked.pdf: password protected" in errors.getvalue(), errors.getvalue()
        assert "skipped broken.pdf: " in errors.getvalue(), errors.getvalue()
    print("self-check ok")


def run(args: list[str]) -> int:
    if not args:
        print(__doc__)
        return 1
    if args[0] == "--self-check":
        self_check()
        return 0

    target = Path(args[0]).expanduser()
    pdfs = sorted(target.glob("*.pdf")) if target.is_dir() else [target]
    if not pdfs:
        print(f"no PDF in {target}", file=sys.stderr)
        return 1

    status, all_warnings = 0, []
    for pdf in pdfs:
        try:
            out, warnings = convert(pdf)
        except Exception as error:  # one unreadable PDF must not stop the others
            print(f"skipped {pdf.name}: {error}", file=sys.stderr)
            status = 1
            continue
        print(f"  {pdf.name} -> {out.name}")
        all_warnings += warnings

    for w in all_warnings:
        print(f"\n[!] {w}", file=sys.stderr)
    return status


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1:]))
