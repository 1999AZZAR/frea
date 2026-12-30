from unittest.mock import AsyncMock, Mock, call

import pytest

from src import workspace as ws
from src.tui import OpenCodeTUI, OpenCodeREPL


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.setattr(ws, "interactive", lambda: None)
    monkeypatch.setattr(ws.shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setenv("SHELL", "bash")
    monkeypatch.setattr(ws.herdr, "executable", lambda: "/bin/hc")
    request = Mock(
        side_effect=[{"address": "t1"}, {"address": "t2"}, {"address": "t3"}]
    )
    monkeypatch.setattr(ws.herdr, "_request", request)
    return request


def test_preflight_and_install(tools):
    for name, (package, login) in ws.HARNESSES.items():
        assert ws.setup_command("install", name) == [
            "/bin/npm",
            "install",
            "--global",
            package,
        ]
        assert ws.setup_command("login", name) == ["/bin/" + name, *login]
    for command, args in [
        ("split", ["shell"]),
        ("split", ["shell", "--help"]),
        ("spawn", ["shell;id"]),
        ("harness", ["install", "other"]),
    ]:
        with pytest.raises(ValueError):
            ws.execute(command, args)
    tools.assert_not_called()


def test_mixed_panes(tools, monkeypatch):
    runner = Mock()
    monkeypatch.setattr(ws.subprocess, "run", runner)
    assert ws.execute("split", ["codex", "shell", "claude"]) == 0
    assert [c.args[-1] for c in tools.call_args_list] == [
        "/bin/codex",
        "/bin/bash",
        "/bin/claude",
    ]
    commands = [c.args[0] for c in runner.call_args_list]
    assert [c[-1] for c in commands if "attach" in c] == ["t1", "t2", "t3"]
    assert commands[-1][-1] == "kill-server"


def test_resume_without_new_worker(tools, monkeypatch):
    tools.side_effect = [{"terminals": [{"address": "t1"}, {"address": "t2"}]}]
    tile = Mock(return_value=0)
    monkeypatch.setattr(ws, "tile", tile)
    assert ws.execute("split", ["t2", "t1"]) == 0
    assert tools.call_args_list == [call("ls")]
    assert tile.call_args.args[-1] == ["t2", "t1"]


def test_single_without_hc(tools, monkeypatch):
    monkeypatch.setattr(ws.herdr, "executable", lambda: None)
    launch = Mock(return_value=0)
    monkeypatch.setattr(ws.subprocess, "call", launch)
    assert ws.execute("spawn", ["opencode"]) == 0
    launch.assert_called_once_with(["/bin/opencode"])
    with pytest.raises(ValueError):
        ws.execute("split", ["shell", "shell"])


async def test_picker_and_install_confirmation(tools, monkeypatch):
    ui = OpenCodeTUI(OpenCodeREPL())
    launch = Mock(return_value=0)
    monkeypatch.setattr(ws, "execute", launch)

    async def terminal(fn, **kwargs):
        return fn()

    monkeypatch.setattr("prompt_toolkit.application.run_in_terminal", terminal)
    ui.show_dialog = AsyncMock(side_effect=["shell", "codex", "shell", "open", False])
    await ui.open_workspace("/split", "")
    await ui.open_workspace("/harness", "install claude")
    launch.assert_called_once_with("split", ["shell", "codex", "shell"])
