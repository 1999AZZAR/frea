"""Explicit, project-scoped snapshots of native conversations."""

import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


def directory():
    root = os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state"
    project = hashlib.sha256(os.fsencode(Path.cwd())).hexdigest()
    return Path(root) / "frea" / "sessions" / project


def _path(name):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name):
        raise ValueError(
            "Use /save NAME with letters, numbers, underscores or hyphens (1–64 characters, start with a letter or number)."
        )
    return directory() / (name + ".json")


def names():
    return sorted(
        p.stem for p in directory().glob("*.json") if p.is_file() and not p.is_symlink()
    )


def save(name, session):
    path = _path(name)
    if not session.history:
        raise ValueError("No completed turns to save")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as out:
        json.dump(
            {"model": session.current_model, "history": session.history},
            out,
            ensure_ascii=False,
        )
        out.flush()
        try:
            os.link(out.name, path)
        except FileExistsError as exc:
            raise ValueError("Snapshot already exists. Choose a new name.") from exc
    return path


def load(name):
    path = _path(name)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Unknown session. Use /sessions to browse.")
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    history = snapshot.get("history") if isinstance(snapshot, dict) else None
    if (
        not isinstance(history, list)
        or not history
        or len(history) % 2
        or not isinstance(snapshot.get("model"), str)
        or any(
            not isinstance(msg, dict)
            or set(msg) != {"role", "content"}
            or msg["role"] != ("user", "assistant")[i % 2]
            or not isinstance(msg["content"], str)
            for i, msg in enumerate(history)
        )
    ):
        raise ValueError("Invalid session data")
    return snapshot
