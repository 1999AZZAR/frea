import json
from unittest.mock import Mock

import pytest

from src import hela_bridge as bridge, workspace
from src.executor import ToolDefinition, ToolRegistry
from src.tools import ToolResult


def test_search_never_grants_execution():
    registry = ToolRegistry()
    invoke = Mock(return_value=ToolResult(success=True, output="ok"))
    for name in (bridge.DEFAULT, "hela_sensitive"):
        registry.register(
            ToolDefinition("hela-runtime_" + name, name, {"type": "object"}, invoke)
        )
    server = bridge.Bridge(registry, [bridge.DEFAULT])
    assert [row["name"] for row in server.definitions()] == ["search", bridge.DEFAULT]
    result = json.loads(server.call("search", {"query": "sensitive"}))
    assert result["tools"][0]["enabled"] is False
    denied = server.reply(
        {"id": 1, "method": "tools/call", "params": {"name": "hela_sensitive"}}
    )
    assert denied["result"]["isError"]
    invoke.assert_not_called()
    assert server.call(bridge.DEFAULT, {"timezone": "UTC"}) == "ok"
    invoke.assert_called_once_with(timezone="UTC")
    assert server.reply({"method": "notifications/initialized"}) is None
    with pytest.raises(ValueError):
        bridge.Bridge(registry, ["unknown"])


def test_exact_names_only(monkeypatch):
    monkeypatch.setenv("FREA_HELA_TOOLS", "")
    assert bridge.selection() == []
    for invalid in ("hela_*", "other", ",".join(f"hela_{n}" for n in range(9))):
        monkeypatch.setenv("FREA_HELA_TOOLS", invalid)
        with pytest.raises(ValueError):
            bridge.selection()


def test_managed_only(monkeypatch):
    spec = {
        "profile": "minimal",
        "command": ["node", "/test/repo/scripts/launch.mjs"],
        "enabled": True,
    }
    monkeypatch.setattr(bridge.hela, "discover_hela", lambda: spec)
    for config in (
        {},
        dict(spec, auto=True, enabled=False),
        dict(spec, auto=True, env={"KEY": "secret"}),
    ):
        monkeypatch.setattr(
            bridge.mcp, "get_all_mcp_servers_config", lambda: {"hela-runtime": config}
        )
        with pytest.raises(ValueError):
            bridge.runtime()


def test_injection_is_per_pane(monkeypatch):
    monkeypatch.delenv("OPENCODE_CONFIG_CONTENT", raising=False)
    monkeypatch.delenv("FREA_HELA_TOOLS", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "secret-value")
    monkeypatch.setattr(
        bridge,
        "runtime",
        lambda: {
            "command": ["node", "/x/repo/scripts/launch.mjs"],
            "profile": "minimal",
        },
    )
    monkeypatch.setattr(workspace, "interactive", lambda: None)
    monkeypatch.setattr(workspace.shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setattr(workspace.herdr, "executable", lambda: "hc")
    launch = Mock(side_effect=[{"address": "t1"}, {"address": "t2"}])
    monkeypatch.setattr(workspace.herdr, "_request", launch)
    monkeypatch.setattr(workspace, "tile", Mock(return_value=0))
    workspace.workspace(["opencode+hela", "opencode"])
    first, second = launch.call_args_list
    assert "OPENCODE_CONFIG_CONTENT" not in str(second)
    assert "secret-value" not in str(first)
    config = json.loads(first.args[-2].split("=", 1)[1])
    assert config["permission"] == {"frea_*": "ask"}
    assert config["mcp"]["frea"]["environment"]["FREA_HELA_TOOLS"] == bridge.DEFAULT
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", "{}")
    with pytest.raises(ValueError):
        bridge.opencode_config()


def test_project_pane_discovery(monkeypatch):
    monkeypatch.setattr(workspace.herdr, "executable", lambda: "hc")
    ls = Mock(
        return_value={
            "terminals": [
                {"address": "t1", "state": "live", "agent": "bash"},
                {"address": "t2", "state": "finished"},
            ]
        }
    )
    monkeypatch.setattr(workspace.herdr, "_request", ls)
    assert workspace.live_panes() == {"t1": "bash"}
    ls.assert_called_once_with(
        "ls",
        "--label",
        workspace.herdr.project_label(),
        "--label",
        "frea_view=interactive",
    )


def test_search_ignores_runtime_prefix():
    registry = ToolRegistry()
    for name in (bridge.DEFAULT, "hela_mitosis_other"):
        registry.register(
            ToolDefinition("hela-runtime_" + name, name, {"type": "object"}, Mock())
        )
    server = bridge.Bridge(registry, [bridge.DEFAULT])
    for query in ("mitosis time", "hela-runtime_" + bridge.DEFAULT):
        result = json.loads(server.call("search", {"query": query}))
        assert result["matches"] == 1
        assert result["tools"][0]["enabled"] is True
