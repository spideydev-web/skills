#!/usr/bin/env python3
"""Self-check of runner.py with fake CLIs (Python scripts in a temporary PATH that emit NDJSON)."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
import runner  # noqa: E402

LINUX = "10 1 10 ? 00:00:01\n11 10 11 ? 00:00:00\n20 10 20 pts/3 1-02:03:04\n"

FAKE = f'''#!{sys.executable}
import json, os, signal, subprocess, sys, time
mode, cli = os.environ["FAKE_MODE"], os.path.basename(sys.argv[0])
state = os.environ["FAKE_STATE"]
def emit(ok=True):
    if cli == "claude":
        ev = {{"type": "result", "subtype": "success", "is_error": not ok, "result": "ok"}}
    elif cli == "agy":
        ev = {{"event": "result", "result": {{"status": "SUCCESS" if ok else "ERROR", "response": "ok\\n"}}}}
    else:
        ev = {{"type": "turn.completed" if ok else "turn.failed", "error": {{"message": "ok"}}}}
        if "-o" in sys.argv:
            open(sys.argv[sys.argv.index("-o") + 1], "w").write("ok")
    print(json.dumps(ev), flush=True)
if mode == "crash":
    print("error log", file=sys.stderr)
    sys.exit(3)
if mode == "error":
    emit(False); sys.exit(0)
if mode == "stdin":  # like agy: the tool runs on a pty that nobody closes or writes to
    import pty
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp("sh", ["sh", "-c", 'test -z "$(cat)"'])
    _, st = os.waitpid(pid, 0)
    print(json.dumps({{"event": "result", "result": {{"status": "SUCCESS", "response": f"sig={{os.WTERMSIG(st) if os.WIFSIGNALED(st) else 0}}"}}}}), flush=True)
    sys.exit(0)
emit()
if mode == "hang":
    child = subprocess.Popen([sys.executable, "-c",
        "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(600)"])
    open(state, "w").write(f"{{os.getpid()}} {{child.pid}}")
    signal.signal(signal.SIGTERM, signal.SIG_IGN)  # worse than any MCP: SIGKILL is needed
    time.sleep(600)
'''


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def launch(mode, cli="claude", *args, bin_dir, env_extra=None):
    env = {k: v for k, v in os.environ.items() if k != "RUN_SUBAGENT_WORKER"}
    env.update(PATH=f"{bin_dir}:{os.environ['PATH']}", FAKE_MODE=mode, FAKE_STATE=f"{bin_dir}/state",
               HOME=str(bin_dir), TMPDIR=str(bin_dir), **(env_extra or {}))  # never the real config
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, str(HERE / "runner.py"), cli, "", "", "hi", *args], env=env,
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=bin_dir, timeout=30)
    return r, time.monotonic() - t0


def with_fakes(fn):
    with tempfile.TemporaryDirectory() as d:
        for cli in runner.CLIS:
            exe = Path(d) / cli
            exe.write_text(FAKE)
            exe.chmod(0o755)
        fn(d)


def test_end_events():
    assert runner.end_event("claude", {"type": "result", "result": "x", "is_error": False}) == ("x", True)
    assert runner.end_event("claude", {"type": "result", "result": "x", "is_error": True}) == ("x", False)
    assert runner.end_event("claude", {"type": "assistant"}) is None
    assert runner.end_event("agy", {"event": "result", "result": {"status": "SUCCESS", "response": "ok\n"}}) == ("ok\n", True)
    assert runner.end_event("agy", {"event": "result", "result": {"status": "ERROR", "response": ""}}) == ("", False)
    assert runner.end_event("codex", {"type": "turn.completed"}) == ("", True)
    assert runner.end_event("codex", {"type": "turn.failed", "error": {"message": "m"}}) == ("m", False)
    assert runner.end_event("codex", {"type": "item.completed"}) is None


def test_hang_after_end():
    def body(d):
        for cli in ("claude", "agy", "codex"):
            r, secs = launch("hang", cli, bin_dir=d)
            assert r.returncode == 0 and r.stdout.strip() == "ok", (cli, r.stdout, r.stderr)
            assert secs < 15, (cli, secs)  # 2 s of grace + 3 s of SIGTERM before SIGKILL, plus a loaded machine
            time.sleep(0.2)
            for pid in map(int, Path(d, "state").read_text().split()):
                assert not alive(pid), (cli, pid)
    with_fakes(body)


def test_exits_alone():
    def body(d):
        for cli in ("claude", "agy", "codex"):
            r, secs = launch("quick", cli, bin_dir=d)
            assert r.returncode == 0 and r.stdout.strip() == "ok" and secs < 4, (cli, r, secs)
    with_fakes(body)


def test_end_with_error():
    def body(d):
        for cli in ("claude", "agy", "codex"):
            r, _ = launch("error", cli, bin_dir=d)
            assert r.returncode == 1 and r.stdout.strip() == "ok", (cli, r)
    with_fakes(body)


def test_crash_without_end():
    def body(d):
        r, _ = launch("crash", bin_dir=d)
        assert r.returncode == 3 and r.stdout == "", r
        assert "exited with code 3" in r.stderr and "error log" in r.stderr, r.stderr
    with_fakes(body)


def test_kill_group_zombie_leader():
    # Group leader gone but not reaped yet: on macOS killpg(pgid, 0) gives EPERM, not ESRCH.
    proc = subprocess.Popen(["true"], start_new_session=True)
    time.sleep(0.3)
    assert runner.group_alive(proc.pid) is False
    runner.kill_group(proc)
    assert proc.returncode == 0


def test_tool_groups():
    ps = "10 1 10 ?? 0:01.00\n11 10 10 ?? 0:00.50\n20 10 20 ttys003 0:00.10\n21 20 20 ttys003 1:00.00\n30 2 30 ttys009 0:00.00\n"
    assert runner.tool_groups(ps, 10) == {20: 60.1}, runner.tool_groups(ps, 10)  # not the worker, MCP or strangers
    assert runner.cpu_seconds("1:02:03.5") == 3723.5


def test_tool_groups_linux():
    # procps: "?" for no terminal (the MCP server is not a tool command), "days-" for long times
    assert runner.tool_groups(LINUX, 10) == {20: 93784.0}, runner.tool_groups(LINUX, 10)


def test_no_default_model():
    assert runner.build_argv("claude", "", "", "hi", "o") == ["claude", "-p", "--output-format", "stream-json",
        "--verbose", "--dangerously-skip-permissions", "hi"]
    assert "-m" not in runner.build_argv("codex", "", "", "hi", "o")
    assert "-c" not in runner.build_argv("codex", "", "", "hi", "o")
    assert "--model" not in runner.build_argv("agy", "", "", "hi", "o")


def test_missing_cli():
    with tempfile.TemporaryDirectory() as d:
        env = {k: v for k, v in os.environ.items() if k != "RUN_SUBAGENT_WORKER"}
        env.update(HOME=d, TMPDIR=d, PATH=f"{d}:/usr/bin:/bin")
        r = subprocess.run([str(HERE / "run-subagent"), "agy", "hi"], env=env, cwd=d,
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        assert r.returncode == 127 and "agy" in r.stderr and "Traceback" not in r.stderr, r
        assert os.listdir(d) == [], os.listdir(d)  # no log left behind


def test_stdin_stall_killed():
    def check(d):
        r, dt = launch("stdin", "agy", bin_dir=d, env_extra={"RUN_SUBAGENT_IDLE": "1", "RUN_SUBAGENT_POLL": "0.3"})
        assert r.returncode == 0 and "sig=15" in r.stdout and "stalled worker command" in r.stderr and dt < 10, (r, dt)
    with_fakes(check)


def test_nested_worker_refused():
    env = dict(os.environ, RUN_SUBAGENT_WORKER="1")
    r = subprocess.run([str(HERE / "run-subagent"), "claude", "hi"], env=env, capture_output=True, text=True)
    assert r.returncode == 2 and "nested" in r.stderr, r


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
    print("all tests pass")
    # The precedence flags > config.json is covered by test_config_server.test_precedence.
