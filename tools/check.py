#!/usr/bin/env python3
"""Check the repo: every skill, the two marketplaces and private leftovers.

python3 tools/check.py          one problem per line, exit 1 if there is any
python3 tools/check.py --write  first regenerate `compatibility` and the doctor block
python3 tools/check.py --private FILE  also look for the regular expressions in FILE, one per line
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ENVIRONMENTS = {"claude-code": "Claude Code", "codex": "Codex", "antigravity": "Antigravity",
                "claude-app": "Claude app", "chatgpt-app": "ChatGPT app"}
PLATFORMS = {"macos": "macOS", "linux": "Linux", "windows": "Windows"}
NEEDS = ("programs", "mcp", "skills")
KEYS = {"environments", "platforms", "programs", "mcp", "skills", "keys", "network"}

MARKETPLACE = "spideydev-skills"
CLAUDE_MARKETPLACE = ".claude-plugin/marketplace.json"
CODEX_MARKETPLACE = ".agents/plugins/marketplace.json"

BLOCK = re.compile(r"^<!-- doctor:start -->$.*?^<!-- doctor:end -->$", re.M | re.S)
FRONTMATTER = re.compile(r"\A---\n(.*?\n)---\n", re.S)

# These two files spell the patterns out.
SCAN_EXCLUDED = {"tools/check.py", "tools/test_check.py"}
# Generic leftovers only: names that are private themselves stay outside the repo (--private).
LEFTOVERS = (
    re.compile(r"/Users/|~/\.agents/skills"),
    # Italian left untranslated.
    re.compile(r"\b(?:della|delle|degli|nella|che|perché|quando|questo|questa|sono|è)\b", re.I),
)


def skill_dirs(root: Path) -> list[Path]:
    found = [*root.glob("skills/*"), *root.glob("plugins/*/skills/*")]
    return sorted(p for p in found if p.is_dir() and not p.name.startswith((".", "_")))


def validate_requirements(data: dict) -> list[str]:
    if not isinstance(data, dict):
        return ["not a JSON object"]
    problems = [f"unknown key: {key}" for key in sorted(set(data) - KEYS)]
    problems += [f"missing key: {key}" for key in sorted(KEYS - {"platforms"} - set(data))]
    for key, allowed in (("environments", ENVIRONMENTS), ("platforms", PLATFORMS)):
        values = data.get(key)
        if key in data and not (isinstance(values, list) and values
                                and all(isinstance(v, str) and v in allowed for v in values)):
            problems.append(f"{key}: a non-empty list out of {', '.join(allowed)}")
    for key in (*NEEDS, "keys"):
        items = data.get(key, [])
        if not isinstance(items, list):
            problems.append(f"{key}: not a list")
            continue
        required = ("variable", "get", "file") if key == "keys" else ("name", "check", "guide")
        extra = () if key == "keys" else ("optional", "note")
        link = "get" if key == "keys" else "guide"
        for item in items:
            if not (isinstance(item, dict) and set(required) <= set(item) <= {*required, *extra}
                    and all(isinstance(item[f], str) and item[f] for f in required)
                    and item[link].startswith("https://")
                    and isinstance(item.get("optional", False), bool)
                    and isinstance(item.get("note", ""), str)):
                problems.append(f"{key}: needs {', '.join(required)} ({link} over https), got {item}")
    if "network" in data and not isinstance(data["network"], bool):
        problems.append("network: not true or false")
    return problems


def compatibility(data: dict) -> str:
    items = [item for key in (*NEEDS, "keys") for item in data[key]]
    needs, optional = ([i.get("name") or i["variable"] for i in items if i.get("optional", False) is flag]
                       for flag in (False, True))
    text = f"Works in {', '.join(ENVIRONMENTS[e] for e in data['environments'])}."
    if "platforms" in data:
        text += f" Systems: {', '.join(PLATFORMS[p] for p in data['platforms'])}."
    if needs:
        text += f" Needs: {', '.join(needs)}."
    if optional:
        text += f" Optional: {', '.join(optional)}."
    if data["network"]:
        text += " Uses the network."
    return text


def read_requirements(skill: Path) -> tuple[dict | None, list[str]]:
    try:
        data = json.loads((skill / "requirements.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return None, [f"requirements.json: {error}"]
    problems = [f"requirements.json: {p}" for p in validate_requirements(data)]
    return (None if problems else data), problems


def compatibility_line(data: dict) -> str:
    return f"compatibility: {json.dumps(compatibility(data), ensure_ascii=False)}"


def check_skill(skill: Path, doctor: str) -> list[str]:
    try:
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
    except OSError:
        return [f"{skill}: no SKILL.md"]
    data, problems = read_requirements(skill)
    if not (skill / "LICENSE").is_file():
        problems.append("no LICENSE")
    head = FRONTMATTER.match(text)
    lines = head[1].splitlines() if head else []
    fields = {key: value.strip() for key, sep, value in (line.partition(":") for line in lines) if sep}
    if not head:
        problems.append("SKILL.md: no frontmatter")
    else:
        if fields.get("name", "").strip("\"'") != skill.name:
            problems.append(f"SKILL.md: name is not {skill.name}")
        if fields.get("license") != "MIT":
            problems.append("SKILL.md: no `license: MIT`")
        if data and compatibility_line(data) not in lines:
            problems.append("SKILL.md: compatibility is out of date (run tools/check.py --write)")
    if BLOCK.findall(text) != [doctor.strip()]:
        problems.append("SKILL.md: doctor block is missing or changed (run tools/check.py --write)")
    return [f"{skill}: {p}" for p in problems]


def after_introduction(text: str, start: int) -> int | None:
    """Offset of the first heading after the `#` title (or the end); None without a title."""
    fenced = titled = False
    offset = start
    for line in text[start:].splitlines(keepends=True):
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and titled and re.match(r"#{1,6} ", line):
            return offset
        elif not fenced and line.startswith("# "):
            titled = True
        offset += len(line)
    return offset if titled else None


def write_skill(skill: Path, doctor: str) -> None:
    """Regenerate what can be generated; whatever can't is left for check_skill to report."""
    path = skill / "SKILL.md"
    if not path.is_file():
        return
    old = text = path.read_text(encoding="utf-8")
    data, _ = read_requirements(skill)
    head = FRONTMATTER.match(text)
    if head and data:
        line = compatibility_line(data) + "\n"
        # A previous value may continue on indented lines.
        front, count = re.subn(r"^compatibility:.*\n(?:[ \t]+.*\n)*", lambda _: line, head[1], flags=re.M)
        text = text[:head.start(1)] + (front if count else front + line) + text[head.end(1):]
    block = doctor.strip()
    if BLOCK.search(text):
        text = BLOCK.sub(lambda _: block, text)
    elif "<!-- doctor:" not in text:
        head = FRONTMATTER.match(text)
        at = after_introduction(text, head.end() if head else 0)
        if at is not None:
            text = "\n\n".join(filter(None, (text[:at].rstrip(), block, text[at:].lstrip()))).rstrip() + "\n"
    if text != old:
        path.write_text(text, encoding="utf-8")


def check_manifests(root: Path) -> list[str]:
    problems = []

    def load(relative):
        try:
            text = (root / relative).read_text(encoding="utf-8")
            if '"version"' in text:
                problems.append(f"{relative}: no version numbers in manifests")
            return json.loads(text)
        except (OSError, ValueError) as error:
            problems.append(f"{relative}: {error}")
            return {}

    listed = {}
    for relative in (CLAUDE_MARKETPLACE, CODEX_MARKETPLACE):
        data = load(relative)
        if data.get("name") != MARKETPLACE:
            problems.append(f"{relative}: name is not {MARKETPLACE}")
        listed[relative] = {plugin["name"]: plugin["source"] for plugin in data.get("plugins", [])}
    claude, codex = listed.values()
    problems += [f"plugin {name}: in only one marketplace" for name in sorted(set(claude) ^ set(codex))]
    sources = [(name, source) for name, source in claude.items()]
    sources += [(name, source["path"]) for name, source in codex.items()]
    for name, source in sorted(set(sources)):
        if not (root / source).is_dir():
            problems.append(f"plugin {name}: no folder {source}")
            continue
        for kind in (".claude-plugin", ".codex-plugin"):
            relative = f"{Path(source).as_posix()}/{kind}/plugin.json"
            if load(relative).get("name") != name:
                problems.append(f"{relative}: name is not {name}")
    return problems


def read_patterns(path: Path) -> list[re.Pattern]:
    patterns = [re.compile(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not patterns:
        raise ValueError(f"{path}: no patterns")
    return patterns


def private_references(root: Path, private=()) -> list[str]:
    # Tracked or not, so a leftover is caught before `git add`.
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "-co", "--exclude-standard"], check=True,
                            capture_output=True, text=True).stdout.split("\0")
    problems = []
    for relative in filter(None, listed):
        path = root / relative
        if relative in SCAN_EXCLUDED or not path.is_file():
            continue
        content = path.read_bytes()
        if b"\0" in content:
            continue
        for number, line in enumerate(content.decode("utf-8", "replace").splitlines(), 1):
            for pattern in (*LEFTOVERS, *private):
                if match := pattern.search(line):
                    problems.append(f"{relative}:{number}: private reference '{match[0]}'")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="regenerate compatibility and the doctor block")
    parser.add_argument("--private", type=Path, metavar="FILE", help="more patterns to look for, one per line")
    args = parser.parse_args()
    private = read_patterns(args.private) if args.private else []
    root = Path(__file__).resolve().parent.parent
    doctor = (root / "tools/doctor.md").read_text(encoding="utf-8")
    skills = skill_dirs(root)
    if args.write:
        for skill in skills:
            write_skill(skill, doctor)
    problems = [p for skill in skills for p in check_skill(skill, doctor)]
    problems += check_manifests(root) + private_references(root, private)
    print("\n".join(problems) if problems else f"ok: {len(skills)} skills")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
