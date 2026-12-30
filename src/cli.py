"""CLI argument parsing and configuration for Frea."""

from dataclasses import dataclass
import argparse
from typing import Optional, Sequence


@dataclass
class CLIConfig:
    prompt: Optional[str] = None
    model: Optional[str] = None
    yes: bool = False
    config_path: Optional[str] = None
    hela_profile: Optional[str] = None
    mode: Optional[str] = None
    templates: Optional[str] = None

    @property
    def is_interactive(self) -> bool:
        return self.prompt is None


def parse_args(argv: Optional[Sequence[str]] = None) -> CLIConfig:
    """Parse command line arguments into a CLIConfig object."""
    parser = argparse.ArgumentParser(
        prog="frea",
        description="Frea — A personal AI orchestrator that coordinates models, tools, and agents through a unified persona.",
        epilog="Commands: frea persona, frea hela --help, frea agents --help, frea tasks --help, frea harness, frea spawn NAME, frea split NAME NAME.",
    )
    parser.add_argument(
        "-p",
        "--prompt",
        "--run",
        dest="prompt",
        help="Run prompt in non-interactive batch mode and exit",
        default=None,
    )
    parser.add_argument(
        "-m",
        "--model",
        dest="model",
        help="Target AI model identifier (default: from ~/.config/frea/config.json or openrouter/auto)",
        default=None,
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--ask",
        action="store_const",
        dest="mode",
        const="ask",
        help="Require normal approvals even when auto_approve is configured",
    )
    modes.add_argument(
        "--coordinator",
        action="store_const",
        dest="mode",
        const="coordinator",
        help="Auto-approve enabled Herdr delegations only",
    )
    modes.add_argument(
        "--yolo",
        action="store_const",
        dest="mode",
        const="yolo",
        help="Auto-approve native tools, shell, writes, MCP and enabled delegations for this process",
    )
    parser.add_argument(
        "--templates",
        help="Comma-separated trusted Herdr templates (overrides FREA_HC_TEMPLATES)",
    )
    modes.add_argument(
        "-y",
        "--yes",
        dest="yes",
        action="store_true",
        help="Bypass interactive confirmation prompts for tool executions",
        default=False,
    )
    parser.add_argument(
        "-c",
        "--config",
        dest="config_path",
        help="Path to custom config.json file",
        default=None,
    )

    parser.add_argument(
        "--hela-profile", help="Require the named managed HeLa runtime profile"
    )
    args = parser.parse_args(argv)
    return CLIConfig(
        prompt=args.prompt,
        model=args.model,
        yes=args.yes,
        mode=args.mode,
        templates=args.templates,
        config_path=args.config_path,
        hela_profile=args.hela_profile,
    )
