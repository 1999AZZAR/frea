"""Thin adapter for project-scoped Herdr Core agent terminals."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from threading import Lock
from time import monotonic

HELP = "agents status | route TASK | jobs | templates | list | run TEMPLATE TASK | read ADDRESS | send ADDRESS MESSAGE | interrupt ADDRESS"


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
            timeout=4 if args[0] in ("templates", "ls", "get") else 75,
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
    return _launch(target, text, background=background)


def _launch(target, text, *, background):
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


def _report(template, result):
    from src.tools import ToolResult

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
    if argv and argv[0] in ("status", "route", "jobs"):
        from src.config import load_frea_config

        try:
            backend = Coordinator(load_frea_config().get("coordinator"))
            print(backend.inspect(" ".join(argv)))
            return 0
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
    if argv in (["--help"], ["-h"]):
        print("frea " + HELP)
        return 0
    try:
        print(execute(*parse(" ".join(argv))))
        return 0
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1


def suggest_template(task, allowed, routes=None):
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
    by_role = {
        "reviewer": ["claude", "claude-code"],
        "coder": ["codex", "opencode"],
        "researcher": ["gemini"],
        "tester": ["tester"],
    }
    by_role.update(routes or {})
    matches = [role for role, keys in roles.items() if words & keys]
    if len(matches) == 1:
        role = matches[0]
        for candidate in by_role.get(role, []) + [role]:
            if candidate in allowed:
                return candidate
    scores = {}
    for name in allowed:
        parts = set(re.findall("[a-z0-9]+", name.lower()))
        keywords = set().union(*(roles.get(part, {part}) for part in parts))
        scores[name] = len(words & keywords)
    best = max(scores.values(), default=0)
    if best and list(scores.values()).count(best) == 1:
        return max(scores, key=scores.get)
    return None


class Coordinator:
    """One routing table and worker pool per native conversation."""

    def __init__(self, settings=None, templates=None):
        if settings is None:
            settings = {}
        if not isinstance(settings, dict):
            raise ValueError("coordinator must be an object")
        self.limit = settings.get("max_agents", 3)
        self.budget = settings.get("turn_tokens", 0)
        if type(self.limit) is not int or not 1 <= self.limit <= 3:
            raise ValueError("max_agents must be 1, 2 or 3")
        if type(self.budget) is not int or self.budget < 0:
            raise ValueError("turn_tokens must be a nonnegative integer")
        self.routes = settings.get("routes", {})
        if not isinstance(self.routes, dict) or not all(
            isinstance(v, list) and all(isinstance(n, str) for n in v)
            for v in self.routes.values()
        ):
            raise ValueError("routes must map roles to lists of template names")
        self.reuse = settings.get("reuse", True) is True
        self.workers = {}
        self._lock = Lock()
        self._active = set()
        self._history = []
        self.templates = []
        self.detected = [
            name
            for name in ("codex", "claude", "gemini", "opencode")
            if shutil.which(name)
        ]
        self.reason = ""
        selected = (
            templates if templates is not None else os.getenv("FREA_HC_TEMPLATES")
        )
        if selected is None and "templates" in settings:
            values = settings["templates"]
            if not isinstance(values, list) or not all(
                isinstance(n, str) and "," not in n for n in values
            ):
                raise ValueError("templates must be a list of names")
            selected = ",".join(values)
        self.explicit = selected is not None
        if os.getenv("HC_TERMINAL_ID"):
            self.reason = "Already inside an HC worker"
            return
        if selected == "":
            self.reason = "Delegation disabled"
            return
        if not executable():
            self.reason = "Install Herdr Core (hc) to enable agents"
            return
        try:
            catalog = installed_templates()
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            self.reason = "HC template discovery failed"
            return
        allowed = (
            {name.strip() for name in selected.split(",")}
            if self.explicit
            else set(catalog)
        )
        self.templates = sorted(
            n
            for n in catalog
            if isinstance(n, str)
            and n in allowed
            and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", n)
        )
        if not self.templates:
            self.reason = "No matching HC templates"

    def plan(self, text):
        if not self.templates:
            raise ValueError("No enabled HC templates. Check /agents status.")
        if text.startswith("@"):
            name, _, text = text.partition(" ")
            name = name[1:]
        else:
            name = suggest_template(text, self.templates, self.routes)
            if not name and len(self.templates) == 1:
                name = self.templates[0]
        if not text.strip() or name not in self.templates:
            raise ValueError(
                "Use /coordinate @TEMPLATE TASK. Available: "
                + ", ".join(self.templates)
            )
        return {"template": name, "task": text.strip()}

    def inspect(self, command):
        if command == "status":
            return self.status()
        if command == "jobs":
            return execute("list") if executable() else "Herdr Core unavailable"
        if command.startswith("route ") and command[6:].strip():
            try:
                route = self.plan(command[6:].strip())["template"]
            except ValueError:
                route = None
            if route:
                return (
                    f"Preferred template · {route}\nDraft with /agents run {route} TASK"
                )
            if self.templates:
                return (
                    "No unique role match · choose with /agents or let the model plan."
                )
            return f"Local tools · {self.reason}"
        raise ValueError(HELP)

    def agent_status(self):
        from src.tools import ToolResult

        rows = project_terminals()
        # Restrict model visibility to enabled template names and lifecycle data.
        states = {
            "idle",
            "working",
            "blocked",
            "error",
            "done",
            "running",
            "finished",
            "exited",
        }
        lines = []
        for address, row in rows.items():
            if row["template"] in self.templates:
                state = row.get("status") or row.get("state")
                lines.append(
                    f"{address} · {row['template']} · {state if state in states else 'unknown'}"
                )
        return ToolResult(
            success=True, output="\n".join(lines[:40]) or "No project agents"
        )

    def reset(self):
        with self._lock:
            self.workers.clear()
            self._history.clear()

    def progress(self):
        with self._lock:
            return ", ".join(sorted(self._active))

    def history(self):
        with self._lock:
            return (
                "\n".join(reversed(self._history))
                or "No delegated tasks in this conversation."
            )

    def status(self):
        return "\n".join(
            [
                "Backend · "
                + ("Herdr Core" if self.templates else "Local · " + self.reason),
                "CLI binaries · " + (", ".join(self.detected) or "none detected"),
                "Templates · " + (", ".join(self.templates) or "none"),
                "Routes · "
                + "  ".join(
                    f"{role} → {suggest_template(role,self.templates,self.routes) or 'model'}"
                    for role in ("coder", "reviewer", "researcher", "tester")
                )
                if self.templates
                else "Run /agents templates to check HC setup.",
                "Reuse · " + ("on" if self.reuse else "off"),
                f"Per turn · {self.limit} agents · {self.budget or 'unlimited'} native tokens",
                "Reusable workers · "
                + (
                    ", ".join(
                        f"{n} ({addr})" for n, addr in self.workers.copy().items()
                    )
                    or "none"
                ),
            ]
        )

    def delegate(self, template, task):
        if template not in self.templates or template not in installed_templates():
            raise ValueError("Choose an enabled and installed template")
        if not task.strip() or task.lstrip().startswith("-"):
            raise ValueError("Provide a task starting with a word")
        return self._dispatch(template, task)

    def _dispatch(self, name, task):
        start = monotonic()
        with self._lock:
            self._active.add(name)
        result = None
        try:
            result = self._run_worker(name, task)
            return result
        finally:
            outcome = (
                "completed" if result and result.success else "unconfirmed or failed"
            )
            with self._lock:
                self._active.discard(name)
                self._history.append(f"{name} · {outcome} · {monotonic()-start:.1f}s")
                del self._history[:-30]

    def _run_worker(self, name, task):
        address = self.workers.pop(name, None)
        if address:
            row = project_terminals().get(address, {})
            if row.get("template") == name and row.get("status") == "idle":
                # HC reads a terminal snapshot, which can still contain earlier turns.
                from difflib import SequenceMatcher

                def snapshot():
                    return (
                        _request("read", "--lines", "80", address).get("text") or ""
                    ).splitlines()

                before = snapshot()
                sent = _request(
                    "send",
                    "--if",
                    "idle",
                    "--wait",
                    "--timeout",
                    "45",
                    address,
                    "--",
                    task,
                )
                wait = sent.get("wait") or {}
                result = {
                    "address": address,
                    "first_message": {"sent": sent.get("started") is True},
                    "wait": wait,
                }
                if (
                    sent.get("started") is True
                    and wait.get("reason") == "status"
                    and wait.get("status") in ("idle", "done")
                ):
                    after = snapshot()
                    changes = SequenceMatcher(None, before, after).get_opcodes()
                    result["output"] = "\n".join(
                        line
                        for tag, _, _, start, end in changes
                        if tag in ("insert", "replace")
                        for line in after[start:end]
                    )
                return self._remember(name, result)
        return self._remember(name, _launch(name, task, background=False))

    def _remember(self, name, result):
        report = _report(name, result)
        address = result.get("address", "")
        if (
            self.reuse
            and report.success
            and re.fullmatch(r"t[0-9]+", address)
            and result["wait"].get("status") == "idle"
        ):
            self.workers[name] = address
        return report

    def team(self, tasks):
        """Run a bounded batch and preserve each report even on partial failure."""
        from concurrent.futures import ThreadPoolExecutor
        from src.tools import ToolResult

        if not isinstance(tasks, list) or not 2 <= len(tasks) <= self.limit:
            raise ValueError(f"Provide between 2 and {self.limit} independent tasks")
        allowed = self.templates
        names = set()
        for job in tasks:
            if not isinstance(job, dict) or set(job) != {"template", "task"}:
                raise ValueError("Each job needs a template and task")
            name, text = job["template"], job["task"]
            if name not in allowed or name in names:
                raise ValueError("Use distinct enabled templates")
            if (
                not isinstance(text, str)
                or not text.strip()
                or text.lstrip().startswith("-")
            ):
                raise ValueError("Provide a task starting with a word")
            names.add(name)
        if not names.issubset(installed_templates()):
            raise ValueError("Choose installed templates from /agents templates")

        def worker(job):
            try:
                name = job["template"]
                return self._dispatch(name, job["task"])
            except ValueError as exc:
                return ToolResult(success=False, error=str(exc))

        with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
            results = list(pool.map(worker, tasks))
        report = "\n\n".join(
            f"{job['template']} · {r.output if r.success else 'Failed · ' + str(r.error)}"
            for job, r in zip(tasks, results)
        )
        if not all(r.success for r in results):
            return ToolResult(
                success=False,
                error="Partial or failed batch. Check /agents list before retrying.\n"
                + report,
            )
        return ToolResult(success=True, output=report)
