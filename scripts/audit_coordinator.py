"""Offline diagnostic observations. Run with python -m scripts.audit_coordinator."""

from unittest.mock import patch, Mock
import os
import tempfile
import time
import statistics
from prompt_toolkit.utils import get_cwidth
from src import herdr, providers
from src.agent import AgentLoop, ToolCall, ModelResponse
from src.executor import ToolRegistry, ToolExecutor
from src.tui import OpenCodeREPL, OpenCodeTUI
from src.display import footer, welcome


def fixture(settings=None):
    backend = herdr.Coordinator(settings)
    registry = ToolRegistry.with_defaults(False, False, coordinator=backend)
    executor = ToolExecutor(registry, auto_approve=True)
    loop = AgentLoop(Mock(), executor, system_prompt="Offline")
    repl = OpenCodeREPL(loop)
    loop.on_tool_call = loop.on_tool_result = None
    return backend, loop, repl


def probe():
    b, agent, repl = fixture()
    for name in (
        "openai/gpt-4o",
        "google/gemini-2.5-flash",
        "gpt-4o",
        "openrouter/auto",
        "kilo/auto",
        "zen/abc",
    ):
        startup = providers.get_provider(name)
        repl._switch_model(name)
        print(
            "provider",
            name,
            type(startup).__name__,
            type(agent.provider).__name__,
            agent.provider.model,
        )
    import io

    source = io.StringIO("/yolo off\n/mode ask\n/exit\n")
    sink = io.StringIO()
    code = repl.run_repl(source, sink)
    print(
        "pipe exit",
        code,
        "policy",
        agent.executor.mode,
        "unknown",
        sink.getvalue().count("Unknown command"),
    )
    for cmd in ("/yolo off", "/mode ask", "/usage", "/agents status"):
        print("pipe", cmd, repl.handle_input(cmd)[1], agent.executor.mode)
    b.workers["reviewer"] = "t1"
    repl.session.record_turn("old", "old")
    repl.handle_input("/new")
    print("after new", len(repl.session.history), b.workers)
    repl.handle_input("/model gpt-4o")
    print("after model", b.workers)
    with patch.object(
        herdr,
        "_launch",
        return_value={
            "address": "t2",
            "first_message": {"sent": True},
            "wait": {"reason": "status", "status": "idle"},
            "output": "NEW TURN",
        },
    ), patch.object(
        herdr,
        "project_terminals",
        return_value={"t1": {"template": "reviewer", "status": "idle"}},
    ), patch.object(
        herdr,
        "_request",
        side_effect=[
            {"started": True, "wait": {"reason": "status", "status": "idle"}},
            {"text": "OLD TURN\nNEW TURN"},
        ],
    ):
        agent.executor.confirm_fn = Mock(return_value=True)
        agent.provider = Mock()
        agent.provider.generate.return_value = ModelResponse("summary")
        agent.run("/coordinate @reviewer look again")
        report = agent.provider.generate.call_args.args[0][-1]["content"]
        print("old text reaches next provider", "OLD TURN" in report)
    reg = agent.executor.registry
    client = Mock()
    client.config.name = "delegate"
    client.list_tools.return_value = [{"name": "search"}]
    reg.register_mcp_client(client)
    before = set(reg._tools)
    reg.reload_mcp({})
    print("removed by MCP reload", sorted(before - set(reg._tools)))

    b, agent, _ = fixture()
    with patch.object(
        herdr,
        "_launch",
        return_value={
            "address": "t5",
            "first_message": {"sent": True},
            "wait": {"reason": "timeout", "status": "working"},
        },
    ) as launch:
        for _ in range(2):
            print(
                "timeout",
                agent.run("/coordinate @reviewer audit").success,
                launch.call_count,
            )
    b, agent, _ = fixture()
    agent.provider.generate.return_value = ModelResponse("local response")
    with patch.object(herdr, "_launch") as launch:
        agent.run("Review current changes")
        print("ordinary prompt launches", launch.call_count)
    b, agent, _ = fixture({"turn_tokens": 10})
    agent.provider.generate.return_value = ModelResponse(
        "summary", usage={"prompt_tokens": 15, "completion_tokens": 5}
    )
    with patch.object(
        herdr,
        "_launch",
        return_value={
            "address": "t1",
            "first_message": {"sent": True},
            "wait": {"reason": "status", "status": "idle"},
            "output": "report",
        },
    ) as launch:
        result = agent.run("/coordinate @reviewer audit")
        print(
            "budget",
            result.success,
            agent.usage.inputs + agent.usage.outputs,
            launch.call_count,
        )
    b, agent, _ = fixture({"reuse": False})
    with patch.object(
        herdr,
        "_launch",
        return_value={
            "address": "t2",
            "first_message": {"sent": True},
            "wait": {"reason": "status", "status": "idle"},
            "output": "ok",
        },
    ) as launch:
        agent.provider.generate.side_effect = [
            ModelResponse(
                tool_calls=[
                    ToolCall(
                        "a", "delegate_agent", {"template": "reviewer", "task": "same"}
                    )
                ]
            ),
            ModelResponse("summary"),
        ]
        print(
            "explicit repeated",
            agent.run("/coordinate @reviewer same").success,
            launch.call_count,
        )


def ui_probe():
    import io

    _, _, repl = fixture()
    for lines in [1, 2, 3]:
        ui = OpenCodeTUI(repl)
        c = ui.add_card(
            "tool", "delegate_agent", "test result\n" * lines, collapsed=True
        )
        c.finish_tool(c.body, True)
        print(
            "tool lines",
            lines,
            "click",
            ui.toggle_card(c.id),
            "expanded",
            not c.collapsed,
        )
    from src.tools import JobRegistry

    registry = JobRegistry()
    proc = Mock(stdout=io.BytesIO((b"x" * 128 + b"\n") * 4096), returncode=0)
    job = registry.register("simulated", proc)
    for _ in range(100):
        if registry._jobs[job].exit_code is not None:
            break
        time.sleep(0.01)
    print("retained job characters", len(registry.get_status(job)["output"]))
    bad = []
    for h in range(10, 41):
        for w in range(32, 161):
            home = "".join(
                t[1] for t in welcome(w, h, "長" * 80, 87, hc=True, delegated=3)
            )
            lines = home.splitlines()
            if len(lines) > h - 4 or max(map(get_cwidth, lines)) >= w:
                bad.append((w, h, len(lines)))
    print(
        "welcome layout test mismatches",
        len(bad),
        sorted(set(h for w, h, n in bad)),
        bad[:1],
    )
    for n in (100, 1000, 10000):
        ui = OpenCodeTUI(repl)
        for i in range(n):
            ui.add_card("assistant", "Frea", (str(i) + "\n") * 20)
        ui._get_transcript_tokens()
        samples = []
        for _ in range(50):
            t = time.perf_counter()
            ui._get_transcript_tokens()
            samples.append(1000 * (time.perf_counter() - t))
        print(
            "cards",
            n,
            "median/p95 ms",
            round(statistics.median(samples), 2),
            round(sorted(samples)[47], 2),
        )
    print(
        "footer",
        [
            (
                w,
                "".join(
                    t[1]
                    for t in footer(
                        w, "openrouter/auto", "COORDINATOR · Delegating", 87
                    )
                ),
            )
            for w in (32, 40, 56, 80)
        ],
    )


def main():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(
        os.environ,
        {"HOME": tmp, "XDG_CONFIG_HOME": tmp, "FREA_HC_TEMPLATES": "reviewer,coder"},
        clear=True,
    ), patch.object(herdr, "executable", return_value="hc"), patch.object(
        herdr, "installed_templates", return_value={"reviewer": "", "coder": ""}
    ), patch("openai.OpenAI"), patch.object(
        providers, "get_vault_secret", return_value=None
    ), patch.object(herdr, "_request", side_effect=ValueError("offline")):
        probe()
        ui_probe()


if __name__ == "__main__":
    main()
