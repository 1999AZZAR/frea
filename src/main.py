"""Modernized entrypoint for Frea CLI and interactive TUI harness."""

# ruff: noqa: E402
import os
import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SRC_DIR.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(1, str(_SRC_DIR))

from src.agent import AgentLoop
from src.cli import CLIConfig
from src.commands import SessionState
from src.config import load_frea_config
from src.executor import ToolExecutor
from src.providers import get_provider
from src.runner import run_cli
from src.tui import InteractiveREPL


def make_executor(config, auto_approve, settings=None):
    from src.herdr import Coordinator
    from src.executor import ToolRegistry

    try:
        coordinator = Coordinator(settings, config.templates)
    except ValueError as exc:
        raise SystemExit(f"Invalid coordinator configuration: {exc}") from exc
    if config.hela_profile:
        from src.mcp import get_all_mcp_servers_config

        os.environ["FREA_HELA_PROFILE"] = config.hela_profile
        spec = get_all_mcp_servers_config().get("hela-runtime", {})
        if not spec.get("enabled") or spec.get("profile") != config.hela_profile:
            raise SystemExit("HeLa profile unavailable. Run frea hela profiles.")
    registry = ToolRegistry.with_defaults(coordinator=coordinator)
    executor = ToolExecutor(registry, auto_approve=auto_approve is True)
    if config.mode:
        executor.set_mode(config.mode)
    elif not auto_approve and coordinator.templates and config.templates is not None:
        executor.set_mode("coordinator")
    if not coordinator.templates and (
        config.mode == "coordinator"
        or coordinator.explicit
        or coordinator.reason == "HC template discovery failed"
    ):
        print(f"Frea · {coordinator.reason}. Using local tools.", file=sys.stderr)
        if executor.mode == "coordinator":
            executor.set_mode("ask")
    if executor.mode != "ask":
        print(
            f"Frea · {executor.mode.upper()} · {executor.mode_description}",
            file=sys.stderr,
        )
    if config.hela_profile:
        from src.hela import report

        try:
            report(executor.registry)
        except ValueError as exc:
            executor.registry.stop_all_mcp()
            raise SystemExit(str(exc)) from exc
    return executor


def headless_run(config: CLIConfig) -> int:
    frea_cfg = load_frea_config(config.config_path)
    model_name = config.model or frea_cfg.get("model") or "kilo-auto/free"
    auto_approve = config.yes or frea_cfg.get("auto_approve", False)

    provider = get_provider(model_name)

    executor = make_executor(config, auto_approve, frea_cfg.get("coordinator"))
    agent = AgentLoop(provider=provider, executor=executor)
    try:
        result = agent.run(config.prompt)
    finally:
        executor.registry.stop_all_mcp()
    print(result.final_answer)
    return 0 if result.success else 1


def interactive_run(config: CLIConfig) -> int:
    frea_cfg = load_frea_config(config.config_path)
    model_name = config.model or frea_cfg.get("model") or "kilo-auto/free"
    auto_approve = config.yes or frea_cfg.get("auto_approve", False)

    provider = get_provider(model_name)

    executor = make_executor(config, auto_approve, frea_cfg.get("coordinator"))
    agent = AgentLoop(provider=provider, executor=executor)
    session = SessionState(current_model=model_name)
    repl = InteractiveREPL(agent_loop=agent, session=session)
    try:
        return repl.run_repl()
    finally:
        executor.registry.stop_all_mcp()


def main() -> int:
    if sys.argv[1:2] in (["spawn"], ["split"], ["harness"]):
        from src.workspace import cli

        return cli(sys.argv[1], sys.argv[2:])
    if sys.argv[1:2] == ["tasks"]:
        from src.tasks import cli

        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["agents"]:
        from src.herdr import cli

        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["persona"]:
        from src.config import get_config_dir
        from src.persona import persona_status, seed_persona

        if len(sys.argv) != 2:
            raise SystemExit("Usage: frea persona")
        if not os.getenv("FREA_PERSONA_DIR"):
            try:
                seed_persona(get_config_dir() / "persona")
            except OSError:
                pass
        print(persona_status())
        return 0
    if sys.argv[1:2] == ["hela"]:
        from src.hela import cli

        return cli(sys.argv[2:])
    return run_cli(
        interactive_handler=interactive_run,
        headless_handler=headless_run,
    )


if __name__ == "__main__":
    sys.exit(main())
