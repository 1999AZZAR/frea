"""A small, opt-in stdio MCP surface for interactive agent harnesses."""

import json
import os
from pathlib import Path
import re
import sys

from src import hela, mcp, tasks
from src.executor import ToolRegistry

DEFAULT = "hela_mitosis_get_current_time"


def selection():
    names = list(
        dict.fromkeys(
            n.strip()
            for n in os.getenv("FREA_HELA_TOOLS", DEFAULT).split(",")
            if n.strip()
        )
    )
    if len(names) > 8 or any(
        not re.fullmatch(r"hela_[a-zA-Z0-9_-]+", n) for n in names
    ):
        raise ValueError(
            "Choose up to eight exact names from frea hela tools. Wildcards are not supported."
        )
    return names


def runtime():
    spec = mcp.get_all_mcp_servers_config().get("hela-runtime")
    discovered = hela.discover_hela()
    if not discovered or spec != dict(discovered, auto=True):
        raise ValueError(
            "Select an enabled managed runtime. Check frea hela profiles and frea hela status."
        )
    return spec


def opencode_config():
    if os.getenv("OPENCODE_CONFIG_CONTENT"):
        raise ValueError(
            "OPENCODE_CONFIG_CONTENT already set. Add frea hela serve to your existing MCP config."
        )
    spec = runtime()
    launcher = Path(spec["command"][1])
    env = {
        "FREA_HELA_PREFIX": str(launcher.parents[2]),
        "FREA_HELA_PROFILE": spec["profile"],
        "FREA_HELA_TOOLS": ",".join(selection()),
    }
    env["FREA_SHARED_TASKS"] = "1" if tasks.enabled() else "0"
    if tasks.enabled():
        env["XDG_STATE_HOME"] = str(
            Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state").absolute()
        )
        env["HC_SESSION"] = os.getenv("HC_SESSION", "")
    if os.getenv("XDG_CONFIG_HOME"):
        env["XDG_CONFIG_HOME"] = os.environ["XDG_CONFIG_HOME"]
    return json.dumps(
        {
            "mcp": {
                "frea": {
                    "type": "local",
                    "command": [
                        sys.executable,
                        str(Path(__file__).with_name("main.py")),
                        "hela",
                        "serve",
                    ],
                    "environment": env,
                    "enabled": True,
                    "timeout": 125000,
                }
            },
            "permission": {"frea_*": "ask"},
        }
    )


class Bridge:
    def __init__(self, registry, names):
        tools = hela.catalog(registry)
        if not tools:
            raise ValueError("No HeLa tools available")
        missing = set(names) - tools.keys()
        if missing:
            raise ValueError("Unknown HeLa tools: " + ", ".join(sorted(missing)))
        self.allowed = {name: tools[name] for name in names}
        self.search = hela.ToolSelection([t.to_openai_schema() for t in tools.values()])

    def definitions(self):
        yield {
            "name": "search",
            "description": "Find HeLa capabilities by keyword. Only entries marked enabled are callable. Search cannot grant permissions.",
            "inputSchema": self.search.schemas()[0]["function"]["parameters"],
        }
        if tasks.enabled():
            yield {
                "name": "project_tasks",
                "description": tasks.DESCRIPTION,
                "inputSchema": tasks.SCHEMA,
            }
        for name, tool in self.allowed.items():
            yield {
                "name": name,
                "description": tool.description,
                "inputSchema": tool.parameters,
            }

    def call(self, name, args):
        if not isinstance(args, dict):
            raise ValueError("Expected object arguments")
        if name == "project_tasks" and tasks.enabled():
            result = tasks.tool(**args)
            if not result.success:
                raise ValueError(result.error)
            return result.output
        if name == "search":
            result = self.search.search(args)
            if not result.success:
                raise ValueError(result.error)
            page = json.loads(result.output)
            page["tools"] = [
                {
                    "name": key.removeprefix(hela.PREFIX),
                    "enabled": key.removeprefix(hela.PREFIX) in self.allowed,
                    "description": self.search.index[key]["function"]["description"][
                        :200
                    ],
                }
                for key in page.pop("available")
            ]
            return json.dumps(page, ensure_ascii=False)
        if name not in self.allowed:
            raise ValueError("Tool is not enabled for this harness")
        result = self.allowed[name].func(**args)
        if not result.success:
            raise ValueError(result.error or "HeLa tool failed")
        return result.output

    def reply(self, request):
        if "id" not in request:
            return None
        response = {"id": request["id"], "jsonrpc": "2.0"}
        method = request.get("method")
        params = request.get("params") or {}
        if method == "initialize":
            response["result"] = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "frea-hela", "version": "1.0.0"},
            }
        elif method == "ping":
            response["result"] = {}
        elif method == "tools/list":
            response["result"] = {"tools": list(self.definitions())}
        elif method == "tools/call":
            try:
                text = self.call(params["name"], params.get("arguments", {}))
                error = False
            except (ValueError, KeyError, TypeError) as exc:
                text, error = str(exc), True
            response["result"] = {
                "content": [{"type": "text", "text": text}],
                "isError": error,
            }
        else:
            response["error"] = {"code": -32601, "message": "Method not found"}
        return response


def serve():
    registry = ToolRegistry()
    try:
        names = selection()
        clients = mcp.load_mcp_servers({"mcp": {"hela-runtime": runtime()}})
        for client in clients.values():
            registry.register_mcp_client(client)
        bridge = Bridge(registry, names)
        for line in sys.stdin:
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise TypeError
                response = bridge.reply(request)
            except (ValueError, TypeError):
                response = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Invalid request"},
                }
            if response is not None:
                print(json.dumps(response), flush=True)
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        registry.stop_all_mcp()
