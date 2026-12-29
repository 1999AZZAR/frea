import json
import sys

import pytest

from src.mcp import get_all_mcp_servers_config, toggle_mcp_server


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("FREA_HELA_PREFIX", raising=False)
    monkeypatch.delenv("FREA_HELA_PROFILE", raising=False)
    return tmp_path


def install(home, profile="minimal", **changes):
    root = home / f"data/hela/installations/{profile}-runtime"
    script = root / "hela-mcp-ecosystem/scripts/launch.mjs"
    script.parent.mkdir(parents=True)
    script.touch()
    manifest = dict(
        format=1,
        managedBy="hela-installer",
        mode="runtime",
        transport="stdio",
        node=sys.executable,
        servers=[{"id": "hela-runtime"}],
    )
    manifest.update(changes)
    (root / ".hela-install.json").write_text(json.dumps(manifest))
    return root


def test_discover_and_toggle(home):
    assert not get_all_mcp_servers_config()
    install(home)
    spec = get_all_mcp_servers_config()["hela-runtime"]
    assert spec["enabled"] and spec["command"][-1] == "hela-runtime"
    assert not toggle_mcp_server("hela-runtime")
    assert not get_all_mcp_servers_config()["hela-runtime"]["enabled"]
    assert toggle_mcp_server("hela-runtime")
    assert not (home / "config/frea/mcp.json").exists()


def test_profile_selection(home, monkeypatch):
    root = install(home)
    install(home, "headless-server")
    assert not get_all_mcp_servers_config()
    monkeypatch.setenv("FREA_HELA_PREFIX", str(root))
    assert "hela-runtime" in get_all_mcp_servers_config()
    (root / ".hela-install.pending.json").touch()
    assert not get_all_mcp_servers_config()


def test_explicit_config_wins(home, monkeypatch):
    install(home)
    directory = home / "config/frea"
    directory.mkdir(parents=True)
    (directory / "config.json").write_text('{"mcp":{"other":{"command":"local"}}}')
    (directory / "mcp.json").write_text(
        '{"mcpServers":{"hela-runtime":{"enabled":false}}}'
    )
    specs = get_all_mcp_servers_config()
    assert not specs["hela-runtime"]["enabled"] and "other" in specs
    monkeypatch.setenv("FREA_HELA_PREFIX", "off")
    assert list(get_all_mcp_servers_config()) == ["other"]


@pytest.mark.parametrize(
    "options", [{"transport": "http"}, {"managedBy": "other"}, {"servers": []}]
)
def test_skip_unsupported_installs(home, options):
    install(home, **options)
    assert not get_all_mcp_servers_config()


def test_tool_alias_and_permission():
    from unittest.mock import Mock
    from src.executor import ToolRegistry, ToolExecutor

    client = Mock()
    client.config.name = "hela-runtime"
    client.list_tools.return_value = [
        {"name": "hela.pipe"},
        {"name": "hela_pipe"},
        {"name": "a" * 100},
    ]
    registry = ToolRegistry()
    registry.register_mcp_client(client)
    assert len(registry._tools) == 3
    assert all(len(name) <= 64 and "." not in name for name in registry._tools)
    executor = ToolExecutor(registry, confirm_fn=lambda *_: False)
    assert not executor.execute("hela-runtime_hela_pipe", {}).success
    client.call_tool.assert_not_called()
    executor.confirm_fn = lambda *_: True
    executor.execute("hela-runtime_hela_pipe", {"steps": []})
    client.call_tool.assert_called_once_with("hela.pipe", {"steps": []})


def test_stdio_runtime_skips_notifications_and_limits_environment(home, monkeypatch):
    from src.mcp import load_user_mcp_servers

    root = install(home)
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    # The fixture's manifest uses Python to run this stand-in for the launcher.
    (root / "hela-mcp-ecosystem/scripts/launch.mjs").write_text("""
import json, os, sys
assert 'OPENAI_API_KEY' not in os.environ
assert sys.argv[1] == 'hela-runtime'
for line in sys.stdin:
    request = json.loads(line)
    if 'id' in request:
        print(json.dumps({'jsonrpc':'2.0','method':'notifications/message'}))
        print(json.dumps({'jsonrpc':'2.0','id':request['id'],'result':{'tools':[{'name':'demo'}]}}), flush=True)
""")
    clients = load_user_mcp_servers()
    client = clients["hela-runtime"]
    try:
        assert client.list_tools() == [{"name": "demo"}]
    finally:
        client.stop()


def test_select_managed_profile(home, monkeypatch):
    install(home, "minimal")
    install(home, "research")
    monkeypatch.setenv("FREA_HELA_PROFILE", "research")
    assert get_all_mcp_servers_config()["hela-runtime"]["profile"] == "research"


def test_native_cli(home, monkeypatch, capsys):
    from src.hela import cli
    from unittest.mock import Mock
    from src.tools import ToolResult

    install(home)
    client = Mock()
    client.config.name = "hela-runtime"
    client.list_tools.return_value = [
        {"name": "hela.pipe", "description": "Chain steps"}
    ]
    client.call_tool.return_value = ToolResult(success=True, output="chain result")
    monkeypatch.setattr(
        "src.mcp.load_mcp_servers", lambda config: {"hela-runtime": client}
    )
    assert cli(["status"]) == 0
    assert "minimal" in capsys.readouterr().out
    assert cli(["tools", "chain"]) == 0
    assert "hela_pipe" in capsys.readouterr().out
    assert cli(["inspect", "hela_pipe"]) == 0
    assert "Chain steps" in capsys.readouterr().out
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert cli(["run", "hela_pipe"]) == 1
    client.call_tool.assert_not_called()
    monkeypatch.setattr("builtins.input", lambda _: "y")
    assert cli(["run", "hela_pipe", '{"steps":[]}']) == 0
    client.call_tool.assert_called_once_with("hela.pipe", {"steps": []})
    assert cli(["run", "hela_pipe", "[]"]) == 1
    assert cli(["--hela-profile", "missing", "status"]) == 1
    assert cli(["status"]) == 0


async def test_native_picker_and_rejection(home):
    from unittest.mock import AsyncMock, Mock
    from src.agent import AgentLoop
    from src.tui import OpenCodeREPL, OpenCodeTUI
    from src.executor import ToolRegistry, ToolExecutor

    install(home)
    registry = ToolRegistry()
    client = Mock()
    client.config.name = "hela-runtime"
    client.list_tools.return_value = [
        {"name": "hela.pipe", "description": "Chain steps"}
    ]
    registry.register_mcp_client(client)
    ui = OpenCodeTUI(
        OpenCodeREPL(AgentLoop(Mock(), ToolExecutor(registry, auto_approve=True)))
    )
    ui.show_dialog = AsyncMock(return_value="hela_pipe")
    await ui.dispatch("/hela tools")
    assert ui.input_buffer.text == "/hela run hela_pipe {}"
    ui.show_dialog = AsyncMock(return_value=False)
    await ui.dispatch(ui.input_buffer.text)
    client.call_tool.assert_not_called()
    assert ui.cards[-1].body == "Call declined"


def test_discovery_is_turn_local_and_requires_approval():
    from unittest.mock import Mock
    from src.agent import AgentLoop, ModelResponse, ToolCall
    from src.executor import ToolRegistry, ToolExecutor
    from src.hela import PREFIX, PROBE

    registry = ToolRegistry()
    client = Mock()
    client.config.name = "hela-runtime"
    client.list_tools.return_value = [{"name": PROBE}, {"name": "hela_genome_example"}]
    registry.register_mcp_client(client)
    provider = Mock()
    provider.generate.side_effect = [
        ModelResponse(
            tool_calls=[ToolCall("a", "hela_search", {"query": "list mcp servers"})]
        ),
        ModelResponse(tool_calls=[ToolCall("b", PREFIX + PROBE, {})]),
        ModelResponse("declined"),
        ModelResponse("new turn"),
    ]
    approve = Mock(return_value=False)
    agent = AgentLoop(provider, ToolExecutor(registry, confirm_fn=approve))
    assert agent.run("check").success
    assert agent.run("another").success

    def names(i):
        return {
            item["function"]["name"]
            for item in provider.generate.call_args_list[i].kwargs["tools"]
        }

    assert names(0) == names(3) == {"hela_search"}
    assert names(1) == {"hela_search", PREFIX + PROBE}
    approve.assert_called_once_with(PREFIX + PROBE, {})
    client.call_tool.assert_not_called()


def test_discovery_pages():
    from src.hela import ToolSelection

    selection = ToolSelection(
        [
            {"function": {"name": f"hela-runtime_hela_test_{i}", "description": "test"}}
            for i in range(12)
        ]
    )
    first = json.loads(selection.search({"query": "test"}).output)
    assert len(first["available"]) == 8
    second = json.loads(
        selection.search({"query": "test", "offset": first["next_offset"]}).output
    )
    assert len(second["available"]) == 4
    assert not set(first["available"]).intersection(second["available"])
    assert not selection.search({"query": False}).success


@pytest.mark.parametrize("success", [True, False])
def test_doctor_redacts_payload(home, monkeypatch, capsys, success):
    from unittest.mock import Mock
    from src.hela import cli, PROBE
    from src.tools import ToolResult

    install(home)
    client = Mock()
    client.config.name = "hela-runtime"
    client.list_tools.return_value = [{"name": PROBE}]
    client.call_tool.return_value = ToolResult(
        success=success,
        output="private detail",
        error=None if success else "private error",
    )
    monkeypatch.setattr(
        "src.mcp.load_mcp_servers", lambda config: {"hela-runtime": client}
    )
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert cli(["doctor"]) == 1
    client.call_tool.assert_not_called()
    monkeypatch.setattr("builtins.input", lambda _: "y")
    assert cli(["doctor"]) == int(not success)
    client.call_tool.assert_called_once_with(PROBE, {})
    output = capsys.readouterr().out
    assert "private" not in output
    assert ("Mitosis responded" in output) == success
