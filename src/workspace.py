"""Human-operated harnesses and tiled HC terminals, independent of model tools."""

import os
import re
import shlex
import shutil
import subprocess
import sys
import uuid

from src import herdr

# npm package, native login arguments (Gemini offers login on first launch).
HARNESSES = {
    "opencode": ("opencode-ai", ["auth", "login"]),
    "claude": ("@anthropic-ai/claude-code", ["auth", "login"]),
    "codex": ("@openai/codex", ["login"]),
    "gemini": ("@google/gemini-cli", []),
}
HELP = """frea harness [list | install NAME | login NAME]
frea spawn NAME
frea split NAME NAME [NAME ...]
Use opencode, claude, codex, gemini, shell or an existing HC address (t1).
Split requires hc and tmux. Ctrl+B then arrows to focus, d to detach."""


def inventory():
    rows = [f"{name} · {shutil.which(name) or 'not installed'}" for name in HARNESSES]
    rows += [
        f"HC · {herdr.executable() or 'not installed'}",
        f"tmux · {shutil.which('tmux') or 'not installed'}",
        HELP,
    ]
    return "\n".join(rows)


def setup_command(action, name):
    if name not in HARNESSES or action not in ("login", "install"):
        raise ValueError(HELP)
    package, login = HARNESSES[name]
    if action == "install":
        npm = shutil.which("npm")
        if not npm:
            raise ValueError("Install Node.js and npm first.")
        return [npm, "install", "--global", package]
    return [program(name), *login]


def program(name):
    if name in ("shell", "terminal"):
        binary = os.getenv("SHELL") or "/bin/sh"
    elif name in HARNESSES:
        binary = name
    else:
        raise ValueError(HELP)
    path = shutil.which(binary)
    if not path:
        raise ValueError(f"Missing {binary}. Run frea harness install {name}")
    return os.path.abspath(path)


def interactive():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("Open an interactive terminal for this command.")


def workspace(names):
    interactive()
    hc = herdr.executable()
    tmux = shutil.which("tmux")
    if len(names) > 1 and not (hc and tmux):
        raise ValueError("Split view requires Herdr Core (hc) and tmux on PATH.")
    # Resolve every executable before starting any persistent terminals.
    targets = [n if re.fullmatch(r"t[0-9]+", n) else program(n) for n in names]
    if not hc:
        if targets[0].startswith("t"):
            raise ValueError("Install Herdr Core to attach to a terminal.")
        return subprocess.call(targets)
    existing = [t for t in targets if t.startswith("t")]
    if existing:
        live = {row["address"] for row in herdr._request("ls")["terminals"]}
        if len(set(existing)) != len(existing) or not set(existing) <= live:
            raise ValueError("Choose distinct live addresses from hc ls.")
    addresses = []
    started = []
    try:
        for target in targets:
            if target in existing:
                addresses.append(target)
                continue
            reply = herdr._request(
                "run",
                "--bg",
                "--no-notify",
                "--cwd",
                os.getcwd(),
                "--label",
                herdr.project_label(),
                shlex.quote(target) if os.name == "posix" else target,
            )
            address = reply.get("address", "")
            if not re.fullmatch(r"t[0-9]+", address):
                raise ValueError("Unexpected HC address. Check hc ls.")
            started.append(address)
            addresses.append(address)
        if len(addresses) == 1:
            return subprocess.call([hc, "attach", addresses[0]])
        return tile(tmux, hc, addresses)
    finally:
        if started:
            print("HC terminals · " + " ".join(started) + " · check hc ls to resume")


def tile(tmux, hc, addresses):
    # Private socket avoids changing the user's other tmux sessions.
    base = [tmux, "-L", "frea-" + uuid.uuid4().hex, "-f", os.devnull]
    env = os.environ.copy()
    env.pop("TMUX", None)
    env.pop("TMUX_PANE", None)

    def run(*args):
        subprocess.run([*base, *args], env=env, check=True)

    width, height = shutil.get_terminal_size()
    try:
        run(
            "new-session",
            "-d",
            "-s",
            "frea",
            "-x",
            str(width),
            "-y",
            str(height),
            hc,
            "attach",
            addresses[0],
        )
        run("set-option", "-g", "mouse", "on")
        run("set-option", "-g", "status-left-length", "50")
        run("set-option", "-g", "status-left", " Frea │ Ctrl+b arrows · d detach ")
        run("set-option", "-g", "status-right", "HC " + " ".join(addresses))
        for index, address in enumerate(addresses[1:]):
            run(
                "split-window",
                "-d",
                "-h",
                "-t",
                f"frea:0.{index}",
                hc,
                "attach",
                address,
            )
            run("select-layout", "tiled")
        run("attach-session", "-t", "frea")
        return 0
    finally:
        # Only the viewers exit. HC owns the underlying programs.
        subprocess.run([*base, "kill-server"], env=env, capture_output=True)


def execute(command, args):
    if args in (["--help"], ["-h"]):
        print(HELP)
        return 0
    if command == "harness":
        if not args or args == ["list"]:
            print(inventory())
            return 0
        if len(args) == 2:
            argv = setup_command(*args)
            interactive()
            return subprocess.call(argv)
    if (command == "spawn" and len(args) == 1) or (
        command == "split" and len(args) >= 2
    ):
        return workspace(args)
    raise ValueError(HELP)


def cli(command, args):
    try:
        return execute(command, args)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
