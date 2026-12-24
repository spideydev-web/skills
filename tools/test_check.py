"""Run with: python3 tools/test_check.py"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from check import (check_manifests, check_skill, compatibility, private_references,
                   read_patterns, skill_dirs, validate_requirements)

TOOLS = Path(__file__).resolve().parent
UV = {"name": "uv", "check": "uv --version", "guide": "https://docs.astral.sh/uv/"}
BASE = {"environments": ["claude-code", "codex", "antigravity"], "programs": [], "mcp": [],
        "skills": [], "keys": [], "network": False}
MARKETPLACES = (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json")


def doctor():
    return (TOOLS / "doctor.md").read_text(encoding="utf-8")


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_skill(folder, frontmatter="", body=""):
    put(folder / "SKILL.md", f"---\nname: {folder.name}\ndescription: A demo.\nlicense: MIT\n"
                             f"{frontmatter}---\n\n# Demo\n\nIntro.\n\n{body}## Steps\n\nDo it.\n")
    put(folder / "LICENSE", "MIT\n")
    put(folder / "requirements.json", json.dumps(BASE))


def make_manifests(root):
    put(root / MARKETPLACES[0], json.dumps(
        {"name": "spideydev-skills", "plugins": [{"name": "p", "source": "./plugins/p"}]}))
    put(root / MARKETPLACES[1], json.dumps(
        {"name": "spideydev-skills",
         "plugins": [{"name": "p", "source": {"source": "local", "path": "./plugins/p"}}]}))
    for kind in (".claude-plugin", ".codex-plugin"):
        put(root / "plugins/p" / kind / "plugin.json", json.dumps({"name": "p"}))


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_compatibility():
    assert compatibility(BASE) == "Works in Claude Code, Codex, Antigravity."
    full = {**BASE, "platforms": ["macos", "linux"], "network": True,
            "programs": [UV, {**UV, "name": "ffmpeg", "optional": True}]}
    assert compatibility(full) == ("Works in Claude Code, Codex, Antigravity. Systems: macOS, Linux. "
                                   "Needs: uv. Optional: ffmpeg. Uses the network.")


def test_validate_requirements():
    assert validate_requirements(BASE) == []
    for bad in ({**BASE, "extra": 1}, {**BASE, "environments": ["vscode"]}, {**BASE, "environments": []},
                {**BASE, "network": "no"}, {**BASE, "programs": [{"name": "uv", "check": "uv --version"}]},
                {**BASE, "programs": [{**UV, "guide": "http://x"}]}, {**BASE, "keys": [{"variable": "X"}]}):
        assert validate_requirements(bad), bad


def test_check_skill_detects_drift():
    with tempfile.TemporaryDirectory() as tmp:
        skill = Path(tmp) / "skills" / "demo"
        line = f"compatibility: {json.dumps(compatibility(BASE))}\n"
        make_skill(skill, line, doctor() + "\n")
        assert skill_dirs(Path(tmp)) == [skill]
        assert check_skill(skill, doctor()) == []
        good = (skill / "SKILL.md").read_text(encoding="utf-8")
        for old, new in ((line, 'compatibility: "Works anywhere."\n'),
                         ("Use no network", "Use the network"),
                         (doctor(), ""),
                         ("license: MIT\n", ""),
                         ("name: demo\n", "name: other\n")):
            assert old in good, old
            put(skill / "SKILL.md", good.replace(old, new))
            assert check_skill(skill, doctor()), old
        put(skill / "SKILL.md", good)
        (skill / "LICENSE").unlink()
        assert check_skill(skill, doctor())


def test_write_is_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("check.py", "doctor.md"):
            put(root / "tools" / name, (TOOLS / name).read_text(encoding="utf-8"))
        make_manifests(root)
        skill = root / "plugins/p/skills/demo"
        make_skill(skill)
        git(root, "init", "-q")

        def run(*args):
            return subprocess.run([sys.executable, "-B", str(root / "tools/check.py"), *args],
                                  capture_output=True, text=True)

        assert run().returncode == 1
        first = run("--write")
        assert first.returncode == 0, first.stdout + first.stderr
        written = (skill / "SKILL.md").read_bytes()
        assert written.index(b"Intro.") < written.index(b"<!-- doctor:start -->") < written.index(b"## Steps")
        assert run("--write").returncode == 0
        assert (skill / "SKILL.md").read_bytes() == written
        assert run().returncode == 0


def test_private_references():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        put(Path(tmp) / "private.txt", "\\bAcme\\b\n\nacme-tools\n")
        git(Path(tmp), "init", "-q", "repo")
        put(root / "a.md", "Ask Acme.\nSee /Users/me.\nRun ~/.agents/skills/x.\nQuesto è tutto.\nUse acme-tools.\n")
        put(root / "b.md", "Acmeology is a word.\n")
        put(root / "tools/check.py", "Acme\n")
        git(root, "add", "-A")
        put(root / "untracked.md", "Ask Acme.\n")
        put(root / ".gitignore", "ignored.md\n")
        put(root / "ignored.md", "Ask Acme.\n")
        found = private_references(root, read_patterns(Path(tmp) / "private.txt"))
        for where in ("a.md:1", "a.md:2", "a.md:3", "a.md:4", "a.md:5", "untracked.md:1"):
            assert any(where in problem for problem in found), (where, found)
        assert not any(name in problem for problem in found
                       for name in ("b.md", "check.py", "ignored.md")), found
        assert not any("a.md:1:" in problem for problem in private_references(root))


def test_manifests():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        make_manifests(root)
        assert check_manifests(root) == []

        put(root / MARKETPLACES[1], json.dumps({"name": "spideydev-skills", "plugins": []}))
        assert check_manifests(root)

        make_manifests(root)
        put(root / "plugins/p/.codex-plugin/plugin.json", json.dumps({"name": "p", "version": "1.0.0"}))
        assert check_manifests(root)

        make_manifests(root)
        shutil.rmtree(root / "plugins/p")
        assert check_manifests(root)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
