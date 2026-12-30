from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, AsyncMock

import pytest

from src import tasks, herdr
from src.agent import AgentLoop, ModelResponse, ToolCall
from src.executor import ToolRegistry, ToolExecutor
from src.hela import ToolSelection, PREFIX
from src.hela_bridge import Bridge, DEFAULT
from src.tui import OpenCodeREPL, OpenCodeTUI


@pytest.fixture(autouse=True)
def board(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("FREA_SHARED_TASKS", raising=False)


def test_claim_one_winner_and_project_scope(tmp_path, monkeypatch):
    tasks.command("add review changes")
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(tasks.tool, [f"claim 1 user{i}" for i in range(6)]))
    assert sum(r.success for r in results) == 1
    owner = "user" + str(next(i for i, r in enumerate(results) if r.success))
    assert not tasks.tool("done 1 wrong").success
    assert "blocked" in tasks.command(f"block 1 {owner}")
    assert "done" in tasks.command(f"done 1 {owner}")
    assert not tasks.tool("reopen 1").success
    assert "open" in tasks.command("reopen 1")
    assert next(tmp_path.rglob("*.sqlite3")).stat().st_mode & 0o777 == 0o600
    monkeypatch.chdir(tmp_path)
    assert not tasks.snapshot()


@pytest.fixture
def terminal(monkeypatch):
    row = {
        "state": "live",
        "created_ms": 10,
        "labels": {"frea": herdr.project_label().split("=")[1]},
        "status": {"state": "working", "progress": 35},
    }
    monkeypatch.setattr(herdr, "_request", Mock(return_value=row))
    return row


def test_sync_live_and_stale(terminal, monkeypatch):
    tasks.command("add Review")
    assert "working 35%" in tasks.command("claim 1 t2")
    terminal["status"] = {"state": "blocked", "kind": "auth", "msg": "private"}
    assert "blocked · auth" in tasks.command("list")
    assert "private" not in tasks.command("list")
    terminal["status"] = {"state": "idle"}
    assert "active · t2 · HC idle" in tasks.command("list")
    terminal["state"] = "finished"
    assert "active · t2 · HC exited" in tasks.command("list")
    terminal["created_ms"] = 11
    assert "address reused" in tasks.command("list")
    terminal["labels"] = {}
    assert "unavailable" in tasks.command("list")
    monkeypatch.setenv("HC_SESSION", "other-session")
    assert "other HC session" in tasks.command("list")


@pytest.mark.parametrize("sent,state", [(False, "unconfirmed"), (True, "active")])
def test_dispatch_once(terminal, monkeypatch, sent, state):
    monkeypatch.setattr(herdr, "installed_templates", lambda: {"review": ""})
    launch = Mock(return_value={"address": "t3", "first_message": {"sent": sent}})
    monkeypatch.setattr(herdr, "_run", launch)
    tasks.command("add inspect docs")
    assert not tasks.tool("run 1 review").success
    assert "declined" in tasks.execute("run 1 review", lambda _: False)
    launch.assert_not_called()
    assert state in tasks.execute("run 1 review", lambda _: True)
    with pytest.raises(ValueError):
        tasks.execute("run 1 review", lambda _: True)
    launch.assert_called_once_with("review", "Task #1: inspect docs", background=True)


def registry():
    client = Mock()
    client.config.name = "hela-runtime"
    client.list_tools.return_value = [
        {"name": DEFAULT},
        {"name": "hela_enzyme_wikipedia_search"},
    ]
    reg = ToolRegistry()
    reg.register_mcp_client(client)
    return reg


def test_automatic_routing_requires_approval():
    reg = registry()
    choice = ToolSelection(reg.to_openai_tools())
    assert choice.route("Jam berapa di Jakarta?") == [DEFAULT]
    assert choice.route("wikipedia Indonesia") == ["hela_enzyme_wikipedia_search"]
    assert not choice.route("run my tests")
    provider = Mock()
    provider.generate.side_effect = [
        ModelResponse(
            tool_calls=[ToolCall("id", PREFIX + DEFAULT, {"timezone": "UTC"})]
        ),
        ModelResponse("declined"),
    ]
    confirm = Mock(return_value=False)
    AgentLoop(provider, ToolExecutor(reg, confirm_fn=confirm)).run("What time is it?")
    assert PREFIX + DEFAULT in {
        s["function"]["name"]
        for s in provider.generate.call_args_list[0].kwargs["tools"]
    }
    confirm.assert_called_once()
    reg._mcp_clients[0].call_tool.assert_not_called()


def test_opt_in_board_between_clients(monkeypatch):
    bridge = Bridge(registry(), [])
    with pytest.raises(ValueError):
        bridge.call("project_tasks", {"command": "list"})
    monkeypatch.setenv("FREA_SHARED_TASKS", "1")
    monkeypatch.setattr(herdr, "executable", lambda: None)
    executor = ToolExecutor(
        ToolRegistry.with_defaults(False, False), confirm_fn=lambda *_: False
    )
    assert not executor.execute("project_tasks", {"command": "add refused"}).success
    assert not tasks.snapshot()
    assert "open" in bridge.call("project_tasks", {"command": "add shared"})
    executor.confirm_fn = lambda *_: True
    assert "shared" in executor.execute("project_tasks", {"command": "list"}).output


async def test_task_board_ui():
    ui = OpenCodeTUI(OpenCodeREPL())
    await ui.dispatch("/tasks add UI review")
    assert "UI review" in ui.cards[-1].body
    ui.show_dialog = AsyncMock(return_value=None)
    await ui.dispatch("/tasks")
    assert "UI review" in ui.show_dialog.call_args.args[0]._all_options[0].label


async def test_picker_drafts_without_dispatch():
    ui = OpenCodeTUI(OpenCodeREPL())
    tasks.command("add inspect")
    ui.show_dialog = AsyncMock(side_effect=[1, "run 1 "])
    await ui.dispatch("/tasks")
    assert ui.input_buffer.text == "/tasks run 1 "
    assert "open" in tasks.command("list")


def test_dispatch_failure_is_not_retried(monkeypatch):
    monkeypatch.setattr(herdr, "installed_templates", lambda: {"review": ""})
    launch = Mock(side_effect=ValueError("timeout"))
    monkeypatch.setattr(herdr, "_run", launch)
    tasks.command("add check")
    for _ in range(2):
        with pytest.raises(ValueError):
            tasks.execute("run 1 review", lambda _: True)
    launch.assert_called_once()
    assert "unconfirmed" in tasks.command("list")
