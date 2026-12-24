#!/usr/bin/env python3
"""run-subagent runner: starts the headless CLI and returns the result as soon as the end event arrives.

Usage (from the bash entry point): runner.py <claude|codex|agy> <model> <effort> <prompt>
Empty model/effort = the CLI's own default. stdout: the final message only. stderr: the log path.
No global timeout: the worker runs as long as it works. At the end event the process group
(CLI + child MCP servers) is terminated, because some MCP servers never exit on their own.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from config_server import CLIS, config_path, read_config

EXIT_GRACE = 2      # seconds the CLI has to exit on its own after the end event
TERM_GRACE = 3      # seconds between SIGTERM and SIGKILL to the group
TAIL_LINES = 20
# A worker command on a terminal (agy gives its tools a pty that is never closed) that uses no CPU for IDLE s
# is almost certainly waiting for input: its group is terminated, so the command fails and the worker goes on.
IDLE = float(os.environ.get("RUN_SUBAGENT_IDLE", 180))
POLL = float(os.environ.get("RUN_SUBAGENT_POLL", 15))


def build_argv(cli, model, effort, prompt, out_file):
    """Command line of the headless CLI; an empty model or effort adds no flag."""
    if cli == "claude":
        return ["claude", "-p", "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions",
                *(["--model", model] if model else []), *(["--effort", effort] if effort else []), prompt]
    if cli == "codex":
        return ["codex", "exec", "--json", "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check",
                *(["-m", model] if model else []),
                *(["-c", f'model_reasoning_effort="{effort}"'] if effort else []), "-o", out_file, prompt]
    # agy: the effort is part of the model name; -e forces it separately. The prompt must be attached to -p.
    return ["agy", "--dangerously-skip-permissions", "--output-format", "stream-json",
            *(["--model", model] if model else []), *(["--effort", effort] if effort else []), f"-p={prompt}"]


def end_event(cli, ev):
    """(message, ok) if `ev` closes the turn, otherwise None."""
    if not isinstance(ev, dict):
        return None
    if cli == "claude" and ev.get("type") == "result":
        return str(ev.get("result") or ""), not ev.get("is_error")
    if cli == "agy" and ev.get("event") == "result":
        r = ev.get("result") or {}
        return str(r.get("response") or ""), r.get("status") == "SUCCESS"
    if cli == "codex" and ev.get("type") == "turn.completed":
        return "", True
    if cli == "codex" and ev.get("type") == "turn.failed":
        return str((ev.get("error") or {}).get("message") or "turn.failed"), False
    return None


def codex_agent_message(ev):
    item = ev.get("item") if isinstance(ev, dict) else None
    if ev.get("type") == "item.completed" and isinstance(item, dict) and item.get("type") == "agent_message":
        return str(item.get("text") or "")
    return None


# macOS answers EPERM, not ESRCH, when only zombies are left in the group (leader gone, not reaped yet).
GONE = (ProcessLookupError, PermissionError)


def group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except GONE:
        return False


def kill_group(proc):
    """SIGTERM to the group, after TERM_GRACE s SIGKILL to the survivors. The leader is reaped (no zombie)."""
    pgid = proc.pid
    if group_alive(pgid):
        try:
            os.killpg(pgid, signal.SIGTERM)
        except GONE:
            pass
        deadline = time.monotonic() + TERM_GRACE
        while time.monotonic() < deadline:
            proc.poll()
            if not group_alive(pgid):
                break
            time.sleep(0.05)
        proc.poll()
        if group_alive(pgid):
            try:
                os.killpg(pgid, signal.SIGKILL)
            except GONE:
                pass
    try:
        proc.wait(timeout=TERM_GRACE)
    except subprocess.TimeoutExpired:
        pass


def cpu_seconds(t):
    """`ps -o time` ("1:02:03.45", "12:34.56", on Linux "1-02:03:04") in seconds."""
    days, _, clock = t.rpartition("-")
    tot = 0.0
    for part in clock.split(":"):
        tot = tot * 60 + float(part)
    return int(days or 0) * 86400 + tot


def tool_groups(ps_out, root):
    """{pgid: cpu} of the descendant groups of `root` with a terminal: the tool commands, not the MCP servers."""
    rows = [r.split(None, 4) for r in ps_out.splitlines() if r.strip()]
    children = {}
    for pid, ppid, pgid, tty, t in rows:
        children.setdefault(int(ppid), []).append((int(pid), int(pgid), tty, t))
    groups, todo = {}, [root]
    while todo:
        for pid, pgid, tty, t in children.get(todo.pop(), []):
            todo.append(pid)
            if tty not in ("?", "??") and pgid != root:  # no terminal: "??" macOS, "?" Linux
                groups[pgid] = groups.get(pgid, 0.0) + cpu_seconds(t)
    return groups


def watchdog(proc, ended, logf):
    last = {}  # pgid -> (cpu, idle since)
    while not ended.wait(POLL) and proc.poll() is None:
        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,tty=,time="], capture_output=True, text=True).stdout
        now, groups = time.monotonic(), tool_groups(out, proc.pid)
        for pgid, cpu in groups.items():
            prev = last.get(pgid)
            if prev is None or prev[0] != cpu:
                last[pgid] = (cpu, now)
            elif now - prev[1] >= IDLE:
                note = (f"run-subagent: stalled worker command: {IDLE:.0f} s without CPU (waiting for input?), "
                        f"group {pgid} terminated")
                print(note, file=sys.stderr, flush=True)
                logf.write((note + "\n").encode())
                try:
                    os.killpg(pgid, signal.SIGTERM)
                except GONE:
                    pass
                del last[pgid]
        for pgid in set(last) - set(groups):
            del last[pgid]


def tail(path, n=TAIL_LINES):
    try:
        return Path(path).read_text(errors="replace").splitlines()[-n:]
    except OSError:
        return []


def run(cli, model, effort, prompt):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}  # or claude -p thinks it is nested
    env.update(read_config(config_path())[0]["env"])  # an invalid file is already reported by `get`
    env["RUN_SUBAGENT_WORKER"] = "1"  # after `env`: the config can't switch the nesting guard off
    if not shutil.which(cli, path=env.get("PATH")):
        print(f"run-subagent: {cli} is not installed or not in PATH", file=sys.stderr)
        return 127

    log_fd, log = tempfile.mkstemp(prefix="run-subagent")
    os.close(log_fd)
    out_file = tempfile.mkstemp(prefix="run-subagent-out")
    os.close(out_file[0])
    out_file = out_file[1]
    print(f"run-subagent: {cli} in {os.getcwd()} — log: {log}", file=sys.stderr, flush=True)

    state = {"end": None, "agent": None, "raw": []}
    ended = threading.Event()
    logf = open(log, "ab")
    proc = subprocess.Popen(build_argv(cli, model, effort, prompt, out_file), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=logf, env=env, start_new_session=True)

    def reader():
        for raw in proc.stdout:
            logf.write(raw)
            logf.flush()
            try:
                ev = json.loads(raw)
            except ValueError:
                state["raw"].append(raw.decode(errors="replace"))
                continue
            if cli == "codex" and codex_agent_message(ev) is not None:
                state["agent"] = codex_agent_message(ev)
            end = end_event(cli, ev)
            if end and not ended.is_set():
                state["end"] = end
                ended.set()

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    threading.Thread(target=watchdog, args=(proc, ended, logf), daemon=True).start()

    def on_signal(signum, _frame):
        kill_group(proc)
        sys.exit(128 + signum)

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    while proc.poll() is None and not ended.wait(0.1):
        pass
    if ended.is_set():
        try:
            proc.wait(timeout=EXIT_GRACE)
        except subprocess.TimeoutExpired:
            pass
    else:
        t.join(1)  # the CLI exited: give the reader time to drain the pipe
    kill_group(proc)  # even if the CLI exited on its own: no child MCP server is left orphaned
    t.join(1)
    logf.close()

    codex_file = ""
    if cli == "codex":
        codex_file = Path(out_file).read_text(errors="replace") if Path(out_file).exists() else ""
    Path(out_file).unlink(missing_ok=True)

    if state["end"]:
        message, ok = state["end"]
        message = message or codex_file or state["agent"] or ""
        status = 0 if ok else 1
    else:
        message = codex_file or state["agent"] or "".join(state["raw"])
        status = proc.returncode if proc.returncode is not None else 1
    if message:
        sys.stdout.write(message if message.endswith("\n") else message + "\n")
        sys.stdout.flush()
    if status != 0:
        print(f"run-subagent: {cli} exited with code {status}. Last lines of the log:", file=sys.stderr)
        print("\n".join(tail(log)), file=sys.stderr)
    return status


def main(argv):
    if len(argv) != 4 or argv[0] not in CLIS:
        print(__doc__, file=sys.stderr)
        return 2
    return run(*argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
