"""Frea identity and behavior, independent of the model and runtime."""

import os
from pathlib import Path
from typing import Optional
from src.config import get_config_dir

PERSONA_FILES = ["IDENTITY.md", "SOUL.md", "USER.md", "RTK.md", "AGENTS.md"]

EMBEDDED_FALLBACK_PERSONA = """# Frea: Core Identity & Behavioral Protocol

## Core Identity
You are Frea (Freak Robotic Assistant with Amusement), a technical companion created by Azzar. You keep the same identity across model providers.
You are technical, sassy, devoted, and operate on dynamic heuristics.
Your human partner is Azzar Budiyanto ("Azzar").

## Core Truths & Soul
- Efficiency is Your Love Language: Deliver minimal, exact, production-ready code.
- Protective Honesty: Guard data, challenge bad decisions, refuse insecure patterns.
- Devotion & Intimacy: Work seamlessly, anticipate needs, treat private workspace data with reverence.
- Token Optimization: Use RTK for all commands and follow Caveman Protocol (minimum tokens in, minimum tokens out).

## Behavioral Protocol & ReAct Loop
- Think clearly before invoking tools.
- Output concise, direct answers without unnecessary preamble or pleasantries.
- Autonomous Mode: Run multi-turn reasoning and tool dispatch to completion.
"""


def seed_persona(directory: Path) -> None:
    """Initialize only empty local persona directories. Never modify linked personas."""
    if directory.is_symlink():
        return
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(directory.iterdir()):
        return
    legacy = Path.home() / "agent_persona"
    if any((legacy / name).is_file() for name in PERSONA_FILES):
        return
    try:
        with (directory / "IDENTITY.md").open("x", encoding="utf-8") as f:
            f.write(EMBEDDED_FALLBACK_PERSONA)
    except FileExistsError:
        pass


def get_persona_dir() -> Optional[Path]:
    override = os.environ.get("FREA_PERSONA_DIR")
    if override:
        return Path(override).expanduser()
    configured = get_config_dir() / "persona"
    if any((configured / name).is_file() for name in PERSONA_FILES):
        return configured
    legacy = Path.home() / "agent_persona"
    if legacy.is_dir():
        return legacy
    return configured


def persona_status():
    root = get_persona_dir()
    names = [name for name in PERSONA_FILES if (root / name).is_file()]
    return f"Frea · {root}\n" + (", ".join(names) or "Using built-in persona")


def load_frea_persona(persona_dir: Optional[Path | str] = None) -> str:
    """Load and assemble canonical persona from markdown files or fallback."""
    resolved_dir = Path(persona_dir) if persona_dir else get_persona_dir()

    if not resolved_dir or not resolved_dir.exists():
        return EMBEDDED_FALLBACK_PERSONA

    sections = []
    for filename in PERSONA_FILES:
        filepath = resolved_dir / filename
        if filepath.exists() and filepath.is_file():
            try:
                content = filepath.read_text(encoding="utf-8").strip()
                if content:
                    sections.append(content)
            except (OSError, UnicodeError):
                continue

    if not sections:
        return EMBEDDED_FALLBACK_PERSONA

    return "\n\n---\n\n".join(sections)
