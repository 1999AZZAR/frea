import pytest
from src import herdr


def test_template_required_and_task_is_one_argument(monkeypatch):
    calls = []

    def request(*args):
        calls.append(args)
        if args[0] == "templates":
            return {"templates": [{"name": "review"}]}
        return {"address": "t2", "first_message": {"sent": True}}

    monkeypatch.setattr(herdr, "_request", request)
    with pytest.raises(ValueError):
        herdr.execute("run", "sh", "echo test")
    assert calls == [("templates",)]
    assert "delivered" in herdr.execute(*herdr.parse("run review check my code"))
    assert calls[-1][-3:] == (herdr.project_label(), "review", "check my code")


def test_project_filter(monkeypatch, tmp_path):
    calls = []

    def request(*args):
        calls.append(args)
        if args[0] == "ls":
            return {
                "terminals": [
                    {"address": "t1", "template": "review"},
                    {"address": "t2"},
                ]
            }
        return {"text": "done"}

    monkeypatch.setattr(herdr, "_request", request)
    label = herdr.project_label()
    monkeypatch.chdir(tmp_path)
    assert label != herdr.project_label()
    for target in ["t2", "t3", "--all"]:
        with pytest.raises(ValueError):
            herdr.execute("read", target)
    assert calls == [("ls", "--all", "--label", herdr.project_label())] * 3
    assert herdr.execute("read", "t1") == "done"


def test_no_hc(monkeypatch):
    monkeypatch.setattr(herdr, "executable", lambda: None)
    with pytest.raises(ValueError, match="Install Herdr Core"):
        herdr.execute()


def test_cli_process_boundary(tmp_path, monkeypatch, capsys):
    import sys

    program = tmp_path / "hc"
    program.write_text(f"""#!{sys.executable}
import json, os, sys
assert 'OPENAI_API_KEY' not in os.environ
cmd, flag, *args = sys.argv[1:]
assert flag == '--json'
if cmd == 'templates':
    print(json.dumps(dict(templates=[dict(name='review')])))
elif cmd == 'run':
    assert args[:4] == ['--bg', '--no-notify', '--cwd', os.getcwd()]
    assert args[4] == '--label' and args[5].startswith('frea=')
    assert args[6:] == ['review', 'check $(echo sample)']
    print(json.dumps(dict(address='t7', first_message=dict(sent=True))))
else:
    raise SystemExit(1)
""")
    program.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    assert herdr.cli(["run", "review", "check $(echo sample)"]) == 0
    assert "t7 · review started · task delivered" in capsys.readouterr().out


@pytest.mark.parametrize("mode", ["success", "denied", "timeout"])
def test_native_delegation(monkeypatch, mode):
    from src.agent import AgentLoop, ModelResponse, ToolCall
    from src.executor import ToolExecutor, ToolRegistry

    monkeypatch.setattr(herdr, "executable", lambda: "hc")
    monkeypatch.delenv("HC_TERMINAL_ID", raising=False)
    monkeypatch.setenv("FREA_HC_TEMPLATES", "reviewer")
    launches = []
    approvals = []

    def request(command, *args):
        if command == "templates":
            return {"templates": [{"name": "reviewer"}]}
        assert command == "run"
        launches.append(args)
        return {
            "address": "t4",
            "first_message": {"sent": True},
            "wait": {
                "reason": "timeout" if mode == "timeout" else "status",
                "status": "idle",
            },
            "output": "Missing unit tests",
        }

    def approve(name, args):
        approvals.append(name)
        return mode != "denied"

    class Provider:
        def generate(self, messages, tools):
            schema = next(
                t["function"]
                for t in tools
                if t["function"]["name"] == "delegate_agent"
            )
            assert schema["parameters"]["properties"]["template"]["enum"] == [
                "reviewer"
            ]
            if messages[-1]["role"] == "user":
                return ModelResponse(
                    tool_calls=[
                        ToolCall(
                            str(i),
                            "delegate_agent",
                            {"template": "reviewer", "task": "Review diff"},
                        )
                        for i in range(1 if mode == "success" else 2)
                    ]
                )
            assert ("Missing unit tests" in messages[-1]["content"]) == (
                mode == "success"
            )
            if mode != "success":
                assert "closed" in messages[-1]["content"]
            return ModelResponse(content="Summary")

    monkeypatch.setattr(herdr, "_request", request)
    executor = ToolExecutor(
        ToolRegistry.with_defaults(False, False), confirm_fn=approve
    )
    result = AgentLoop(Provider(), executor).run("Review this")
    assert result.final_answer == "Summary"
    assert approvals == ["delegate_agent"]
    assert len(launches) == int(mode != "denied")
    if launches:
        assert launches[0][:2] == ("--timeout", "45")
    monkeypatch.setenv("HC_TERMINAL_ID", "t4")
    assert not herdr.delegation_templates()


@pytest.mark.asyncio
async def test_agent_picker(monkeypatch):
    from unittest.mock import Mock, AsyncMock
    from src.agent import AgentLoop
    from src.executor import ToolExecutor, ToolRegistry
    from src.tui import OpenCodeREPL, OpenCodeTUI

    ui = OpenCodeTUI(OpenCodeREPL(AgentLoop(Mock(), ToolExecutor(ToolRegistry()))))
    monkeypatch.setattr(
        herdr,
        "project_terminals",
        lambda: {"t1": {"template": "reviewer", "status": "idle"}},
    )
    monkeypatch.setattr(
        herdr, "installed_templates", lambda: {"reviewer": "Check the diff"}
    )
    execute = Mock(return_value="No issues found")
    monkeypatch.setattr(herdr, "execute", execute)
    ui.show_dialog = AsyncMock(return_value=("run", "reviewer"))
    await ui.dispatch("/agents")
    assert ui.input_buffer.text == "/agents run reviewer "
    assert ui.input_buffer.cursor_position == len(ui.input_buffer.text)
    popup = ui.show_dialog.await_args.args[0]
    assert [opt.value for opt in popup._filtered] == [
        ("read", "t1"),
        ("run", "reviewer"),
    ]
    ui.input_buffer.text = "draft"
    await ui.dispatch("/agents")
    assert ui.input_buffer.text == "draft"
    ui.approve = AsyncMock(return_value=False)
    await ui.dispatch("/agents run reviewer review this")
    ui.approve.assert_awaited_once()
    execute.assert_not_called()
    ui.show_dialog.return_value = ("read", "t1")
    await ui.dispatch("/agents")
    execute.assert_called_once_with("read", "t1")
    assert ui.cards[-1].body == "No issues found"
    assert not ui.activity
