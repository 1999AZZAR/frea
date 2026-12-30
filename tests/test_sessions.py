import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, AsyncMock

import pytest

from src.agent import AgentLoop, ModelResponse, ToolCall
from src.executor import ToolExecutor, ToolRegistry
from src.external import ExternalAgent
from src.providers import OpenAIProvider, GroqProvider, get_provider
from src.tui import OpenCodeREPL, OpenCodeTUI


def ui(provider):
    executor = ToolExecutor(registry=ToolRegistry.with_defaults(include_mcp=False))
    return OpenCodeTUI(OpenCodeREPL(AgentLoop(provider, executor)))


async def test_memory_clear_new_and_resume():
    provider = SimpleNamespace(
        generate=MagicMock(
            side_effect=[
                ModelResponse("one"),
                RuntimeError("failure"),
                ModelResponse("two"),
                ModelResponse("three"),
            ]
        )
    )
    app = ui(provider)
    await app.dispatch("first")
    await app.dispatch("/clear")
    await app.dispatch("failed")
    await app.dispatch("second")
    assert [m["content"] for m in provider.generate.call_args.args[0][1:]] == [
        "first",
        "one",
        "second",
    ]
    await app.dispatch("/new")
    await app.dispatch("third")
    assert len(provider.generate.call_args.args[0]) == 2
    await app.dispatch("/resume")
    assert app.session.last_response == "two"
    await app.dispatch("/model gpt-4o")
    assert not app.session.history and not app.saved_history


async def test_denied_file_edit(tmp_path):
    path = tmp_path / "sample"
    path.write_text("original")
    call = ToolCall("id", "write_file", {"path": str(path), "content": "edited"})
    provider = SimpleNamespace(
        generate=MagicMock(
            side_effect=[ModelResponse(tool_calls=[call]), ModelResponse("done")]
        )
    )
    app = ui(provider)
    app.show_dialog = AsyncMock(return_value=False)
    await asyncio.wait_for(app.dispatch("edit"), 3)
    assert path.read_text() == "original"
    popup = app.show_dialog.call_args.args[0]
    assert not popup._focus_yes and "-original" in popup.message
    assert [c.status for c in app.cards if c.kind == "tool"] == ["failed"]


def test_keys_and_gateway_routing(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "only-openai")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert GroqProvider().client.api_key != "only-openai"
    assert get_provider("zen/gpt-example").model == "gpt-example"
    assert get_provider("kilo/vendor/example").model == "vendor/example"


def test_stream_tool_fragments():
    provider = OpenAIProvider(api_key="example")
    stream = MagicMock()

    def chunk(text, name, args):
        call = SimpleNamespace(
            index=0, id="id", function=SimpleNamespace(name=name, arguments=args)
        )
        delta = SimpleNamespace(content=text, tool_calls=[call])
        return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])

    stream.__enter__.return_value = [
        chunk("Hi", "read_file", '{"path":'),
        chunk("!", None, '"sample"}'),
    ]
    provider.client.chat.completions.create = MagicMock(return_value=stream)
    seen = []
    provider.on_delta = seen.append
    provider.cancelled = asyncio.Event()
    response = provider.generate([])
    assert response.content == "".join(seen) == "Hi!"
    assert response.tool_calls[0].arguments == {"path": "sample"}


def test_virtual_transcript():
    app = ui(None)
    for i in range(1000):
        app.add_card("assistant", "Assistant", (str(i) + "\n") * 20)

    def view():
        return "".join(t[1] for t in app._get_transcript_tokens())

    assert "999\n" in view() and "500\n" not in view()
    app.scroll_up(10**6)
    assert "▌ 0\n" in view() and "999\n" not in view()
    app.scroll_down(10**6)
    assert "999\n" in view()


@pytest.mark.parametrize("name", ["codex", "gemini"])
async def test_stdio_connection(tmp_path, monkeypatch, name):
    # An actual subprocess ensures requests, notifications and callbacks share the pipe.
    exe = tmp_path / name
    exe.write_text(
        "#!"
        + sys.executable
        + "\n"
        + r"""
import sys, json
def send(**msg):
    print(json.dumps(msg),flush=True)
for line in sys.stdin:
    m = json.loads(line)
    method = m.get("method")
    if method is None:
        assert m["result"] == {"decision":"decline"}
        send(method="item/agentMessage/delta",params={"threadId":"a","delta":"hello"})
        send(method="turn/completed",params={"threadId":"a","turn":{"id":"t","status":"completed"}})
        continue
    if "id" not in m:
        continue
    results = {
        "initialize":{"protocolVersion":1,"agentCapabilities":{"loadSession":True}},
        "account/read":{"account":{"type":"chatgpt"}},
        "thread/start":{"thread":{"id":"a"},"model":"example"},
        "turn/start":{"turn":{"id":"t"}},
        "session/new":{"sessionId":"a"},
        "session/prompt":{"stopReason":"end_turn"},
    }
    if method=="session/prompt":
        send(method="session/update",params={"sessionId":"a","update":{"sessionUpdate":"agent_message_chunk","content":{"text":"hello"}}})
    send(id=m["id"],result=results[method])
    if method=="turn/start":
        send(id=77,method="item/commandExecution/requestApproval",params={"threadId":"a","command":"example"})
"""
    )
    exe.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    agent = ExternalAgent(name, AsyncMock(return_value=False), MagicMock())
    output = []
    try:
        await asyncio.wait_for(agent.connect(), 5)
        await asyncio.wait_for(agent.run("test", output.append), 5)
        assert output == ["hello"]
        if name == "codex":
            agent.approve.assert_awaited_once()
    finally:
        await agent.close()
    assert agent.proc.returncode == 0


async def test_acp_permission_never_grants_persistent_access():
    agent = ExternalAgent("gemini", AsyncMock(return_value=True), MagicMock())
    agent.session = "a"
    agent.send = AsyncMock()
    await agent.permission(
        1,
        "session/request_permission",
        {"sessionId": "a", "options": [{"kind": "allow_always", "optionId": "ok"}]},
    )
    assert agent.send.call_args.kwargs["result"]["outcome"]["outcome"] == "cancelled"


async def test_cancel_foreground_command():
    from threading import Event
    from src.tools import command_cancel, run_command

    event = Event()
    token = command_cancel.set(event)
    try:
        task = asyncio.create_task(asyncio.to_thread(run_command, "sleep 10"))
        await asyncio.sleep(0.15)
        event.set()
        result = await asyncio.wait_for(task, 2)
        assert not result.success and result.error == "Cancelled"
    finally:
        command_cancel.reset(token)


async def test_codex_login_and_resume(monkeypatch):
    agent = ExternalAgent("codex", AsyncMock(), MagicMock())
    monkeypatch.setattr("src.external.shutil.which", lambda name: name)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock())
    agent.send = AsyncMock()
    signed_in = {"account": {"type": "chatgpt"}}
    agent.request = AsyncMock(
        side_effect=[
            {},
            {},
            {
                "loginId": "fake",
                "verificationUrl": "example.invalid",
                "userCode": "test",
            },
            signed_in,
            signed_in,
            {"thread": {"id": "first"}},
            signed_in,
            {"thread": {"id": "second"}},
            signed_in,
            {"thread": {"id": "first"}},
        ]
    )

    async def complete():
        agent.authenticated = True

    agent.receive = complete
    await agent.connect("device")
    assert agent.request.await_args_list[2].kwargs["type"] == "chatgptDeviceCode"
    await agent.new()
    await agent.new(resume=True)
    assert agent.request.await_args.args == ("thread/resume",)
    assert agent.request.await_args.kwargs["threadId"] == "first"


async def test_account_change_prevents_prompt():
    agent = ExternalAgent("codex", AsyncMock(), MagicMock())
    agent.account = {"type": "chatgpt"}
    agent.request = AsyncMock(return_value={"account": None})
    with pytest.raises(PermissionError):
        await agent.run("private", MagicMock())
    agent.request.assert_awaited_once_with("account/read")


def test_transcript_index_updates():
    app = ui(None)
    for i in range(100):
        app.add_card("assistant", "Assistant", "a\n" * 10)
    app._get_transcript_tokens()
    total = app._total_lines
    app.cards[-1].body += "line\n"
    assert len(app._ends) == 99
    app._get_transcript_tokens()
    assert app._total_lines == total + 1
    app.cards[2].collapsed = True
    app._get_transcript_tokens()
    assert app._total_lines == total + 1 - 7
    app.clear_transcript()
    assert not app._ends
