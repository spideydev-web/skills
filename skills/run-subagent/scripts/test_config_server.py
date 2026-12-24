#!/usr/bin/env python3
"""Self-check of config_server.py and of the precedence flags > config.json in run-subagent."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
import config_server as cs  # noqa: E402

CODEX = json.dumps({"models": [
    {"slug": "gpt-a", "display_name": "GPT A", "visibility": "list", "default_reasoning_level": "medium",
     "supported_reasoning_levels": [{"effort": "low"}, {"effort": "medium"}, {"effort": "high"}]},
    {"slug": "gpt-hidden", "display_name": "Hidden", "visibility": "hide", "default_reasoning_level": "low",
     "supported_reasoning_levels": [{"effort": "low"}]},
]})

AGY = "Fetching available models...\ngemini-x-high\tGemini X (High)\ngemini-x-low\tGemini X (Low)\n"


def test_codex():
    models = cs.parse_codex(CODEX)
    assert [m["id"] for m in models] == ["gpt-a"], models  # the "hide" model is dropped
    assert models[0]["efforts"] == ["low", "medium", "high"] and models[0]["default"] == "medium"


def test_agy():
    models = cs.parse_agy(AGY)
    assert [m["id"] for m in models] == ["gemini-x-high", "gemini-x-low"], models  # "Fetching…" dropped
    assert models[0]["name"] == "Gemini X (High)" and models[0]["efforts"] == []


def test_claude_aliases():
    real = cs.run_cli
    cs.run_cli = lambda args: "  --effort <level>   Effort level\n      (low, high)\n"
    try:
        assert cs.discover_claude()["models"][0]["id"] == "opus"
        assert [m["id"] for m in cs.discover_claude()["models"]] == ["opus", "sonnet", "haiku", "fable"]
        assert cs.discover_claude()["models"][0]["efforts"] == ["low", "high"]
    finally:
        cs.run_cli = real


def test_no_credential_access():
    assert not hasattr(cs, "claude_oauth_token")
    source = (HERE / "config_server.py").read_text(encoding="utf-8").lower()
    for word in ("keychain", "find-generic-password", "credentials", "oauth", "api.anthropic.com"):
        assert word not in source, word


def test_claude_efforts():
    text = "  --effort <level>   Effort level for the current session\n                      (low, medium, high, xhigh, max)\n"
    assert cs.parse_claude_efforts(text) == ["low", "medium", "high", "xhigh", "max"]
    assert cs.parse_claude_efforts("nothing") is None


def test_validate():
    found = {"codex": {"error": None, "models": cs.parse_codex(CODEX)},
             "agy": {"error": None, "models": cs.parse_agy(AGY)},
             "claude": {"error": "boom", "models": []}}
    ok, err = cs.validate_update({"codex": {"model": "gpt-a", "effort": "high"}}, found)
    assert err is None and ok == {"codex": {"model": "gpt-a", "effort": "high"}}
    assert cs.validate_update({"codex": {"model": "nope", "effort": "high"}}, found)[1]          # unknown model
    assert cs.validate_update({"codex": {"model": "gpt-hidden", "effort": "low"}}, found)[1]     # hidden model
    assert cs.validate_update({"codex": {"model": "gpt-a", "effort": "ultra"}}, found)[1]        # effort not allowed
    assert cs.validate_update({"agy": {"model": "gemini-x-low", "effort": "high"}}, found)[1]    # agy: empty effort
    assert cs.validate_update({"agy": {"model": "gemini-x-low", "effort": ""}}, found)[1] is None
    assert cs.validate_update({"claude": {"model": "x", "effort": "high"}}, found)[1]            # list in error
    assert cs.validate_update({"zzz": {"model": "x", "effort": ""}}, found)[1]                   # unknown CLI
    assert cs.validate_update({}, found)[1]
    assert cs.validate_update({"codex": {"model": "", "effort": ""}}, found)[1] is None      # CLI default
    assert cs.validate_update({"codex": {"model": "", "effort": "high"}}, found)[1]
    # a saved model that is not in the list can be kept, with its effort or none
    saved = {"codex": {"model": "my-model", "effort": "high"}}
    assert cs.validate_update({"codex": {"model": "my-model", "effort": "high"}}, found, saved)[1] is None
    assert cs.validate_update({"codex": {"model": "my-model", "effort": ""}}, found, saved)[1] is None
    assert cs.validate_update({"codex": {"model": "my-model", "effort": "ultra"}}, found, saved)[1]
    assert cs.validate_update({"codex": {"model": "other", "effort": ""}}, found, saved)[1]


def test_config_io():
    empty = {"version": 1, "profiles": {}, "env": {}}
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "sub" / "config.json"
        assert cs.read_config(path) == (empty, None)
        config = {"version": 1, "profiles": {"codex": {"model": "m", "effort": "low"}}, "env": {"A": "1"}}
        cs.write_config(path, config)
        assert cs.read_config(path) == (config, None)
        assert [p.name for p in path.parent.iterdir()] == ["config.json"]  # no temporary file left
        for bad in ("{broken", "[]", '{"profiles": {}}', '{"version": 2}', '{"version": 1, "env": {"A": 1}}',
                    '{"version": 1, "env": {"A=B": "1"}}', '{"version": 1, "profiles": {"claud": {}}}',
                    '{"version": 1, "profiles": {"codex": "gpt"}}'):
            path.write_text(bad, encoding="utf-8")
            config, problem = cs.read_config(path)
            assert config == empty and problem, bad


def config_file(home):
    return Path(home) / ".config" / "run-subagent" / "config.json"


def put_config(home, text):
    path = config_file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")


def launch(home, *args, path_prefix=None, **env_extra):
    env = {k: v for k, v in os.environ.items() if k != "RUN_SUBAGENT_WORKER"}
    env.update(HOME=home, TMPDIR=home, **env_extra)
    if path_prefix:
        env["PATH"] = f"{path_prefix}:{env['PATH']}"
    return subprocess.run([str(HERE / "run-subagent"), *args], env=env, cwd=home,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)


def test_show_exit_codes():
    with tempfile.TemporaryDirectory() as home:
        r = launch(home, "show")
        assert r.returncode == 2 and not r.stdout, r
        config = {"version": 1, "profiles": {}, "env": {}}
        put_config(home, config)
        r = launch(home, "show")
        assert r.returncode == 0 and json.loads(r.stdout) == config, r
        for bad in ("{broken", '{"version": 2}'):
            put_config(home, bad)
            r = launch(home, "show")
            assert r.returncode == 1 and not r.stdout and "config.json" in r.stderr, (bad, r)


def test_init_keeps_existing():
    with tempfile.TemporaryDirectory() as home:
        r = launch(home, "init")
        assert r.returncode == 0, r
        assert json.loads(config_file(home).read_text(encoding="utf-8")) == {"version": 1, "profiles": {}, "env": {}}
        put_config(home, "mine")
        r = launch(home, "init")
        assert r.returncode != 0 and config_file(home).read_text(encoding="utf-8") == "mine", r


def fake_clis(folder):
    for cli in cs.CLIS:
        exe = Path(folder) / cli
        exe.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$FAKE_LOG"\n'
                       'printf "%s|%s" "$MY_SETTING" "$RUN_SUBAGENT_WORKER" > "$FAKE_LOG.env"\n')
        exe.chmod(0o755)


def run_script(home, fakebin, cli, *args):
    """Run run-subagent with fake CLIs in the PATH: they record the arguments, no real worker."""
    log = Path(home) / "args.log"
    r = launch(home, cli, *args, "hi", path_prefix=fakebin, FAKE_LOG=str(log))
    assert r.returncode == 0, r.stderr
    return log.read_text().split("\n"), r.stderr


def after(argv, flag):
    return argv[argv.index(flag) + 1]


def no_model_flags(argv):
    return not any(a in ("--model", "-m", "--effort") or a.startswith("model_reasoning_effort") for a in argv)


def test_env_reaches_worker():
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as fakebin:
        fake_clis(fakebin)
        put_config(home, {"version": 1, "profiles": {}, "env": {"MY_SETTING": "yes", "RUN_SUBAGENT_WORKER": ""}})
        for cli in cs.CLIS:
            run_script(home, fakebin, cli)
            # the setting arrives, and the config can't switch the nesting guard off
            assert Path(home, "args.log.env").read_text() == "yes|1", cli


def test_precedence():
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as fakebin:
        fake_clis(fakebin)

        # 1. no file: no model flag, each CLI uses its own default
        for cli in cs.CLIS:
            argv, err = run_script(home, fakebin, cli)
            assert no_model_flags(argv) and "config.json" not in err, (argv, err)

        # 2. the file wins
        put_config(home, {"version": 1, "env": {}, "profiles": {
            "claude": {"model": "opus", "effort": "max"}, "codex": {"model": "gpt-json", "effort": "low"},
            "agy": {"model": "gemini-json", "effort": ""}}})
        argv, _ = run_script(home, fakebin, "claude")
        assert after(argv, "--model") == "opus" and after(argv, "--effort") == "max", argv
        argv, _ = run_script(home, fakebin, "codex")
        assert after(argv, "-m") == "gpt-json" and 'model_reasoning_effort="low"' in argv, argv
        argv, _ = run_script(home, fakebin, "agy")
        assert after(argv, "--model") == "gemini-json" and "--effort" not in argv, argv

        # 3. flags win over the file
        argv, _ = run_script(home, fakebin, "claude", "-m", "flag-model", "-e", "low")
        assert after(argv, "--model") == "flag-model" and after(argv, "--effort") == "low", argv
        argv, _ = run_script(home, fakebin, "codex", "-m", "flag-model")
        assert after(argv, "-m") == "flag-model" and 'model_reasoning_effort="low"' in argv, argv  # no -e: the file's

        # 4. broken JSON: warning on stderr, no model flag, the script does not fail
        put_config(home, "{broken")
        argv, err = run_script(home, fakebin, "claude")
        assert no_model_flags(argv) and "config.json" in err, (argv, err)


def test_page_save_keeps_env():
    models = lambda: {"claude": {"error": None, "models": [{"id": "opus", "efforts": ["high"], "default": "high"}]}}
    with tempfile.TemporaryDirectory() as home:
        put_config(home, {"version": 1, "profiles": {}, "env": {"MY_SETTING": "kept"}})
        app = cs.App("token", config_file(home), discover=models)
        server = cs.ThreadingHTTPServer(("127.0.0.1", 0), cs.Handler)
        server.app, app.server, app.port = app, server, server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def post(body):
            request = urllib.request.Request(f"http://127.0.0.1:{app.port}/api/profiles",
                                             data=json.dumps(body).encode(), headers={"X-Token": "token"})
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status, response.read().decode()
            except urllib.error.HTTPError as error:
                return error.code, error.read().decode()

        try:
            status, reply = post({"claude": {"model": "opus", "effort": "high"}})
            assert status == 200 and "kept" not in reply and "MY_SETTING" not in reply, (status, reply)
            saved = json.loads(config_file(home).read_text(encoding="utf-8"))
            assert saved == {"version": 1, "profiles": {"claude": {"model": "opus", "effort": "high"}},
                             "env": {"MY_SETTING": "kept"}}, saved
            # a broken file is never overwritten: it may hold settings the page can't see
            put_config(home, "{broken")
            assert post({"claude": {"model": "opus", "effort": "high"}})[0] == 400
            assert config_file(home).read_text(encoding="utf-8") == "{broken"
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
    print("all tests pass")
