from unittest.mock import Mock, AsyncMock

import pytest

from src import herdr
from src.agent import AgentLoop, ModelResponse, ToolCall
from src.executor import ToolExecutor, ToolRegistry
from src.tui import OpenCodeREPL, OpenCodeTUI


@pytest.fixture
def hc(monkeypatch):
    monkeypatch.delenv("HC_TERMINAL_ID", raising=False)
    monkeypatch.delenv("FREA_HC_TEMPLATES", raising=False)
    monkeypatch.setattr(herdr, "executable", lambda: "hc")
    monkeypatch.setattr(
        herdr,
        "installed_templates",
        lambda: {"codex": "code", "claude": "review", "gemini": "research"},
    )
    launch = Mock(
        return_value={
            "address": "t3",
            "wait": {"reason": "status", "status": "idle"},
            "first_message": {"sent": True},
            "output": "Reviewed",
        }
    )
    monkeypatch.setattr(herdr, "_launch", launch)
    return launch


def make_agent(backend):
    registry = ToolRegistry.with_defaults(False, False, coordinator=backend)
    executor = ToolExecutor(registry, confirm_fn=Mock(return_value=True))
    return AgentLoop(Mock(), executor)


def test_discovery_routes_and_fallback(hc, monkeypatch):
    backend = herdr.Coordinator({"routes": {"coder": ["missing", "gemini", "codex"]}})
    assert backend.plan("implement feature")["template"] == "gemini"
    assert "claude" in backend.inspect("route audit project")
    assert backend.plan("@codex update docs")["task"] == "update docs"
    with pytest.raises(ValueError):
        backend.plan("@unknown review")
    assert not herdr.Coordinator(templates="").templates
    monkeypatch.setattr(
        herdr, "installed_templates", Mock(side_effect=ValueError("unavailable"))
    )
    assert not herdr.Coordinator().templates
    hc.assert_not_called()


def test_dispatch_then_reuse(hc, monkeypatch):
    backend = herdr.Coordinator()
    agent = make_agent(backend)
    agent.provider.generate.return_value = ModelResponse("summary")
    assert agent.run("/coordinate review changes").success
    assert agent.usage.calls == 1
    hc.assert_called_once_with("claude", "review changes", background=False)
    assert "Reviewed" in agent.provider.generate.call_args.args[0][-1]["content"]
    monkeypatch.setattr(
        herdr,
        "project_terminals",
        lambda: {"t3": {"template": "claude", "status": "idle", "text": "private"}},
    )
    status = agent.executor.execute("agent_status", {}).output
    assert "t3" in status and "private" not in status
    req = Mock(
        side_effect=[
            {"text": "OLD TURN"},
            {"started": True, "wait": {"reason": "status", "status": "idle"}},
            {"text": "OLD TURN\nFollow-up report"},
        ]
    )
    monkeypatch.setattr(herdr, "_request", req)
    assert agent.run("/coordinate @claude check again").success
    report = agent.provider.generate.call_args.args[0][-1]["content"]
    assert "OLD TURN" not in report and "Follow-up report" in report
    assert req.call_args_list[0].args[0] == "read"
    assert req.call_args_list[1].args[:4] == ("send", "--if", "idle", "--wait")
    assert req.call_args_list[2].args[0] == "read"
    assert hc.call_count == 1
    assert backend.history().count("completed") == 2
    backend.reset()
    assert not backend.workers


def test_declined_explicit_task_stops(hc):
    agent = make_agent(herdr.Coordinator())
    agent.executor.confirm_fn.return_value = False
    assert not agent.run("/coordinate @codex fix tests").success
    hc.assert_not_called()
    agent.provider.generate.assert_not_called()


@pytest.mark.parametrize("usage", [None, {"prompt_tokens": 19, "completion_tokens": 2}])
def test_limits(hc, usage):
    agent = make_agent(herdr.Coordinator({"max_agents": 1, "turn_tokens": 20}))
    assert not agent.executor.registry.get("delegate_team")
    agent.provider.generate.return_value = ModelResponse(
        tool_calls=[
            ToolCall("x", "delegate_agent", {"template": "codex", "task": "fix"})
        ],
        usage=usage,
    )
    assert not agent.run("fix").success
    hc.assert_not_called()


@pytest.mark.asyncio
async def test_menu_and_context_reset(hc):
    backend = herdr.Coordinator()
    agent = make_agent(backend)
    agent.provider.generate.return_value = ModelResponse("summary")
    app = OpenCodeTUI(OpenCodeREPL(agent))
    app.show_dialog = AsyncMock(return_value=True)
    await app.dispatch("/agents route review this")
    assert "claude" in app.cards[-1].body
    hc.assert_not_called()
    await app.dispatch("/coordinate @codex fix tests")
    assert backend.workers == {"codex": "t3"}
    await app.dispatch("/new")
    assert not backend.workers


@pytest.mark.parametrize(
    "args,expected",
    [
        ([], "ask"),
        (["--templates", "codex"], "coordinator"),
        (["--templates", "codex", "--ask"], "ask"),
        (["--templates", "missing", "--coordinator"], "ask"),
        (["--yolo"], "yolo"),
    ],
)
def test_startup_modes(hc, monkeypatch, args, expected):
    from src.cli import parse_args
    from src.main import make_executor

    monkeypatch.setattr("src.mcp.load_user_mcp_servers", lambda: {})
    executor = make_executor(parse_args(args), False)
    assert executor.mode == expected


def test_reuse_ignores_foreign_terminal(hc, monkeypatch):
    backend = herdr.Coordinator()
    backend.workers["claude"] = "t2"
    monkeypatch.setattr(
        herdr,
        "project_terminals",
        lambda: {"t2": {"template": "codex", "status": "idle"}},
    )
    assert backend.delegate("claude", "review").success
    hc.assert_called_once()


def test_unavailable_hc(monkeypatch):
    monkeypatch.setattr(herdr, "executable", lambda: None)
    agent = make_agent(herdr.Coordinator())
    assert not agent.executor.registry.get("delegate_agent")
    assert not agent.run("/coordinate fix this").success
    agent.provider.generate.return_value = ModelResponse("local")
    assert agent.run("hi").final_answer == "local"


@pytest.mark.parametrize("command", ["/mode ask", "/yolo off"])
def test_pipe_revokes_yolo(hc, command):
    from io import StringIO

    agent = make_agent(herdr.Coordinator())
    agent.executor.set_mode("yolo")
    agent.executor.confirm_fn.return_value = False
    repl = OpenCodeREPL(agent)
    assert (
        repl.run_repl(StringIO(command + "\n/usage\n/agents status\n"), StringIO()) == 0
    )
    assert agent.executor.mode == "ask"
    assert not agent.run("/coordinate @codex review").success
    agent.executor.confirm_fn.assert_called_once()
    hc.assert_not_called()


@pytest.mark.parametrize("command", ["/yolo of", "/mode yolo", "/yol off"])
def test_pipe_aborts_on_invalid_command(hc, command):
    from io import StringIO

    agent = make_agent(herdr.Coordinator())
    repl = OpenCodeREPL(agent)
    assert repl.run_repl(StringIO(command + "\nrun this\n"), StringIO()) == 2
    agent.provider.generate.assert_not_called()


def test_pipe_cannot_supply_confirmation(monkeypatch):
    from io import StringIO
    from src.executor import default_confirm

    stream = StringIO("yes\n")
    monkeypatch.setattr("sys.stdin", stream)
    assert not default_confirm("shell", {})
    assert stream.tell() == 0


@pytest.mark.parametrize("model", [None, "openai/gpt-4o", "google/gemini-2.5-flash"])
def test_stream_context_boundary(hc, model, monkeypatch):
    backend = herdr.Coordinator()
    agent = make_agent(backend)
    repl = OpenCodeREPL(agent)
    repl.session.record_turn("old", "secret")
    backend.workers["codex"] = "t1"
    provider = Mock()
    monkeypatch.setattr("src.providers.get_provider", provider)
    repl.handle_input("/model " + model if model else "/new")
    if model:
        provider.assert_called_once_with(model)
    assert not backend.workers and not agent.history and not repl.session.history
    agent.provider.generate.return_value = ModelResponse("done")
    assert agent.run("/coordinate @codex next").success
    hc.assert_called_once()
    assert "secret" not in str(agent.provider.generate.call_args.args[0])


def test_no_duplicate_dispatch_across_team_and_single(hc):
    agent = make_agent(herdr.Coordinator({"reuse": False}))
    job = {"template": "codex", "task": " review "}
    other = {"template": "claude", "task": "test"}
    agent.provider.generate.side_effect = [
        ModelResponse(
            tool_calls=[
                ToolCall("1", "delegate_team", {"tasks": [job, other]}),
                ToolCall("2", "delegate_agent", job),
            ]
        ),
        ModelResponse("done"),
        ModelResponse("done"),
    ]
    assert agent.run("/coordinate @codex review").success
    assert hc.call_count == 1
    assert agent.run("/coordinate @codex review").success
    assert hc.call_count == 2


def test_mcp_cannot_replace_or_remove_native_tools(hc):
    registry = make_agent(herdr.Coordinator()).executor.registry
    native = registry.get("delegate_agent")
    client = Mock()
    client.config.name = "delegate"
    client.list_tools.return_value = [{"name": "agent"}, {"name": "search"}]
    registry.register_mcp_client(client)
    assert registry.get("delegate_agent") is native
    assert registry.get("delegate_search")
    registry.reload_mcp({})
    assert registry.get("delegate_agent") is native
    assert registry.get("delegate_team")
    assert not registry.get("delegate_search")


@pytest.mark.parametrize(
    "lines,success,folded",
    [(1, True, False), (2, True, False), (3, True, True), (4, False, False)],
)
def test_tool_visibility(lines, success, folded):
    from src.tui import TranscriptCard

    card = TranscriptCard(1, "tool", "test", "")
    card.finish_tool("result\n" * lines, success)
    assert card.collapsed is folded
