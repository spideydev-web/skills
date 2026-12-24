#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""Export a public Notion page to Markdown.

Phase 1 of notion-to-md: deterministic, with no model and no token.
Notion's internal APIs answer in the clear for publicly shared pages; the
official API is not used precisely so that no page has to be connected to an
integration by hand.
"""

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")  # without it Notion answers 403
CHUNK_LIMIT = 300
MAX_CHUNKS = 30          # beyond this the page is pathological: better stop than loop
HASH_LEN = 16            # enough to notice a hand edit

# Blocks that produce no output and are not a gap: navigation structures.
IGNORED = {"table_of_contents", "breadcrumb", "divider_invisible", "alias"}


# ------------------------------------------------------------------------ network

def post(workspace: str, page_id: str, chunk: int, cursor: dict) -> dict:
    body = json.dumps({
        "page": {"id": page_id},
        "limit": CHUNK_LIMIT,
        "cursor": cursor,
        "chunkNumber": chunk,
        "verticalColumns": False,
    }).encode()
    req = urllib.request.Request(
        f"https://{workspace}/api/v3/loadCachedPageChunkV2",
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def fetch_page(workspace: str, page_id: str) -> dict:
    """All the page's blocks, following chunks as long as the cursor is not empty."""
    blocks, cursor, chunk = {}, {"stack": []}, 0
    while chunk < MAX_CHUNKS:
        try:
            data = post(workspace, page_id, chunk, cursor)
        except urllib.error.HTTPError as err:
            if err.code in (401, 403, 404):
                raise SystemExit(
                    f"Notion answers {err.code} for page {page_id}.\n"
                    "The page is not public: open it in Notion, Share -> "
                    "Publish to web, then run again."
                )
            raise
        blocks.update(data.get("recordMap", {}).get("block", {}))
        cursor = data.get("cursor") or {"stack": []}
        if not cursor.get("stack"):
            break
        chunk += 1
    return blocks


def unwrap(record: dict) -> dict:
    """Notion changed shape: records are now block[id].value.value.

    The old schema (block[id].value) still exists on some workspaces, and a
    script assuming only one of them reads zero blocks without raising.
    """
    value = record.get("value", record)
    return value.get("value", value)


def download(url: str, dest: Path) -> bool:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            dest.write_bytes(resp.read())
        return True
    except Exception as err:                      # network, 403 on expired url, timeout
        print(f"  ! download failed {dest.name}: {err}", file=sys.stderr)
        return False


def proxy_url(workspace: str, source: str, block_id: str, kind: str = "image") -> str:
    """Notion's S3 URL is signed and expires; the public proxy is stable.

    Two different, not interchangeable endpoints: /image/ for images,
    /signed/ for attachments. Swapped, they give 422 and 403.
    """
    if not source.startswith("http"):
        return source
    return (f"https://{workspace}/{kind}/{urllib.parse.quote(source, safe='')}"
            f"?table=block&id={block_id}&cache=v2")


# ----------------------------------------------------------------------- identity

def page_id_from_url(url: str) -> tuple[str, str]:
    """Returns (workspace, uuid). The id is the hexadecimal at the end of the URL."""
    parsed = urllib.parse.urlparse(url if "//" in url else "https://" + url)
    workspace = parsed.netloc or url.split("/")[0]
    tail = parsed.path.rstrip("/").split("/")[-1].replace("-", "")
    # The id is the LAST 32 digits: a free match picks them up shifted, because
    # the title holds hexadecimal letters too ("calculus" -> c, a...) and the
    # resulting id does not exist.
    h = tail[-32:].lower()
    if not re.fullmatch(r"[0-9a-f]{32}", h):
        raise SystemExit(f"No 32-digit Notion id at the end of the URL: {url}")
    return workspace, f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def slugify(text: str) -> str:
    text = re.sub(r"[^\w\s-]", "", text.lower())
    return re.sub(r"[\s_]+", "-", text).strip("-") or "page"


def safe_name(text: str) -> str:
    """File name: drop the characters the file system interprets."""
    return re.sub(r"[/\\:*?\"<>|]", "-", text).strip() or "untitled"


# ------------------------------------------------------------------------ rich text

def rich(segments) -> str:
    """Notion rich text -> inline Markdown.

    A segment is [text] or [text, annotations]: without the length check, a bare
    segment breaks the conversion halfway through a page.
    """
    if not segments:
        return ""
    out = []
    for seg in segments:
        if not isinstance(seg, list) or not seg:
            continue
        text = seg[0] if isinstance(seg[0], str) else ""
        notes = seg[1] if len(seg) > 1 and isinstance(seg[1], list) else []
        link = None
        for note in notes:
            if not isinstance(note, list) or not note:
                continue
            kind = note[0]
            if kind == "e":                       # inline equation
                text = f"${note[1]}$" if len(note) > 1 else text
            elif kind == "c":
                text = f"`{text}`"
            elif kind == "b":
                text = f"**{text}**"
            elif kind == "i":
                text = f"*{text}*"
            elif kind == "s":
                text = f"~~{text}~~"
            elif kind == "a" and len(note) > 1:
                link = note[1]
        if link:
            text = f"[{text}]({link})"
        out.append(text)
    return "".join(out)


def title_of(block: dict) -> str:
    return rich(block.get("properties", {}).get("title", []))


# ------------------------------------------------------------------------- render

class Renderer:
    """Converts the blocks of a page to Markdown.

    Keeps track of what it could not convert: an unexpected block type must be
    shouted about at the end of the run, not vanish silently from the notes.
    """

    def __init__(self, workspace, blocks, images_dir, files_dir, slug, offline=False):
        self.workspace = workspace
        self.blocks = blocks
        self.images_dir = images_dir
        self.files_dir = files_dir
        self.slug = slug
        self.offline = offline
        self.unknown: set[str] = set()
        self.assets: list[Path] = []
        self.n_img = 0
        self.n_file = 0

    def children(self, block: dict) -> list[dict]:
        out = []
        for cid in block.get("content", []) or []:
            rec = self.blocks.get(cid)
            if rec:
                out.append(unwrap(rec))
        return out

    def render(self, block: dict, depth: int = 0, level: int = 2) -> list[str]:
        """One block -> lines of Markdown. depth = list nesting."""
        kind = block.get("type")
        pad = "  " * depth
        text = title_of(block)
        kids = self.children(block)

        if kind in IGNORED:
            return []

        if kind in ("text", "quote"):
            if not text and not kids:
                return []
            prefix = "> " if kind == "quote" else ""
            lines = [f"{pad}{prefix}{text}"] if text else []
            return lines + self.render_all(kids, depth, level)

        if kind in ("header", "sub_header", "sub_sub_header"):
            depth_map = {"header": level, "sub_header": level + 1, "sub_sub_header": level + 2}
            hashes = "#" * min(depth_map[kind], 6)
            return [f"{hashes} {text}"] + self.render_all(kids, depth, level)

        if kind in ("bulleted_list", "numbered_list", "to_do"):
            marker = {"bulleted_list": "-", "numbered_list": "1.", "to_do": "- [ ]"}[kind]
            if kind == "to_do" and block.get("properties", {}).get("checked"):
                marker = "- [x]"
            return [f"{pad}{marker} {text}"] + self.render_all(kids, depth + 1, level)

        if kind == "toggle":
            # <details> is the only way to keep the toggle collapsible in Obsidian
            inner = self.render_all(kids, 0, level)
            return ["<details>", f"<summary>{text}</summary>", ""] + inner + ["", "</details>"]

        if kind == "callout":
            icon = (block.get("format") or {}).get("page_icon", "")
            body = [f"> {icon} {text}".rstrip()] if text else ["> "]
            body += [f"> {line}" for line in self.render_all(kids, 0, level)]
            return body

        if kind == "code":
            lang = rich(block.get("properties", {}).get("language", [])) or ""
            return [f"```{lang.lower()}", text, "```"]

        if kind == "equation":
            return ["$$", text, "$$"]

        if kind == "divider":
            return ["---"]

        if kind in ("column_list", "column"):
            # Markdown has no columns: they are flattened into a sequence, in
            # the order they have on the page.
            return self.render_all(kids, depth, level)

        if kind == "image":
            return self.image(block)

        if kind in ("file", "pdf", "video", "audio"):
            return self.attachment(block, kind)

        if kind in ("bookmark", "embed"):
            link = rich(block.get("properties", {}).get("link", []))
            label = text or link
            return [f"- [{label}]({link})"] if link else []

        if kind == "page":
            return []                             # handled by the exporter, not here

        self.unknown.add(kind or "?")
        # The content stays readable: the marker only says the shape was lost.
        head = [f"<!-- notion: block '{kind}' rendered as text -->"]
        return head + ([text] if text else []) + self.render_all(kids, depth, level)

    def render_all(self, blocks: list[dict], depth: int, level: int) -> list[str]:
        out = []
        for block in blocks:
            lines = self.render(block, depth, level)
            if lines:
                out.extend(lines)
                out.append("")
        return [ln for ln in out[:-1]] if out else []

    def image(self, block: dict) -> list[str]:
        source = rich(block.get("properties", {}).get("source", []))
        if not source:
            return []
        self.n_img += 1
        ext = Path(urllib.parse.urlparse(source).path).suffix.lower() or ".png"
        if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
            ext = ".png"
        name = f"{self.slug}-img-{self.n_img:02d}{ext}"
        dest = self.images_dir / name
        caption = rich(block.get("properties", {}).get("caption", []))
        if not self.offline:
            self.images_dir.mkdir(parents=True, exist_ok=True)
            if download(proxy_url(self.workspace, source, block["id"]), dest):
                self.assets.append(dest)
        return [f"![{caption or name}](images/{name})"]

    def attachment(self, block: dict, kind: str) -> list[str]:
        source = rich(block.get("properties", {}).get("source", []))
        if not source:
            return []
        self.n_file += 1
        original = urllib.parse.unquote(Path(urllib.parse.urlparse(source).path).name)
        name = safe_name(original) or f"{self.slug}-file-{self.n_file:02d}"
        dest = self.files_dir / name
        if not self.offline:
            self.files_dir.mkdir(parents=True, exist_ok=True)
            url = proxy_url(self.workspace, source, block["id"], kind="signed")
            if download(url, dest):
                self.assets.append(dest)
        return [f"- attachment: [{name}](files/{name})"]


# ------------------------------------------------------------------------- output

FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def body_hash(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:HASH_LEN]


def was_edited(path: Path) -> bool:
    """True if the file on disk no longer matches the hash in its frontmatter.

    The case to avoid: you export, add to the notes by hand, export again for a
    fix and eat the work done.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    match = FRONT.match(text)
    if not match:
        return True                               # not our file: leave it alone
    found = re.search(r"content_hash:\s*(\w+)", match.group(1))
    if not found:
        return True
    return found.group(1) != body_hash(text[match.end():])


def write_page(path: Path, body: str, meta: dict, force: bool) -> str:
    if path.exists() and not force and was_edited(path):
        return "skipped (edited by hand)"
    front = ["---"]
    for key, value in {**meta, "content_hash": body_hash(body)}.items():
        front.append(f"{key}: {value}")
    front.append("---\n")
    path.write_text("\n".join(front) + body, encoding="utf-8")
    return "written"


# ------------------------------------------------------------------------ export

TRANSPARENT = {"column_list", "column"}   # layout containers, not meaning


def walk_items(blocks: dict, page: dict) -> list[tuple[dict, str]]:
    """First-level children, with columns made transparent.

    On an index page the chapters almost always sit inside a column_list:
    stopping at the direct children means finding zero chapters without noticing.
    Each entry carries the last heading seen ("Notes", "Homework"), a hint of
    what the chapter is for.
    """
    out: list[tuple[dict, str]] = []

    def descend(block: dict, section: str) -> str:
        for cid in block.get("content", []) or []:
            rec = blocks.get(cid)
            if not rec:
                continue
            child = unwrap(rec)
            kind = child.get("type")
            if kind in TRANSPARENT:
                section = descend(child, section)
                continue
            if kind in ("header", "sub_header", "sub_sub_header"):
                section = title_of(child)
            out.append((child, section))
        return section

    descend(page, "")
    return out


def page_children(blocks: dict, page: dict) -> list[dict]:
    return [b for b, _ in walk_items(blocks, page) if b.get("type") == "page"]


def build_page(workspace, page_id, dest, slug, level, offline=False, skip_pages=False):
    """Markdown of a page, with deeper subpages inline.

    The direct children of the exported page become files (one chapter each);
    everything deeper goes inline as a subsection, because on its own it does
    not stand up.
    """
    blocks = fetch_page(workspace, page_id) if not offline else offline
    page = unwrap(blocks[page_id])
    renderer = Renderer(workspace, blocks, dest / "images", dest / "files", slug, offline=bool(offline))
    lines, unknown = [], set()

    for child, _ in walk_items(blocks, page):
        if child.get("type") == "page":
            if skip_pages:
                continue          # chapters are files of their own: here they would be a duplicate
            sub_title = title_of(child)
            lines += ["", f"{'#' * min(level, 6)} {sub_title}", ""]
            if not offline:
                sub_body, sub_unknown, sub_assets = build_page(
                    workspace, child["id"], dest, slug, level + 1)
                lines.append(sub_body)
                unknown |= sub_unknown
                renderer.assets += sub_assets
            continue
        rendered = renderer.render(child, 0, level)
        if rendered:
            lines += rendered + [""]

    return "\n".join(lines).strip() + "\n", unknown | renderer.unknown, renderer.assets


def export(url: str, dest: Path, force: bool) -> None:
    workspace, root_id = page_id_from_url(url)
    blocks = fetch_page(workspace, root_id)
    root = unwrap(blocks[root_id])
    root_title = title_of(root) or "Notion page"
    items = walk_items(blocks, root)
    chapters = [(b, sec) for b, sec in items if b.get("type") == "page"]

    dest.mkdir(parents=True, exist_ok=True)
    today = time.strftime("%Y-%m-%d")
    unknown: set[str] = set()

    own = [b for b, _ in items if b.get("type") not in IGNORED | {"page"}]
    if own:
        body, unk, _ = build_page(workspace, root_id, dest, slugify(root_title), 2,
                                  skip_pages=True)
        unknown |= unk
        path = dest / f"{safe_name(root_title)}.md"
        print(f"{path.name}: {write_page(path, f'# {root_title}\n\n' + body, {'notion_url': url, 'notion_id': root_id, 'exported': today}, force)}")

    for index, (chapter, section) in enumerate(chapters, start=1):
        title = title_of(chapter) or f"Page {index}"
        slug = slugify(title)
        print(f"[{index:02d}/{len(chapters)}] {title}")
        body, unk, _ = build_page(workspace, chapter["id"], dest, slug, 2)
        unknown |= unk
        path = dest / f"{index:02d} - {safe_name(title)}.md"
        meta = {
            "notion_url": f"https://{workspace}/{chapter['id'].replace('-', '')}",
            "notion_id": chapter["id"],
            "notion_parent": root_title,
            "notion_section": section,
            "order": index,
            "exported": today,
        }
        print(f"  -> {path.name}: {write_page(path, f'# {title}\n\n' + body, meta, force)}")

    if unknown:
        print("\nUnexpected blocks, rendered as text with a marker "
              f"<!-- notion: ... -->: {', '.join(sorted(unknown))}")
    files = dest / "files"
    if files.exists():
        extra = [f.name for f in files.iterdir() if f.suffix.lower() != ".pdf"]
        pdfs = [f.name for f in files.iterdir() if f.suffix.lower() == ".pdf"]
        if pdfs:
            print(f"\nAttached PDFs to convert with pdf-to-md: {', '.join(pdfs)}")
        if extra:
            print(f"Attachments left as they are: {', '.join(extra)}")


def print_tree(url: str) -> None:
    workspace, root_id = page_id_from_url(url)
    blocks = fetch_page(workspace, root_id)
    root = unwrap(blocks[root_id])
    print(f"{title_of(root)}  [{root_id}]")
    index, seen = 0, None
    for block, section in walk_items(blocks, root):
        kind = block.get("type")
        if kind not in ("page", "file", "pdf"):
            continue
        if section != seen:
            seen = section
            print(f"\n  [{section or 'no section'}]")
        if kind == "page":
            index += 1
            print(f"    {index:02d} - {title_of(block)}")
        else:
            source = rich(block.get("properties", {}).get("source", []))
            name = urllib.parse.unquote(Path(urllib.parse.urlparse(source).path).name)
            print(f"    attachment: {name}")


# --------------------------------------------------------------------- self-check

def self_check() -> None:
    """Offline check of the conversion: no network, no real page."""
    def block(bid, type_, title=None, content=None, **extra):
        props = {"title": title} if title else {}
        return {"value": {"value": {"id": bid, "type": type_, "properties": props,
                                    "content": content or [], **extra}}}

    blocks = {
        "root": block("root", "page", [["Course"]], ["h", "eq", "li", "tg", "zz", "img"]),
        "h": block("h", "sub_header", [["Heading"]]),
        "eq": block("eq", "equation", [["x^2"]]),
        "li": block("li", "bulleted_list", [["item ", ["b"]], ["strong", [["b"]]]]),
        "tg": block("tg", "toggle", [["Open"]], ["in"]),
        "in": block("in", "text", [["inside"]]),
        "zz": block("zz", "total_mystery", [["surviving text"]]),
        "img": block("img", "image"),
    }
    body, unknown, _ = build_page("x.notion.site", "root", Path("/tmp"), "course", 2, offline=blocks)

    assert "## Heading" in body, body
    assert "$$\nx^2\n$$" in body, body
    assert "<details>" in body and "inside" in body, body
    assert "total_mystery" in unknown, unknown
    assert "surviving text" in body, "an unknown block must not make the text vanish"
    assert "<!-- notion: block 'total_mystery' rendered as text -->" in body, \
        "an unknown block must leave a marker"
    # A segment without annotations must not break the line
    assert "item " in body, body

    blocks["root"]["value"]["value"]["content"].append("sub")
    blocks["sub"] = block("sub", "page", [["Chapter"]], ["subtxt"])
    blocks["subtxt"] = block("subtxt", "text", [["chapter content"]])
    root_only, _, _ = build_page("x.notion.site", "root", Path("/tmp"), "course", 2,
                                 offline=blocks, skip_pages=True)
    assert "Chapter" not in root_only, "the root page must not swallow the chapters"

    # Protection from rewrites: a file touched by hand is not overwritten
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "p.md"
        assert write_page(path, "body\n", {"notion_id": "1"}, force=False) == "written"
        assert write_page(path, "new body\n", {"notion_id": "1"}, force=False) == "written"
        path.write_text(path.read_text(encoding="utf-8") + "\nmy note\n", encoding="utf-8")
        assert write_page(path, "new body\n", {"notion_id": "1"}, force=False).startswith("skipped")
        assert "my note" in path.read_text(encoding="utf-8")
        assert write_page(path, "new body\n", {"notion_id": "1"}, force=True) == "written"

        # A file exported with the old Italian keys is protected the same way
        old = Path(tmp) / "old.md"
        kept = "# Chapter\n\nold body\n"
        old.write_text("---\nnotion_id: 1\nnotion_sezione: Appunti\nordine: 1\n"
                       f"esportato: 2025-01-01\ncontent_hash: {body_hash(kept)}\n---\n{kept}",
                       encoding="utf-8")
        assert not was_edited(old)
        old.write_text(old.read_text(encoding="utf-8") + "\nmy note\n", encoding="utf-8")
        assert write_page(old, "new body\n", {"notion_id": "1"}, force=False).startswith("skipped")
        assert "my note" in old.read_text(encoding="utf-8")

    # The id comes from the URL
    ws, pid = page_id_from_url("https://someone.notion.site/Calculus-0123456789abcdef0123456789abcdef")
    assert (ws, pid) == ("someone.notion.site", "01234567-89ab-cdef-0123-456789abcdef"), (ws, pid)

    print("self-check ok")


def main() -> None:
    parser = argparse.ArgumentParser(description="Public Notion -> Markdown")
    parser.add_argument("url", nargs="?", help="URL of the public Notion page")
    parser.add_argument("--dest", help="destination folder")
    parser.add_argument("--tree", action="store_true", help="show the tree and write nothing")
    parser.add_argument("--force", action="store_true", help="overwrite hand-edited files too")
    parser.add_argument("--self-check", action="store_true", help="internal check, offline")
    args = parser.parse_args()

    if args.self_check:
        return self_check()
    if not args.url:
        parser.error("the URL of the Notion page is required")
    if args.tree:
        return print_tree(args.url)
    if not args.dest:
        parser.error("--dest is required: there is no default path, the files would end up elsewhere")
    export(args.url, Path(args.dest).expanduser(), args.force)


if __name__ == "__main__":
    main()
