#!/usr/bin/env python3
"""Configuration of run-subagent: the file and the local page to choose model and effort. Stdlib only.

  config_server.py [--no-browser]   start the server on 127.0.0.1 and open the page
  config_server.py get <cli>        print the saved model and effort (two lines, empty if unset)
  config_server.py show             print the config (exit 0 valid, 1 invalid, 2 missing)
  config_server.py init             write an empty config, never over an existing one
"""
from __future__ import annotations

import concurrent.futures
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CLIS = ("claude", "codex", "agy")
CLI_TIMEOUT = 20
IDLE_SECONDS = 15 * 60
MAX_BODY = 64 * 1024
FALLBACK_CLAUDE_EFFORTS = ["low", "medium", "high", "xhigh", "max"]
CLAUDE_ALIASES = ("opus", "sonnet", "haiku", "fable")  # each one is the latest model of its family
HTML_PATH = Path(__file__).with_name("config.html")


class DiscoveryError(Exception):
    """Error with a message that is safe to show the user (never tokens or secrets)."""


# ---------------------------------------------------------------- config

def config_path() -> Path:
    return Path(os.path.expanduser("~")) / ".config" / "run-subagent" / "config.json"


def empty_config() -> dict:
    return {"version": 1, "profiles": {}, "env": {}}


def read_config(path) -> tuple[dict, str | None]:
    """(config, problem). Missing file: the empty config and no problem. Invalid file: the empty config and why."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty_config(), None
    except (OSError, ValueError) as e:
        return empty_config(), f"{path} can't be read ({type(e).__name__})"
    if not isinstance(raw, dict) or raw.get("version") != 1:
        return empty_config(), f'{path}: not a JSON object with "version": 1'
    profiles, env = raw.get("profiles", {}), raw.get("env", {})
    if not (isinstance(profiles, dict) and all(
            cli in CLIS and isinstance(p, dict) and all(isinstance(v, str) for v in p.values())
            for cli, p in profiles.items())):
        return empty_config(), f'{path}: "profiles" must map {", ".join(CLIS)} to model and effort strings'
    if not (isinstance(env, dict) and all(
            name and "=" not in name and isinstance(value, str) and "\0" not in name + value
            for name, value in env.items())):
        return empty_config(), f'{path}: "env" must map variable names to strings'
    return {"version": 1, "profiles": profiles, "env": env}, None


def write_config(path, config: dict) -> None:
    """Atomic write: temporary file in the same folder + rename. Readable by the owner only."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=1, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def validate_update(update, discovered, saved=None):
    """(clean profiles, error). The model is the CLI default (""), a listed one or the one already saved."""
    if not isinstance(update, dict) or not update:
        return None, "invalid body: expected {cli: {model, effort}}"
    clean = {}
    for cli, p in update.items():
        if cli not in CLIS:
            return None, f"unknown CLI: {cli}"
        if not isinstance(p, dict) or not isinstance(p.get("model"), str) or not isinstance(p.get("effort", ""), str):
            return None, f"invalid profile for {cli}"
        model, effort = p["model"], p.get("effort", "")
        if not model:
            if effort:
                return None, "an effort needs a model: the CLI default takes none"
            clean[cli] = {"model": "", "effort": ""}
            continue
        info = discovered.get(cli) or {}
        if info.get("error"):
            return None, f"model list of {cli} not available: {info['error']}"
        found = next((m for m in info.get("models", []) if m["id"] == model), None)
        before = (saved or {}).get(cli, {})
        if found:
            allowed = [""] if cli == "agy" else found["efforts"]
        elif model == before.get("model"):
            allowed = ["", before.get("effort", "")]
        else:
            return None, f"unknown model for {cli}: {model}"
        if effort not in allowed:
            return None, f"effort not allowed for {model}: {effort or '(empty)'}"
        clean[cli] = {"model": model, "effort": effort}
    return clean, None


# ---------------------------------------------------------------- model discovery

def parse_codex(text):
    """`codex debug models` -> only the models with visibility == "list"."""
    models = []
    for m in json.loads(text)["models"]:
        if m.get("visibility") != "list":
            continue
        efforts = [lv["effort"] for lv in m.get("supported_reasoning_levels", [])]
        default = m.get("default_reasoning_level") or (efforts[0] if efforts else "")
        models.append({"id": m["slug"], "name": m.get("display_name") or m["slug"],
                       "efforts": efforts, "default": default})
    return models


def parse_agy(text):
    """`agy models` -> lines `<id>\\t<name>`; a line without a tab (e.g. "Fetching…") is dropped."""
    models = []
    for line in text.splitlines():
        mid, sep, name = line.strip().partition("\t")
        if sep and mid:
            models.append({"id": mid, "name": name.strip() or mid, "efforts": [], "default": ""})
    return models


def parse_claude_efforts(help_text):
    """Levels from `--effort <level> ... (low, medium, ...)` in `claude --help`; None if absent."""
    m = re.search(r"--effort\b[^()]*\(([a-z, ]+)\)", help_text)
    levels = [s.strip() for s in m.group(1).split(",")] if m else []
    return [lv for lv in levels if lv] or None


def run_cli(args):
    try:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=CLI_TIMEOUT)
    except FileNotFoundError:
        raise DiscoveryError(f"{args[0]} not found in PATH") from None
    except subprocess.TimeoutExpired:
        raise DiscoveryError(f"{args[0]} did not answer within {CLI_TIMEOUT} s") from None
    if r.returncode != 0:
        tail = (r.stderr.strip().splitlines() or [""])[-1][:200]
        raise DiscoveryError(f"{args[0]} exited with code {r.returncode} {tail}".strip())
    return r.stdout


def discover_claude():
    """The aliases are fixed; only the effort levels are read from the CLI."""
    note = "aliases always point to the latest model"
    try:
        efforts = parse_claude_efforts(run_cli(["claude", "--help"])) or FALLBACK_CLAUDE_EFFORTS
    except DiscoveryError as e:
        efforts, note = FALLBACK_CLAUDE_EFFORTS, str(e)
    default = "high" if "high" in efforts else efforts[0]
    return {"source": "model aliases", "note": note,
            "models": [{"id": a, "name": a.capitalize(), "efforts": efforts, "default": default}
                       for a in CLAUDE_ALIASES]}


def discover_codex():
    return {"source": "codex debug models", "note": None, "models": parse_codex(run_cli(["codex", "debug", "models"]))}


def discover_agy():
    return {"source": "agy models", "note": "effort included in the model",
            "models": parse_agy(run_cli(["agy", "models"]))}


def _safe(fn):
    try:
        return {"error": None, **fn()}
    except DiscoveryError as e:
        return {"error": str(e), "models": []}
    except Exception as e:  # the raw message could hold sensitive data: the type only
        return {"error": f"unexpected error ({type(e).__name__})", "models": []}


def discover_all():
    fns = {"claude": discover_claude, "codex": discover_codex, "agy": discover_agy}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {cli: pool.submit(_safe, fn) for cli, fn in fns.items()}
        return {cli: f.result() for cli, f in futures.items()}


# ---------------------------------------------------------------- server

class App:
    def __init__(self, token, path, discover=discover_all):
        self.token, self.path, self._discover = token, Path(path), discover
        self.port = None
        self.server = None
        self.last_request = time.monotonic()
        self._cache, self._lock = None, threading.Lock()

    def models(self, refresh=False):
        with self._lock:
            if refresh or self._cache is None:
                self._cache = self._discover()
            return self._cache

    def profiles(self):
        config, problem = read_config(self.path)
        # `env` stays on disk: the page has no use for it.
        profiles = {cli: {"model": "", "effort": "", **config["profiles"].get(cli, {})} for cli in CLIS}
        return {"profiles": profiles, "warning": problem and f"{problem}: fix or delete it before saving"}


CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Handler(BaseHTTPRequestHandler):
    server_version = "run-subagent-config"

    def log_message(self, *args):  # the URL holds the session token: no logging
        pass

    @property
    def app(self):
        return self.server.app

    def _send(self, status, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                     ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"),
                     ("Content-Security-Policy", CSP)):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _guard(self, query):
        """Local Host (against DNS rebinding) and token on every /api/*. True if the request may go on."""
        self.app.last_request = time.monotonic()
        if self.headers.get("Host") not in (f"127.0.0.1:{self.app.port}", f"localhost:{self.app.port}"):
            self._send(403, {"error": "host not allowed"})
            return False
        if self.path.startswith("/api/"):
            given = self.headers.get("X-Token") or (query.get("t") or [""])[0]
            if not hmac.compare_digest(given.encode(), self.app.token.encode()):
                self._send(403, {"error": "missing or wrong token"})
                return False
        return True

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        if not self._guard(query):
            return
        if url.path == "/":
            self._send(200, HTML_PATH.read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/api/models":
            self._send(200, self.app.models(refresh="refresh" in query))
        elif url.path == "/api/profiles":
            self._send(200, self.app.profiles())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        url = urllib.parse.urlsplit(self.path)
        if not self._guard(urllib.parse.parse_qs(url.query)):
            return
        if url.path == "/api/shutdown":
            self._send(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        elif url.path == "/api/profiles":
            self._save_profiles()
        else:
            self._send(404, {"error": "not found"})

    def _save_profiles(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                raise ValueError
            update = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError):
            return self._send(400, {"error": "invalid JSON"})
        config, problem = read_config(self.app.path)
        if problem:  # never overwrite a file we could not read: `env` would be lost
            return self._send(400, {"error": f"{problem}: fix or delete it, then save"})
        clean, error = validate_update(update, self.app.models(), config["profiles"])
        if error:
            return self._send(400, {"error": error})
        write_config(self.app.path, {**config, "profiles": {**config["profiles"], **clean}})
        self._send(200, {"ok": True, **self.app.profiles()})


def serve(open_browser=True, idle_seconds=IDLE_SECONDS, path=None):
    app = App(secrets.token_urlsafe(32), path or config_path())
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)  # free port picked by the system
    server.daemon_threads = True
    server.app, app.server, app.port = app, server, server.server_address[1]
    url = f"http://127.0.0.1:{app.port}/?t={app.token}"

    done = threading.Event()

    def watchdog():
        while not done.wait(5):
            if time.monotonic() - app.last_request > idle_seconds:
                server.shutdown()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    if open_browser:
        webbrowser.open(url)
    print(url, flush=True)
    print("run-subagent config: listening on 127.0.0.1, Ctrl+C or «Close» in the page to stop", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        done.set()
        server.server_close()


def main(argv):
    path = config_path()
    if argv[:1] == ["get"] and len(argv) == 2:
        config, problem = read_config(path)
        if problem:
            print(f"run-subagent: {problem}: ignoring it, each CLI uses its default model", file=sys.stderr)
        p = config["profiles"].get(argv[1], {})
        print(p.get("model", ""))
        print(p.get("effort", ""))
        return 0
    if argv == ["show"]:
        if not path.exists():
            print(f"run-subagent: no config at {path}", file=sys.stderr)
            return 2
        config, problem = read_config(path)
        if problem:
            print(f"run-subagent: {problem}", file=sys.stderr)
            return 1
        print(json.dumps(config, indent=1, ensure_ascii=False))
        return 0
    if argv == ["init"]:
        if path.exists():
            print(f"run-subagent: {path} already exists, left as it is", file=sys.stderr)
            return 1
        write_config(path, empty_config())
        print(path)
        return 0
    if argv in ([], ["--no-browser"]):
        serve(open_browser=not argv)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
