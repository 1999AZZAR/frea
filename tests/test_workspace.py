import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, MagicMock

import pytest

from src import herdr, sessions
from src.agent import AgentLoop
from src.display import footer
from src.executor import ToolExecutor, ToolRegistry
from src.providers import OpenAIProvider
from src.tui import OpenCodeREPL, OpenCodeTUI
from src.usage import Usage


def ui():
    return OpenCodeTUI(OpenCodeREPL(AgentLoop(Mock(), ToolExecutor(ToolRegistry()))))


@pytest.mark.asyncio
async def test_snapshot_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    first = ui()
    first.session.record_turn("hello", "halo")
    await first.dispatch("/save weekend")
    assert sessions.names() == ["weekend"]
    file = sessions.directory() / "weekend.json"
    assert file.stat().st_mode & 0o777 == 0o600
    for name in ["../bad", "weekend"]:
        with pytest.raises(ValueError):
            sessions.save(name, first.session)
    second = ui()
    second.session.record_turn("new", "answer")
    second.show_dialog = AsyncMock(side_effect=[False, "weekend", True])
    await second.dispatch("/sessions weekend")
    assert second.session.last_response == "answer"
    await second.dispatch("/sessions")
    assert second.session.history == first.session.history
    await second.dispatch("/resume")
    assert second.session.last_response == "answer"
    file.write_text(file.read_text().replace('"user"', '"system"'))
    with pytest.raises(ValueError):
        sessions.load("weekend")
    monkeypatch.chdir(tmp_path)
    assert not sessions.names()


def test_usage_stream_final_chunk_and_partial_coverage():
    provider = OpenAIProvider.__new__(OpenAIProvider)
    provider.model = "demo"
    provider.client = MagicMock()
    provider.on_delta = Mock()
    provider.cancelled = asyncio.Event()
    create = provider.client.chat.completions.create
    delta = SimpleNamespace(content="hi", tool_calls=[])
    create.return_value.__enter__.return_value = iter(
        [
            SimpleNamespace(choices=[SimpleNamespace(delta=delta)]),
            SimpleNamespace(
                choices=[],
                usage=SimpleNamespace(prompt_tokens=8, completion_tokens=2, cost=0.005),
            ),
        ]
    )
    agent = AgentLoop(provider, ToolExecutor(ToolRegistry()))
    assert agent.run("hello").final_answer == "hi"
    assert create.call_args.kwargs["stream_options"]["include_usage"]
    assert "8 in · 2 out" in agent.usage.summary()
    assert "$0.005000" in agent.usage.summary()
    agent.usage.record(None)
    line = "".join(value for _, value in footer(120, "demo", "Idle", 2, agent.usage))
    assert "10+ tok" in line and "$" not in line
    assert "1/2 responses" in agent.usage.summary()
    assert "unavailable" in Usage().summary()


def test_routing_respects_allowlist_and_ties():
    assert (
        herdr.suggest_template("tolong riset ini", ["researcher", "reviewer"])
        == "researcher"
    )
    assert not herdr.suggest_template("review this", ["coder"])
    assert not herdr.suggest_template("review and fix", ["reviewer", "coder"])


@pytest.mark.asyncio
async def test_live_agent_picker(monkeypatch):
    app = ui()
    first = {"template": "reviewer", "status": "working"}
    second = dict(first, status="idle")
    listing = Mock(side_effect=[{"t2": first}, {"t1": first, "t2": second}])
    monkeypatch.setattr(herdr, "project_terminals", listing)
    monkeypatch.setattr(herdr, "installed_templates", lambda: {})
    changed = asyncio.Event()
    original = asyncio.sleep

    async def tick(delay):
        await original(0)
        if listing.call_count >= 2:
            changed.set()
            await asyncio.Future()

    monkeypatch.setattr(asyncio, "sleep", tick)

    async def inspect(popup):
        popup._apply_filter("reviewer")
        await asyncio.wait_for(changed.wait(), 2)
        selected = popup._filtered[popup._cursor]
        assert selected.value == ("read", "t2")
        assert selected.description == "idle"
        return None

    app.show_dialog = inspect
    await app.agent_picker()
    assert listing.call_count == 2
