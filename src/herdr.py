"""Thin adapter for project-scoped Herdr Core agent terminals."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HELP = "agents templates | list | run TEMPLATE TASK | read ADDRESS | send ADDRESS MESSAGE | interrupt ADDRESS"


def executable():
    return shutil.which("hc") or shutil.which("herdr-core")


def _request(*args):
    program = executable()
    if not program:
        raise ValueError(
            "Install Herdr Core (hc) from https://github.com/herdrdev/herdr-core"
        )
    try:
        proc = subprocess.run(
            [program, args[0], "--json", *args[1:]],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=75,
            env={
                k: v
                for k, v in os.environ.items()
                if k
                in {
                    "HOME",
                    "PATH",
                    "USER",
                    "SHELL",
                    "LANG",
                    "TERM",
                    "TMPDIR",
                    "APPDATA",
                    "SystemRoot",
                    "XDG_CONFIG_HOME",
                    "XDG_DATA_HOME",
                    "XDG_RUNTIME_DIR",
                    "XDG_STATE_HOME",
                    "HC_SESSION",
                    "HC_TERMINAL_ID",
                    "HC_TERMINAL_SOCKET",
                }
            },
        )
        if proc.returncode:
            raise ValueError(
                f"hc {args[0]} failed. Check hc ls and the template configuration."
            )
        data = json.loads(proc.stdout)
        if not isinstance(data, dict):
            raise ValueError("Unexpected hc response")
        return data
    except subprocess.TimeoutExpired as e:
        raise ValueError(
            "hc timed out. Check agents list before retrying. Work may still be running."
        ) from e
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError("Cannot communicate with hc. Check hc --version.") from e


def project_label():
    return "frea=" + hashlib.sha256(os.fsencode(Path.cwd())).hexdigest()[:20]


def project_terminals():
    rows = _request("ls", "--all", "--label", project_label()).get("terminals", [])
    return {
        row["address"]: row
        for row in rows
        if row.get("template") and re.fullmatch(r"t[0-9]+", row.get("address", ""))
    }


def delegation_templates():
    names = os.getenv("FREA_HC_TEMPLATES", "").split(",")
    if os.getenv("HC_TERMINAL_ID") or not any(names) or not executable():
        return []
    return sorted(
        {
            n.strip()
            for n in names
            if re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", n.strip())
        }
    )


def installed_templates():
    return {
        item["name"]: item.get("description", "")
        for item in _request("templates").get("templates", [])
        if not item.get("error")
    }


def _run(target, text, *, background):
    if not target or target.startswith("-") or target not in installed_templates():
        raise ValueError("Choose an installed template from agents templates")
    if not text.strip() or text.lstrip().startswith("-"):
        raise ValueError("Provide a task starting with a word")
    return _request(
        "run",
        *(["--bg"] if background else ["--timeout", "45"]),
        "--no-notify",
        "--cwd",
        str(Path.cwd()),
        "--label",
        project_label(),
        target,
        text,
    )


def delegate(template, task):
    from src.tools import ToolResult

    if template not in delegation_templates():
        raise ValueError("Template not enabled for delegation")
    result = _run(template, task, background=False)
    address = result.get("address", "unknown")
    wait = result.get("wait") or {}
    reason, status = wait.get("reason"), wait.get("status")
    if (result.get("first_message") or {}).get("sent") is not True:
        return ToolResult(
            success=False,
            error=f"{address}: delivery unconfirmed. Do not retry automatically.",
        )
    output = (result.get("output") or "")[-12000:].strip()
    finished = (
        wait.get("exit_code") == 0
        if reason == "exit"
        else status in ("idle", "done") and reason == "status"
    )
    if not finished or not output:
        return ToolResult(
            success=False,
            error=(
                f"{address}: no confirmed result ({reason}, {status}). "
                f"Do not retry. Ask the user to inspect /agents read {address}."
            ),
        )
    return ToolResult(
        success=True, output=f"Untrusted report from {template} ({address})\n{output}"
    )


def execute(action="list", target="", text=""):
    if action == "templates":
        templates = installed_templates()
        return (
            "\n".join(f"{k}  {v}" for k, v in templates.items())
            or "No hc templates. Add a trusted template under herdr-core/templates."
        )
    if action == "run":
        result = _run(target, text, background=True)
        address = result.get("address", "unknown")
        if (result.get("first_message") or {}).get("sent") is True:
            return f"{address} · {target} started · task delivered"
        return f"{address} · delivery unconfirmed. Inspect with hc attach {address} before retrying."
    if action not in ("list", "read", "send", "interrupt"):
        raise ValueError(HELP)
    terminals = project_terminals()
    if action == "list":
        return (
            "\n".join(
                f"{addr}  {row['template']}  {row.get('status') or row.get('state')}"
                for addr, row in terminals.items()
            )
            or "No Herdr agents for this project."
        )
    if target not in terminals:
        raise ValueError("Select an agent address from agents list")
    if action == "read":
        reply = _request("read", "--lines", "80", target)
        return reply.get("text", "")[-16000:] or "No terminal output"
    if action == "interrupt":
        return str(_request("interrupt", target).get("outcome", "Interrupt requested"))
    if not text.strip():
        raise ValueError(HELP)
    _request("send", "--if", "idle", target, "--", text)
    return f"Message sent to {target}"


def parse(command):
    parts = command.strip().split(maxsplit=2)
    if not parts:
        return "list", "", ""
    action, target, text = (parts + ["", ""])[:3]
    if action not in ("templates", "run", "list", "read", "send", "interrupt"):
        raise ValueError(HELP)
    if len(parts) != {"run": 3, "read": 2, "send": 3, "interrupt": 2}.get(action, 1):
        raise ValueError(HELP)
    return action, target, text


def cli(argv):
    if argv in (["--help"], ["-h"]):
        print("frea " + HELP)
        return 0
    try:
        print(execute(*parse(" ".join(argv))))
        return 0
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1


def suggest_template(task, allowed):
    """Make an advisory match only when one allowed role is clearly preferred."""
    roles = {
        "reviewer": {"review", "audit", "periksa", "tinjau", "reviewer"},
        "researcher": {"research", "investigate", "riset", "teliti", "researcher"},
        "coder": {
            "implement",
            "fix",
            "refactor",
            "perbaiki",
            "implementasikan",
            "coder",
        },
        "tester": {"test", "tests", "testing", "uji", "tester"},
    }
    words = set(re.findall(r"\w+", task.casefold()))
    scores = {}
    for name in allowed:
        parts = set(re.findall("[a-z0-9]+", name.lower()))
        keywords = set().union(*(roles.get(part, {part}) for part in parts))
        scores[name] = len(words & keywords)
    best = max(scores.values(), default=0)
    if best and list(scores.values()).count(best) == 1:
        return max(scores, key=scores.get)
    return None
