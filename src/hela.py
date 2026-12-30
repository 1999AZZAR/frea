"""Discover one managed HeLa stdio runtime without changing client files."""

import json
import os
from pathlib import Path


def installations():
    override = os.environ.get("FREA_HELA_PREFIX")
    if override == "off":
        return []
    if override:
        roots = [Path(override).expanduser()]
    else:
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        if not data.is_absolute():
            return []
        base = data / "hela/installations"
        roots = sorted(base.glob("*-runtime"))

    matches = []
    for prefix in roots:
        if not prefix.is_absolute() or prefix.is_symlink():
            continue
        launcher = prefix / "hela-mcp-ecosystem/scripts/launch.mjs"
        try:
            if not launcher.is_file() or not launcher.resolve().is_relative_to(
                prefix.resolve()
            ):
                continue
            if any(prefix.glob(".hela-*.pending.json")):
                continue
            manifest = json.loads(
                (prefix / ".hela-install.json").read_text(encoding="utf-8")
            )
            if not isinstance(manifest, dict):
                continue
            if (
                manifest.get("managedBy") != "hela-installer"
                or manifest.get("format") != 1
            ):
                continue
            if (
                manifest.get("mode") != "runtime"
                or manifest.get("transport", "stdio") != "stdio"
            ):
                continue
            servers = manifest.get("servers")
            if not isinstance(servers, list) or not any(
                isinstance(s, dict) and s.get("id") == "hela-runtime" for s in servers
            ):
                continue
            node = Path(manifest["node"])
            if (
                not node.is_absolute()
                or not node.is_file()
                or not os.access(node, os.X_OK)
            ):
                continue
        except (OSError, ValueError, KeyError, TypeError, RuntimeError):
            continue
        matches.append(
            {
                "profile": manifest.get(
                    "profile", prefix.name.removesuffix("-runtime")
                ),
                "workspace": manifest.get("workspace", "unknown"),
                "type": "local",
                "command": [str(node), str(launcher), "hela-runtime"],
                "enabled": True,
            }
        )
    return matches


def discover_hela():
    matches = installations()
    profile = os.environ.get("FREA_HELA_PROFILE")
    if profile:
        matches = [item for item in matches if item["profile"] == profile]
    # Never silently select a more privileged profile.
    return matches[0] if len(matches) == 1 else None


PREFIX = "hela-runtime_"


def catalog(registry, query=""):
    return {
        name.removeprefix(PREFIX): tool
        for name, tool in registry._tools.items()
        if name.startswith(PREFIX)
        and query.removeprefix(PREFIX).lower()
        in (name.removeprefix(PREFIX) + " " + tool.description).lower()
    }


def report(registry, action="status", query=""):
    from src.mcp import get_all_mcp_servers_config

    if action == "profiles":
        rows = [f"{item['profile']} · {item['workspace']}" for item in installations()]
        return "\n".join(rows) or "No managed runtime found. See https://hela.my.id/"
    spec = get_all_mcp_servers_config().get("hela-runtime")
    if not spec:
        if os.environ.get("FREA_HELA_PREFIX") == "off":
            raise ValueError("HeLa disabled by FREA_HELA_PREFIX")
        if len(installations()) > 1:
            raise ValueError(
                "Choose one runtime with --hela-profile NAME or FREA_HELA_PREFIX"
            )
        raise ValueError("HeLa runtime unavailable. See https://hela.my.id/")
    if not spec["enabled"]:
        raise ValueError("HeLa disabled · enable hela-runtime in /mcp")
    tools = catalog(registry)
    if not tools or not any(
        c.config.name == "hela-runtime" and c.is_connected()
        for c in registry._mcp_clients
    ):
        raise ValueError(
            "HeLa not connected · check your stdio launcher and run HeLa doctor"
        )
    if action == "route":
        if not query.strip():
            raise ValueError("Use /hela route TASK")
        names = ToolSelection(
            [tool.to_openai_schema() for tool in tools.values()]
        ).route(query)
        return "Suggested · " + (
            ", ".join(names) or "No confident match · use hela_search"
        )
    if action == "tools":
        matches = catalog(registry, query)
        if not matches:
            raise ValueError("No matching HeLa tools")
        return "\n".join(sorted(matches))
    if action == "inspect":
        if query not in tools:
            raise ValueError("Choose a tool from hela tools")
        tool = tools[query]
        return (
            tool.description
            + "\n"
            + json.dumps(tool.parameters, indent=2, ensure_ascii=False)
        )
    if action != "status":
        raise ValueError(
            "HeLa commands: status, profiles, tools [filter], route TASK, inspect NAME, run NAME JSON"
        )
    groups = {}
    for name in tools:
        cell = name.removeprefix("hela_").split("_")[0]
        groups[cell] = groups.get(cell, 0) + 1
    profile = spec.get("profile", "custom")
    return (
        f"HeLa · {profile} · connected · {len(tools)} tools\n"
        f"Project  {Path.cwd()}\nRuntime  {spec.get('workspace', 'managed externally')}\n"
        + "  ".join(f"{key} ({count})" for key, count in sorted(groups.items()))
    )


def parse_call(registry, text):
    name, _, payload = text.partition(" ")
    if name not in catalog(registry):
        raise ValueError("Unknown HeLa tool. Use hela tools to find its name.")
    args = json.loads(payload or "{}")
    if not isinstance(args, dict):
        raise ValueError("Tool arguments must be a JSON object")
    return PREFIX + name, args


def cli(argv):
    if argv == ["serve"]:
        from src.hela_bridge import serve

        return serve()
    import argparse
    import sys
    from src.executor import ToolRegistry, ToolExecutor
    from src.mcp import get_all_mcp_servers_config, load_mcp_servers

    parser = argparse.ArgumentParser(
        prog="frea hela",
        description="Use HeLa directly without a model. Run frea hela serve for filtered stdio MCP.",
    )
    parser.add_argument("--hela-profile", metavar="NAME")
    parser.add_argument(
        "action",
        nargs="?",
        default="status",
        choices=["status", "doctor", "profiles", "tools", "route", "inspect", "run"],
    )
    parser.add_argument("name", nargs="?", default="")
    parser.add_argument("arguments", nargs="?")
    args = parser.parse_args(argv)
    if args.arguments is not None and args.action != "run":
        parser.error("Only run accepts JSON arguments")
    previous = os.environ.get("FREA_HELA_PROFILE")
    if args.hela_profile:
        os.environ["FREA_HELA_PROFILE"] = args.hela_profile
    registry = ToolRegistry()
    try:
        if args.action != "profiles":
            spec = get_all_mcp_servers_config().get("hela-runtime")
            if args.hela_profile and (
                not spec or spec.get("profile") != args.hela_profile
            ):
                raise ValueError("HeLa profile unavailable. Run frea hela profiles.")
            if spec:
                clients = load_mcp_servers({"mcp": {"hela-runtime": spec}})
                for client in clients.values():
                    registry.register_mcp_client(client)
        if args.action == "doctor":
            summary, name = doctor_target(registry)
            print(summary)
            payload = {}
        elif args.action != "run":
            print(report(registry, args.action, args.name))
            return 0
        else:
            name, payload = parse_call(
                registry, args.name + " " + (args.arguments or "{}")
            )
        if not sys.stdin.isatty():
            raise ValueError("Tool execution requires interactive confirmation")

        def confirm(tool, params):
            print(tool, json.dumps(params, indent=2))
            return input("Allow once? [y/N] ").strip().lower() in ("y", "yes")

        result = ToolExecutor(registry, confirm_fn=confirm).execute(name, payload)
        if args.action == "doctor" and result.error != "Execution rejected by user.":
            print(doctor_result(result))
        else:
            print(result.output if result.success else result.error)
        return 0 if result.success else 1
    except (ValueError, EOFError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        if previous is None:
            os.environ.pop("FREA_HELA_PROFILE", None)
        else:
            os.environ["FREA_HELA_PROFILE"] = previous
        registry.stop_all_mcp()


PROBE = "hela_mitosis_list_mcp_servers"


def doctor_target(registry):
    summary = report(registry)
    if PROBE not in catalog(registry):
        raise ValueError(
            "Runtime connected but the Mitosis diagnostic tool is unavailable"
        )
    return summary, PREFIX + PROBE


def doctor_result(result):
    if result.success:
        return "Mitosis responded. Other cells have not been tested."
    return (
        "Mitosis check failed. Check write access to the HeLa data and workspace "
        "directories, then run the installer doctor. No diagnostic payload displayed."
    )


class ToolSelection:
    """Expose a small window of HeLa schemas per model turn."""

    def __init__(self, schemas):
        self.base = []
        self.index = {}
        self.selected = []
        for schema in schemas:
            name = schema["function"]["name"]
            if name.startswith(PREFIX):
                self.index[name] = schema
            else:
                self.base.append(schema)

    def route(self, prompt):
        """Preload a bounded set of capabilities. Execution still goes through ToolExecutor."""
        import re

        text = " " + re.sub(r"[^a-z0-9]+", " ", prompt.casefold()).strip() + " "
        # Curated high-confidence intents avoid advertising broad dispatchers or writes.
        intents = {
            "mitosis_get_current_time": (
                "current time",
                "what time",
                "jam berapa",
                "waktu sekarang",
            ),
            "mitosis_convert_time": (
                "convert time",
                "convert timezone",
                "konversi waktu",
                "konversi jam",
            ),
            "mitosis_list_mcp_servers": (
                "list mcp servers",
                "daftar server mcp",
                "status mcp",
            ),
            "mitosis_list_skills": ("list skills", "daftar skill"),
            "genome_analyze_git_changes": (
                "analyze git changes",
                "analisis perubahan git",
            ),
            "genome_list_missions": ("list missions", "daftar misi"),
            "genome_search_nodes": ("search memory", "cari memori"),
            "enzyme_wikipedia_search": ("wikipedia",),
            "enzyme_academic_search": (
                "academic search",
                "research papers",
                "cari jurnal",
                "paper ilmiah",
            ),
            "enzyme_fact_checker": ("fact check", "cek fakta"),
            "enzyme_content_summarizer": ("summarize article", "ringkas artikel"),
            "enzyme_google_search": ("search the web", "web search", "cari di web"),
        }
        explicit = re.findall(r"\bhela_[a-z0-9_]+\b", prompt.casefold())
        candidates = explicit + [
            "hela_" + key
            for key, phrases in intents.items()
            if any(" " + phrase + " " in text for phrase in phrases)
        ]
        self.selected = list(
            dict.fromkeys(PREFIX + n for n in candidates if PREFIX + n in self.index)
        )[:3]
        return [n.removeprefix(PREFIX) for n in self.selected]

    def schemas(self):
        return (
            self.base
            + [
                {
                    "type": "function",
                    "function": {
                        "name": "hela_search",
                        "description": "Find HeLa tools by keyword or cell (mitosis, genome, enzyme). Matching tools become callable on the next step. Use offset for more.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "query": {"type": "string"},
                                "offset": {"type": "integer", "minimum": 0},
                            },
                            "required": ["query"],
                            "additionalProperties": False,
                        },
                    },
                }
            ]
            + [self.index[name] for name in self.selected]
        )

    def search(self, args):
        from src.tools import ToolResult

        query = args.get("query")
        offset = args.get("offset", 0)
        if not isinstance(query, str) or type(offset) is not int or offset < 0:
            return ToolResult(
                success=False,
                error="Use a string query and a non-negative integer offset",
            )
        query = query.strip().casefold().removeprefix(PREFIX)
        words = query.replace("_", " ").split()
        hits = []
        for name, schema in self.index.items():
            text = (
                name.removeprefix(PREFIX) + " " + schema["function"]["description"]
            ).casefold()
            if all(word in text for word in words):
                hits.append(name)

        def rank(name):
            short = name.removeprefix(PREFIX).casefold()
            return (short != query, -sum(word in short for word in words), short)

        hits.sort(key=rank)
        self.selected = hits[offset : offset + 8]
        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "matches": len(hits),
                    "available": self.selected,
                    "next_offset": offset + 8 if offset + 8 < len(hits) else None,
                }
            ),
        )
