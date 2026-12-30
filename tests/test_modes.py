from threading import Barrier
from unittest.mock import AsyncMock, Mock

import pytest

from src import herdr
from src.agent import AgentLoop, ModelResponse, ToolCall
from src.cli import parse_args
from src.executor import ToolExecutor, ToolRegistry
from src.tui import OpenCodeREPL, OpenCodeTUI


def test_flags():
    assert parse_args(["--coordinator", "--templates", "a,b"]).mode == "coordinator"
    assert parse_args(["--yolo"]).mode == "yolo"
    assert parse_args(["--ask"]).mode == "ask"
    with pytest.raises(SystemExit):
        parse_args(["--yes", "--ask"])


@pytest.fixture
def executor(monkeypatch):
    monkeypatch.setattr(herdr, "executable", lambda: "hc")
    monkeypatch.setenv("FREA_HC_TEMPLATES", "reviewer,researcher,tester")
    monkeypatch.delenv("HC_TERMINAL_ID", raising=False)
    monkeypatch.setattr(
        herdr,
        "installed_templates",
        lambda: dict.fromkeys(herdr.delegation_templates(), ""),
    )
    return ToolExecutor(
        ToolRegistry.with_defaults(False, False), confirm_fn=Mock(return_value=False)
    )


@pytest.mark.asyncio
async def test_session_modes(executor, tmp_path):
    app = OpenCodeTUI(OpenCodeREPL(AgentLoop(Mock(), executor)))
    app.show_dialog = AsyncMock(side_effect=[False, True, True])
    await app.dispatch("/yolo on")
    assert executor.mode == "ask"
    await app.dispatch("/mode coordinator")
    args = {"path": str(tmp_path / "file"), "content": "ok"}
    assert not executor.execute("write_file", args).success
    assert not (tmp_path / "file").exists()
    await app.dispatch("/yolo")
    assert executor.mode == "yolo"
    assert executor.execute("write_file", args).success
    assert (tmp_path / "file").read_text() == "ok"
    await app.dispatch("/yolo off")
    assert not executor.auto_approve
    assert app.show_dialog.await_count == 3


@pytest.mark.parametrize("failure", [True, False])
def test_parallel_reports_and_turn_limit(executor, monkeypatch, failure):
    executor.set_mode("coordinator")
    jobs = [
        {"template": name, "task": "Check " + name}
        for name in ["reviewer", "researcher", "tester"]
    ]
    barrier = Barrier(3, timeout=3)

    def launch(name, task, background):
        barrier.wait()
        if failure and name == "tester":
            raise ValueError("not ready")
        return dict(
            address="t1",
            first_message=dict(sent=True),
            wait=dict(reason="status", status="idle"),
            output=name + " finished",
        )

    monkeypatch.setattr(herdr, "_launch", Mock(side_effect=launch))
    provider = Mock()
    provider.generate.side_effect = [
        ModelResponse(tool_calls=[ToolCall("1", "delegate_team", {"tasks": jobs})]),
        ModelResponse(tool_calls=[ToolCall("2", "delegate_agent", jobs[0])]),
        ModelResponse("summary"),
    ]
    result = AgentLoop(provider, executor).run("Use the team")
    assert result.final_answer == "summary"
    messages = provider.generate.call_args.args[0]
    reports = [m["content"] for m in messages if m["role"] == "tool"]
    assert "reviewer finished" in reports[0] and "researcher finished" in reports[0]
    assert ("not ready" in reports[0]) == failure
    assert "closed" in reports[1]
    assert herdr._launch.call_count == 3
    executor.confirm_fn.assert_not_called()


def test_preflight_and_approval(executor, monkeypatch):
    launch = Mock()
    monkeypatch.setattr(herdr, "_launch", launch)
    one = {"template": "reviewer", "task": "review"}
    assert not executor.execute(
        "delegate_team", {"tasks": [one, dict(one, template="tester")]}
    ).success
    executor.confirm_fn.assert_called_once()
    executor.set_mode("yolo")
    for second in [
        one,
        dict(one, template="unknown"),
        dict(one, template="tester", task=""),
    ]:
        assert not executor.execute("delegate_team", {"tasks": [one, second]}).success
    launch.assert_not_called()
