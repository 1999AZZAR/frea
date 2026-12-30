"""Interactive terminal UI for Frea and HeLa."""

import asyncio
from bisect import bisect_left
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, TextIO, Tuple
from prompt_toolkit.completion import CompleteEvent, Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.styles import Style
from src.agent import AgentLoop
from src.commands import SessionState, handle_slash_command
from src.ui import (
    THEME,
    Theme,
    console,
    render_header,
)


class SlashCommandCompleter(Completer):
    """Autocompleter for interactive slash commands."""

    COMMANDS = [
        ("/mode", "Choose Ask, Coordinator or YOLO"),
        ("/yolo", "Enable native auto-approval · /yolo off to stop"),
        ("/usage", "Native token usage and reported cost"),
        ("/save", "Save a named local conversation"),
        ("/sessions", "Open saved conversations for this project"),
        ("/persona", "View or reload the Frea persona"),
        ("/coordinate", "Dispatch a task via HC · optional @template"),
        ("/harness", "Install a CLI or sign in"),
        ("/spawn", "Open a native agent or terminal"),
        ("/split", "Tile agents and terminals"),
        ("/tasks", "Shared project board · live HC status"),
        ("/hela route", "Preview relevant HeLa tools"),
        ("/agents", "Browse project agents"),
        ("/agents status", "Show coordinator routes, limits and workers"),
        ("/agents route", "Preview a task route without starting a worker"),
        ("/agents history", "Show recent delegation outcomes"),
        ("/agents jobs", "List project background agents"),
        ("/hela", "HeLa workspace, profiles and tools"),
        ("/connect", "Choose a model provider or external CLI"),
        ("/agent", "Choose agent"),
        ("/disconnect", "Return to Frea"),
        ("/new", "Start a fresh conversation"),
        ("/resume", "Resume previous conversation"),
        ("/help", "Display available commands"),
        ("/status", "Show active model and session status"),
        ("/mcp", "Inspect MCP servers and registered tools"),
        ("/skills", "List discovered agent skills"),
        ("/model", "Switch or view current model"),
        ("/compact", "Trim older messages to free up context"),
        ("/collapse", "Fold response into compact peek"),
        ("/expand", "Expand folded response into full view"),
        ("/clear", "Clear terminal screen"),
        ("/exit", "Exit interactive session"),
        ("/quit", "Exit interactive session"),
    ]

    def get_completions(
        self, document: Document, complete_event: Optional[CompleteEvent]
    ) -> Iterable[Completion]:
        text = document.text_before_cursor.strip()
        if not text.startswith("/"):
            return

        for cmd, meta in self.COMMANDS:
            if cmd.startswith(text.lower()):
                yield Completion(cmd, start_position=-len(text), display_meta=meta)


@dataclass
class TranscriptCard:
    """A card entry in the full-screen interactive transcript."""

    id: int
    kind: str  # "user", "assistant", "tool", "note", "error"
    title: str
    body: str
    collapsed: bool = False
    status: Optional[str] = None
    model: str = ""

    _invalidate: Any = field(default=None, repr=False, compare=False)

    def __setattr__(self, name, value):
        if name in ("body", "collapsed", "status", "kind") and self._invalidate:
            self._invalidate()
        super().__setattr__(name, value)

    def finish_tool(self, output, success):
        self.body = str(output)
        self.collapsed = success and self.is_foldable()

    def is_foldable(self) -> bool:
        if self.kind not in ("assistant", "tool", "error"):
            return False
        lines = self.body.splitlines() if self.body else []
        return len(lines) > 2


class OpenCodeTUI:
    """Full-screen Frea session with inline transcript and modal dialogs."""

    def __init__(self, repl: "OpenCodeREPL"):
        from src.config import load_tui_config

        try:
            config = load_tui_config()
        except OSError:
            config = {}
        for key in ("animation_fps", "stream_interval_ms"):
            if not isinstance(config.get(key), int):
                config.pop(key, None)
        self.hela_running = False
        self.local_running = False
        self.motion = config.get("motion", "normal")
        self.fps = max(1, min(15, config.get("animation_fps", 8)))
        self.interval = max(20, min(200, config.get("stream_interval_ms", 50))) / 1000
        self.remote = self.active = self.login_card = None
        from src.herdr import executable

        self.has_hc = bool(executable())
        self.activity = ""
        self.saved_history = []
        self._offset = 0
        self._ends: list[int] = []
        self.repl = repl
        self.session = repl.session
        self.theme = repl.theme
        self.agent_loop = repl.agent_loop
        self.cards: List[TranscriptCard] = []
        self._next_id: int = 1
        self.hovered_card_id: Optional[int] = None
        self.is_running: bool = False
        self._user_scrolled_line: Optional[int] = None
        self._total_lines: int = 0
        self.app: Optional[Any] = None
        self.input_window: Optional[Any] = None
        self._dialog_floats: List[Any] = []
        self._dialog_kb: Optional[Any] = None
        self._is_dialog_active: bool = False

        from prompt_toolkit.buffer import Buffer

        self.input_buffer: Buffer = Buffer(
            completer=SlashCommandCompleter(),
            multiline=True,
            accept_handler=self._on_input_accept,
        )

    async def show_dialog(self, popup: Any) -> Any:
        """Display a modal dialog overlay directly within OpenCodeTUI's FloatContainer.

        Runs on the existing application event loop without tearing down raw mode
        or alternate screen buffer, ensuring instant recovery when dismissed.
        """
        if not self.app:
            return popup.get_result()

        import asyncio
        from prompt_toolkit.layout import Float, Window

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Any] = loop.create_future()

        def _close() -> None:
            if not fut.done():
                fut.set_result(popup.get_result())

        widget, focused_el, kb = popup.build_dialog(_close)

        float_el = Float(content=widget, xcursor=False, ycursor=False)
        self._dialog_floats.append(
            Float(
                content=Window(char=" ", style="bg:#101216"),
                left=0,
                right=0,
                top=0,
                bottom=0,
            )
        )
        self._dialog_floats.append(float_el)
        self._dialog_kb = kb
        self._is_dialog_active = True

        if focused_el is not None:
            try:
                self.app.layout.focus(focused_el)
            except Exception:
                pass
        self.app.invalidate()

        try:
            return await fut
        finally:
            self._dialog_floats.clear()
            self._dialog_kb = None
            self._is_dialog_active = False
            if self.input_window is not None:
                try:
                    self.app.layout.focus(self.input_window)
                except Exception:
                    pass
            if self.app:
                self.app.invalidate()

    def _next_card_id(self) -> int:
        cid = self._next_id
        self._next_id += 1
        return cid

    def _track_card(self, card, index):
        def invalidate(ends=self._ends):
            del ends[index:]

        card._invalidate = invalidate

    def add_card(
        self,
        kind: str,
        title: str,
        body: str,
        collapsed: bool = False,
        status: Optional[str] = None,
        model: str = "",
    ) -> TranscriptCard:
        card = TranscriptCard(
            id=self._next_card_id(),
            kind=kind,
            title=title,
            body=body,
            collapsed=collapsed,
            status=status,
            model=model,
        )
        self._track_card(card, len(self.cards))
        self.cards.append(card)
        est_lines = (card.body.count("\n") + 2) if card.body else 3
        self._total_lines += est_lines
        return card

    def toggle_card(self, card_id: int) -> bool:
        for card in self.cards:
            if card.id == card_id and card.is_foldable():
                card.collapsed = not card.collapsed
                if self.app:
                    self.app.invalidate()
                return True
        return False

    def toggle_last_foldable(self) -> bool:
        for card in reversed(self.cards):
            if card.is_foldable():
                card.collapsed = not card.collapsed
                if self.app:
                    self.app.invalidate()
                return True
        return False

    def collapse_last(self) -> bool:
        for card in reversed(self.cards):
            if card.is_foldable():
                card.collapsed = True
                if self.app:
                    self.app.invalidate()
                return True
        return False

    def expand_last(self) -> bool:
        for card in reversed(self.cards):
            if card.is_foldable():
                card.collapsed = False
                if self.app:
                    self.app.invalidate()
                return True
        return False

    def set_hovered_card(self, card_id: Optional[int]) -> None:
        if self.hovered_card_id != card_id:
            self.hovered_card_id = card_id
            if self.app:
                self.app.invalidate()

    def scroll_up(self, amount: int = 3) -> None:
        total = max(1, self._total_lines)
        curr = (
            self._user_scrolled_line
            if self._user_scrolled_line is not None
            else (total - 1)
        )
        self._user_scrolled_line = max(0, curr - amount)
        if self.app:
            self.app.invalidate()

    def scroll_down(self, amount: int = 3) -> None:
        if self._user_scrolled_line is not None:
            self._user_scrolled_line += amount
            if self._user_scrolled_line >= self._total_lines - 1:
                self._user_scrolled_line = None
        if self.app:
            self.app.invalidate()

    def _get_cursor_position(self) -> Any:
        from prompt_toolkit.data_structures import Point

        total = max(1, self._total_lines)
        if self._user_scrolled_line is None:
            target = total - 1
        else:
            target = max(0, min(self._user_scrolled_line, total - 1))
        return Point(0, max(0, target - self._offset))

    def _get_transcript_tokens(self) -> List[Tuple[str, str, Any]]:
        from prompt_toolkit.mouse_events import MouseEvent, MouseEventType

        tokens: List[Tuple[str, str, Any]] = []

        def _bg_mouse(e: MouseEvent) -> None:
            if self._is_dialog_active:
                return
            if e.event_type == MouseEventType.SCROLL_UP:
                self.scroll_up(3)
            elif e.event_type == MouseEventType.SCROLL_DOWN:
                self.scroll_down(3)
            elif e.event_type == MouseEventType.MOUSE_MOVE:
                if self.hovered_card_id is not None:
                    self.hovered_card_id = None
                    if self.app:
                        self.app.invalidate()

        from src.display import welcome

        size = self.app.output.get_size() if self.app else None
        header_tokens = welcome(
            size.columns if size else 100,
            size.rows if size else 24,
            os.getcwd(),
            self.repl.hela_count,
            bool(self.remote),
            bool(self.cards),
            hc=self.has_hc,
            delegated=len(self.repl.delegated),
        )
        for style, text in header_tokens:
            tokens.append((style, text, _bg_mouse))

        # Keep only a screen plus overscan around the scroll anchor.
        header = sum(t[1].count("\n") for t in tokens)
        # Cumulative heights exclude the header, which changes on resize.
        ends = self._ends
        for index in range(len(ends), len(self.cards)):
            card = self.cards[index]
            count = len(card.body.splitlines())
            if card.kind == "assistant":
                height = 2 + (3 if card.collapsed and count > 2 else count)
                if count <= 2 and not card.status:
                    height -= 1
            elif card.kind == "tool":
                height = 2 + (min(count, 1) if card.collapsed else count)
            elif card.kind == "user":
                height = 1 + max(count, 1)
            else:
                height = 2 + (count if count > 1 else 0)
            ends.append((ends[-1] if ends else 0) + height)
        total = header + (ends[-1] if ends else 0)
        self._total_lines = total
        target = total if self._user_scrolled_line is None else self._user_scrolled_line
        margin = max(60, self.app.output.get_size().rows * 2) if self.app else 60
        self._offset = 0
        first = bisect_left(ends, target - margin - header)
        if first:
            tokens.clear()
            self._offset = header + ends[first - 1]
        for index in range(first, len(self.cards)):
            card = self.cards[index]
            start = header + (ends[index - 1] if index else 0)
            if start > target + margin:
                break
            is_hovered = self.hovered_card_id == card.id
            bg = f"bg:{self.theme.background_panel} " if is_hovered else ""

            def make_card_mouse(cid: int):
                def _card_mouse(e: MouseEvent) -> None:
                    if self._is_dialog_active:
                        return
                    if e.event_type == MouseEventType.MOUSE_DOWN:
                        self.toggle_card(cid)
                    elif e.event_type == MouseEventType.MOUSE_MOVE:
                        if self.hovered_card_id != cid:
                            self.hovered_card_id = cid
                            if self.app:
                                self.app.invalidate()
                    elif e.event_type == MouseEventType.SCROLL_UP:
                        self.scroll_up(3)
                    elif e.event_type == MouseEventType.SCROLL_DOWN:
                        self.scroll_down(3)

                return _card_mouse

            cm = make_card_mouse(card.id)

            if card.kind == "user":
                lines = card.body.splitlines() if card.body else [""]
                tokens.append(("", "\n", cm))
                for line in lines:
                    tokens.append((bg + f"fg:{self.theme.accent}", "▌ ", cm))
                    tokens.append((bg + f"fg:{self.theme.text}", f"{line}\n", cm))

            elif card.kind == "assistant":
                total_lines = len(card.body.splitlines()) if card.body else 0
                model_tag = f"({card.model}) " if card.model else ""

                if card.status:
                    tokens.append((bg + f"fg:{self.theme.primary}", "\n▌ ", cm))
                    if model_tag:
                        tokens.append((bg + f"fg:{self.theme.info}", model_tag, cm))
                    tokens.append(
                        (bg + f"fg:{self.theme.warning}", f"[{card.status}]\n", cm)
                    )
                elif card.collapsed and total_lines > 2:
                    hidden = total_lines - 2
                    tokens.append((bg + f"fg:{self.theme.primary}", "\n▌ ", cm))
                    if model_tag:
                        tokens.append((bg + f"fg:{self.theme.info}", model_tag, cm))
                    pill = f"[▶ Expand (+{hidden} lines) · Ctrl+O / click]"
                    tokens.append(
                        (
                            bg + f"fg:{self.theme.text_muted}",
                            f"{pill}\n",
                            cm,
                        )
                    )
                elif total_lines > 2:
                    tokens.append((bg + f"fg:{self.theme.primary}", "\n▌ ", cm))
                    if model_tag:
                        tokens.append((bg + f"fg:{self.theme.info}", model_tag, cm))
                    pill = "[▼ Collapse · Ctrl+O / click]"
                    tokens.append(
                        (
                            bg + f"fg:{self.theme.text_muted}",
                            f"{pill}\n",
                            cm,
                        )
                    )
                else:
                    tokens.append(("", "\n", cm))

                if card.collapsed and total_lines > 2:
                    lines = card.body.splitlines()
                    for line in lines[:2]:
                        tokens.append((bg + f"fg:{self.theme.primary}", "▌ ", cm))
                        tokens.append((bg + f"fg:{self.theme.text}", f"{line}\n", cm))
                    tokens.append((bg + f"fg:{self.theme.primary}", "▌ ", cm))
                    tokens.append(
                        (
                            bg + f"fg:{self.theme.text_muted}",
                            f"… {total_lines - 2} more line(s) · ctrl+o or click\n",
                            cm,
                        )
                    )
                else:
                    if card.body:
                        for line in card.body.splitlines():
                            tokens.append((bg + f"fg:{self.theme.primary}", "▌ ", cm))
                            tokens.append(
                                (bg + f"fg:{self.theme.text}", f"{line}\n", cm)
                            )

            elif card.kind == "tool":
                lines = card.body.splitlines() if card.body else []
                tokens.append(
                    (bg + f"fg:{self.theme.secondary} bold", f"\n▌ {card.title} ", cm)
                )
                status_style = (
                    f"fg:{self.theme.success}"
                    if "completed" in (card.status or "")
                    else f"fg:{self.theme.warning}"
                )
                tokens.append((bg + status_style, f"[{card.status or ''}]\n", cm))
                if not card.collapsed and lines:
                    for line in lines:
                        tokens.append((bg + f"fg:{self.theme.secondary}", "▌ ", cm))
                        tokens.append(
                            (bg + f"fg:{self.theme.text_muted}", f"{line}\n", cm)
                        )
                elif card.collapsed and lines:
                    tokens.append((bg + f"fg:{self.theme.secondary}", "▌ ", cm))
                    tokens.append(
                        (
                            bg + f"fg:{self.theme.text_muted}",
                            f"… {len(lines)} line(s) output · ctrl+o or click\n",
                            cm,
                        )
                    )

            elif card.kind in ("note", "error"):
                color = (
                    self.theme.error if card.kind == "error" else self.theme.text_muted
                )
                lines = card.body.splitlines() if card.body else [""]
                if len(lines) <= 1:
                    tokens.append((bg + f"fg:{color} bold", f"\n▌ {card.title} ", cm))
                    tokens.append((bg + f"fg:{color}", f"{card.body}\n", cm))
                else:
                    tokens.append((bg + f"fg:{color} bold", f"\n▌ {card.title}\n", cm))
                    for line in lines:
                        tokens.append((bg + f"fg:{color}", f"  {line}\n", cm))

        return tokens

    def _on_input_accept(self, buffer: Any) -> bool:
        text = buffer.text.strip()
        if not text:
            return False

        if self.is_running:
            self.add_card(
                "note",
                "Busy",
                "Agent is currently processing a task. Please wait.",
            )
            if self.app:
                self.app.invalidate()
            return True

        buffer.reset()

        if self.app:
            self.is_running = True
            self.app.create_background_task(self.dispatch(text))
        return True

    async def hela_command(self, arg):
        from src.hela import catalog, report, parse_call
        from src.popup import SelectOption, SelectPopup

        if self.remote:
            self.notify("HeLa", "Switch to the native agent with /agent frea")
            return
        executor = self.agent_loop.executor
        registry = executor.registry
        action, _, query = arg.partition(" ")
        if action == "tools":
            options = [
                SelectOption(
                    name,
                    name,
                    tool.description.splitlines()[0] if tool.description else "",
                    name.removeprefix("hela_").split("_")[0].title(),
                )
                for name, tool in sorted(catalog(registry, query).items())
            ]
            if options:
                options.sort(key=lambda opt: (opt.category, opt.label))
                selected = await self.show_dialog(
                    SelectPopup(
                        title="HeLa · inspect tool",
                        options=options,
                        placeholder="Search tools…",
                    )
                )
                if selected:
                    if not self.input_buffer.text:
                        template = f"/hela run {selected} {{}}"
                        self.input_buffer.document = Document(
                            template, len(template) - 1
                        )
                    self.notify(
                        selected,
                        report(registry, "inspect", selected)
                        + "\n/hela run "
                        + selected
                        + " {}",
                    )
                return
        if action in ("run", "doctor"):
            from src.hela import doctor_target, doctor_result

            if action == "doctor":
                summary, name = doctor_target(registry)
                self.notify("HeLa", summary)
                args = {}
            else:
                name, args = parse_call(registry, query)
            if not await self.approve(name, args):
                self.notify("HeLa", "Call declined")
                return
            from src.executor import ToolExecutor

            once = ToolExecutor(
                registry, confirm_fn=lambda n, a: n == name and a == args
            )
            self.notify("HeLa", "Running " + name)
            self.hela_running = True
            try:
                result = await asyncio.to_thread(once.execute, name, args)
            finally:
                self.hela_running = False
            self.add_card(
                "note" if result.success else "error",
                name,
                doctor_result(result)
                if action == "doctor"
                else str(result.output if result.success else result.error),
            )
            return
        self.notify("HeLa", report(registry, action or "status", query))

    async def task_board(self, arg):
        from src import tasks
        from src.popup import ConfirmPopup, SelectOption, SelectPopup

        if arg:
            loop = asyncio.get_running_loop()

            async def approve(message):
                dialog = ConfirmPopup("Dispatch shared task", message)
                dialog._focus_yes = False
                return await self.show_dialog(dialog)

            def confirm(message):
                return asyncio.run_coroutine_threadsafe(approve(message), loop).result()

            self.notify("Tasks", await asyncio.to_thread(tasks.execute, arg, confirm))
            return

        def options(rows):
            return [
                SelectOption(f"#{number} · {title}", number, status.partition(" · ")[2])
                for number, title, status in rows
            ] or [SelectOption("No tasks yet", 0, "Enter to draft a task")]

        rows = await asyncio.to_thread(tasks.snapshot)
        popup = SelectPopup(title="Shared tasks · live · 3s", options=options(rows))

        async def poll():
            nonlocal rows
            while True:
                await asyncio.sleep(3)
                try:
                    rows = await asyncio.to_thread(tasks.snapshot)
                except (OSError, tasks.sqlite3.Error):
                    popup.title = "Tasks · refresh failed · retrying"
                else:
                    popup.title = "Shared tasks · live · 3s"
                    popup.replace_options(options(rows))
                self.refresh()

        watcher = asyncio.create_task(poll())
        try:
            number = await self.show_dialog(popup)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        if number is None:
            return
        draft = "/tasks add "
        if number:
            for key, title, status in rows:
                if key == number:
                    self.notify(status, title)
                    break
            choices = [
                ("Add task", "add ", "TITLE"),
                ("Claim", f"claim {number} ", "OWNER or HC address"),
                ("Send to HC", f"run {number} ", "TEMPLATE · confirm before sending"),
                ("Mark blocked", f"block {number} ", "OWNER"),
                ("Mark done", f"done {number} ", "OWNER"),
                ("Reopen", f"reopen {number}", "Release claim · does not stop HC"),
            ]
            command = await self.show_dialog(
                SelectPopup(
                    title=f"Task #{number} · draft command",
                    options=[
                        SelectOption(label, value, hint)
                        for label, value, hint in choices
                    ],
                )
            )
            if not command:
                return
            draft = "/tasks " + command
        if self.input_buffer.text:
            self.notify("Draft", draft)
        else:
            self.input_buffer.document = Document(draft, len(draft))

    async def agent_picker(self):
        from src import herdr
        from src.popup import SelectOption, SelectPopup

        self.activity = "Loading agents"
        self.refresh()
        terminals = await asyncio.to_thread(herdr.project_terminals)
        templates = await asyncio.to_thread(herdr.installed_templates)

        def choices():
            options = [
                SelectOption(
                    f"{address} · {row['template']}",
                    ("read", address),
                    row.get("status") or row.get("state") or "unknown",
                    "Read output",
                )
                for address, row in terminals.items()
            ]
            for name, desc in sorted(templates.items()):
                if not name or name.startswith("-") or any(c.isspace() for c in name):
                    continue
                mode = (
                    (
                        "Ask"
                        if self.agent_loop.executor.mode == "ask"
                        else "Auto allowed"
                    )
                    if name in self.repl.delegated
                    else "Manual"
                )
                options.append(
                    SelectOption(
                        name,
                        ("run", name),
                        f"{mode} · {desc}" if desc else mode,
                        "Draft task",
                    )
                )
            return options

        options = choices()
        if not options:
            self.notify(
                "Herdr Core",
                "No project agents. Add a template under ~/.config/herdr-core/templates/ and reopen /agents.",
            )
            return
        popup = SelectPopup(
            title="Herdr · live · 3s",
            options=options,
            placeholder="Search agents and templates…",
        )

        async def poll():
            nonlocal terminals
            while True:
                await asyncio.sleep(3)
                try:
                    terminals = await asyncio.to_thread(herdr.project_terminals)
                except (OSError, ValueError):
                    popup.title = "Herdr · refresh failed · reopen /agents"
                    self.refresh()
                    return
                popup.replace_options(choices())
                self.refresh()

        watcher = asyncio.create_task(poll())
        try:
            choice = await self.show_dialog(popup)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        if not choice:
            return
        action, target = choice
        if action == "run":
            draft = f"/agents run {target} "
            if self.input_buffer.text:
                self.notify("Draft task", draft + "TASK")
            else:
                self.input_buffer.document = Document(draft, len(draft))
            return
        self.activity = f"Reading {target}"
        self.refresh()
        output = await asyncio.to_thread(herdr.execute, "read", target)
        self.notify(
            f"{target} · {terminals.get(target, {}).get('template', 'Herdr')}", output
        )

    async def snapshots(self, cmd, name):
        from src import sessions
        from src.popup import SelectOption, SelectPopup, ConfirmPopup

        if self.remote:
            raise ValueError("Return with /agent frea to manage native conversations.")
        if cmd == "/save":
            path = await asyncio.to_thread(sessions.save, name, self.session)
            self.notify("Saved locally", str(path))
            return
        if not name:
            names = await asyncio.to_thread(sessions.names)
            if not names:
                self.notify(
                    "Sessions", "Use /save NAME to save a conversation in this project."
                )
                return
            name = await self.show_dialog(
                SelectPopup("Project sessions", [SelectOption(n, n) for n in names])
            )
            if not name:
                return
        snapshot = await asyncio.to_thread(sessions.load, name)
        popup = ConfirmPopup(
            f"Open {name}?",
            f"Saved model · {snapshot['model']}\nActive model · {self.session.current_model}\nFuture prompts can share restored messages with the active provider.",
        )
        popup._focus_yes = False
        if await self.show_dialog(popup):
            self.saved_history = self.session.history.copy()
            self.restore_history(snapshot["history"])

    def restore_history(self, history):
        self.reset_session()
        self.session.history = history
        for msg in history:
            self.add_card(msg["role"], msg["role"], msg["content"])
        self.session.last_response = history[-1]["content"]

    async def mode_command(self, command, arg):
        from src.popup import ConfirmPopup, SelectOption, SelectPopup

        if self.remote:
            raise ValueError(
                "External CLI permissions are separate. Return with /agent frea."
            )
        executor = self.agent_loop.executor
        target = arg.lower()
        if command == "/yolo":
            if target not in ("", "on", "off"):
                raise ValueError("Use /yolo on or /yolo off")
            target = "ask" if target == "off" else "yolo"
        elif not target:
            target = await self.show_dialog(
                SelectPopup(
                    title=f"Native permissions · {executor.mode.upper()}",
                    current=executor.mode,
                    options=[
                        SelectOption("Ask", "ask", "Confirm sensitive operations"),
                        SelectOption(
                            "Coordinator",
                            "coordinator",
                            "Auto-approve enabled Herdr tasks",
                        ),
                        SelectOption("YOLO", "yolo", "Auto-approve all native tools"),
                    ],
                )
            )
            if not target:
                return
        if target not in executor.MODES:
            raise ValueError("Use /mode ask, coordinator or yolo")
        if target == "coordinator" and not self.repl.delegated:
            raise ValueError(
                "Coordinator needs hc and enabled templates. Start Frea with --templates reviewer,researcher outside an HC terminal."
            )
        if target != executor.mode and target != "ask":
            from textwrap import fill

            prompt = ConfirmPopup(
                f"Enable {target.upper()}?",
                fill(executor.MODES[target], width=68)
                + "\nApplies until /mode ask or exit, including new chats.\n"
                + os.getcwd()
                + "\nHerdr templates · "
                + (", ".join(sorted(self.repl.delegated)) or "none"),
            )
            prompt._focus_yes = False
            if not await self.show_dialog(prompt):
                return
        executor.set_mode(target)
        self.notify("Native permissions · " + target.upper(), executor.mode_description)

    async def open_workspace(self, cmd, arg):
        from prompt_toolkit.application import run_in_terminal
        from src import workspace
        from src.popup import ConfirmPopup, SelectOption, SelectPopup

        args = arg.split()
        if cmd == "/harness" and not args:
            options = [SelectOption("Status", "list", "Installed CLIs, HC and tmux")]
            for name in workspace.HARNESSES:
                installed = workspace.shutil.which(name)
                action = "login" if installed else "install"
                options.append(
                    SelectOption(
                        name,
                        f"{action} {name}",
                        "Sign in using the native CLI"
                        if installed
                        else "Install with npm",
                    )
                )
            selected = await self.show_dialog(
                SelectPopup(title="Agent harnesses", options=options)
            )
            if not selected:
                return
            args = selected.split()
        if cmd == "/harness":
            if args == ["list"]:
                self.notify("Agent harnesses", workspace.inventory())
                return
            if len(args) != 2:
                raise ValueError(workspace.HELP)
            argv = workspace.setup_command(*args)
            if args[0] == "install":
                popup = ConfirmPopup("Install global npm package?", " ".join(argv))
                popup._focus_yes = False
                if not await self.show_dialog(popup):
                    return
        elif not args:
            live = await asyncio.to_thread(workspace.live_panes)
            while True:
                options = [SelectOption("Terminal", "shell", "Interactive shell")]
                for name in workspace.HARNESSES:
                    if workspace.shutil.which(name):
                        options.append(SelectOption(name, name, "Open native CLI"))
                if workspace.shutil.which("opencode"):
                    options.append(
                        SelectOption(
                            "OpenCode + HeLa",
                            "opencode+hela",
                            "Filtered HeLa MCP tools · ask",
                        )
                    )
                options.extend(
                    SelectOption(f"Resume {address}", address, agent)
                    for address, agent in live.items()
                    if address not in args
                )
                if len(args) >= 2:
                    options.insert(
                        0, SelectOption("Open split", "open", " + ".join(args))
                    )
                title = (
                    "Open terminal"
                    if cmd == "/spawn"
                    else "Add pane · " + (" + ".join(args) or "Choose first")
                )
                choice = await self.show_dialog(
                    SelectPopup(title=title, options=options)
                )
                if not choice:
                    return
                if choice == "open":
                    break
                args.append(choice)
                if cmd == "/spawn":
                    break
        code = await run_in_terminal(
            lambda: workspace.execute(cmd[1:], args), in_executor=True
        )
        if code:
            raise ValueError(f"{cmd} exited with status {code}")
        self.notify(
            "Back in Frea",
            "Use hc ls to find detached terminals."
            if cmd != "/harness"
            else workspace.inventory(),
        )

    async def _handle_slash_command(self, text: str) -> None:
        parts = text.split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "/tasks":
            await self.task_board(arg)
            return
        if cmd in ("/spawn", "/split", "/harness"):
            await self.open_workspace(cmd, arg)
            return
        if cmd == "/coordinate":
            if self.remote:
                raise ValueError("Return with /agent frea before coordinating.")
            if not arg:
                self.notify(
                    "Coordinator",
                    "/coordinate TASK or /coordinate @TEMPLATE TASK\nPreview with /agents route TASK",
                )
                return
            await self._run_agent_task("/coordinate " + arg)
            return
        if cmd in ("/mode", "/yolo"):
            await self.mode_command(cmd, arg)
            return
        if cmd in ("/save", "/sessions"):
            await self.snapshots(cmd, arg)
            return
        if cmd == "/usage":
            self.notify("Native usage", self.agent_loop.usage.summary())
            return
        if cmd == "/persona":
            from src.persona import persona_status

            if self.remote:
                self.notify(
                    "External session",
                    "The external CLI controls this session. Return with /agent frea.",
                )
            elif arg not in ("", "reload"):
                self.notify("Persona", "Use /persona or /persona reload")
            else:
                if arg:
                    await asyncio.to_thread(self.agent_loop.load_persona)
                    self.reset_session()
                    self.saved_history = []
                self.notify(
                    "Persona reloaded · new context" if arg else "Persona",
                    persona_status(),
                )
            return
        if cmd == "/agents":
            from src import herdr

            if self.remote:
                self.notify("Herdr Core", "Use /agent frea to manage Frea's sub-agents")
                return
            if arg.split(" ", 1)[0] in ("status", "jobs", "route", "history"):
                executor = self.agent_loop.executor
                backend = getattr(executor.registry, "coordinator", None)
                if not backend:
                    self.notify("Coordinator", "Local tools")
                    return
                detail = (
                    backend.history()
                    if arg == "history"
                    else await asyncio.to_thread(backend.inspect, arg)
                )
                self.notify("Coordinator · " + executor.mode.upper(), detail)
                return
            if not arg:
                await self.agent_picker()
                return
            if arg in ("help", "--help"):
                self.notify("Herdr Core", herdr.HELP)
                return
            action, target, text_arg = herdr.parse(arg)
            if action in ("run", "send", "interrupt"):
                if not await self.approve(
                    "hc " + action, {"target": target, "task": text_arg}
                ):
                    self.notify("Herdr Core", "Cancelled")
                    return
            self.activity = f"Herdr · {action}"
            self.refresh()
            self.notify(
                "Herdr Core",
                await asyncio.to_thread(herdr.execute, action, target, text_arg),
            )
            return
        if cmd == "/hela":
            await self.hela_command(arg)
            return
        if cmd in ("/connect", "/agent", "/disconnect", "/new", "/resume"):
            await self.connection(cmd, arg)
            return
        if self.remote and cmd == "/model":
            from src.popup import SelectOption, SelectPopup

            models = await self.remote.list_models()
            if not models:
                self.notify("Agent", "Model selection unavailable for this CLI")
                return
            selected = arg or await self.show_dialog(
                SelectPopup(
                    title="Agent model",
                    current=self.remote.model,
                    options=[SelectOption(label, key) for key, label in models.items()],
                )
            )
            if selected:
                await self.remote.choose(selected)
                self.session.current_model = self.remote.name + "/" + selected
                self.notify("Model", self.session.current_model)
            return
        if self.remote and cmd in ("/compact", "/mcp", "/skills", "/status"):
            self.notify(
                "Agent",
                await self.remote.status()
                if cmd == "/status"
                else "Managed by the external CLI",
            )
            return
        if cmd in ("/exit", "/quit"):
            from src.popup import ConfirmPopup

            popup = ConfirmPopup(title="Exit Frea", message="End this session?")
            confirmed = await self.show_dialog(popup)
            if confirmed and self.app:
                await self.disconnect()
                self.app.exit()
            return

        if cmd == "/model":
            if not arg:
                from src.popup import SelectPopup, fetch_gateway_models

                from src.popup import SelectOption

                options = [
                    SelectOption(m, m)
                    for m in dict.fromkeys(
                        [
                            self.session.current_model,
                            "openrouter/auto",
                            "gpt-4o",
                            "gemini-2.5-flash",
                            "kilo-auto/free",
                        ]
                    )
                ]
                popup = SelectPopup(
                    title="Switch Model",
                    options=options,
                    current=self.session.current_model,
                    placeholder="Search models…",
                )

                async def refresh_catalog():
                    models = await asyncio.to_thread(fetch_gateway_models)
                    popup.replace_options(models)
                    self.refresh()

                catalog = asyncio.create_task(refresh_catalog())
                try:
                    chosen = await self.show_dialog(popup)
                finally:
                    catalog.cancel()
                if chosen:
                    try:
                        self.repl._switch_model(chosen)
                        self.clear_transcript()
                        self.saved_history = []
                        self.session.current_model = chosen
                        self.add_card("note", "Model", f"Switched model → {chosen}")
                    except Exception as exc:
                        self.add_card(
                            "error", "Error", f"Failed to switch model: {exc}"
                        )
            else:
                try:
                    self.repl._switch_model(arg)
                    self.clear_transcript()
                    self.saved_history = []
                    self.session.current_model = arg
                    self.add_card("note", "Model", f"Switched model → {arg}")
                except Exception as exc:
                    self.add_card("error", "Error", f"Failed to switch model: {exc}")
            if self.app:
                self.app.invalidate()
            return

        if cmd == "/mcp":
            from src.popup import McpPopup

            popup = McpPopup()
            changed = await self.show_dialog(popup)
            if changed and self.agent_loop and hasattr(self.agent_loop, "executor"):
                await asyncio.to_thread(self.agent_loop.executor.reload_mcp_servers)
                self.repl.update_tools()
                tools_cnt, mcp_cnt = self.repl.get_stats()
                self.add_card(
                    "note",
                    "MCP",
                    f"Reloaded MCP servers: {mcp_cnt} connected, {tools_cnt} total tools active.",
                )
            if self.app:
                self.app.invalidate()
            return

        if cmd == "/collapse":
            if not self.collapse_last():
                self.add_card("note", "Info", "Nothing to collapse.")
            self._user_scrolled_line = None
            if self.app:
                self.app.invalidate()
            return

        if cmd == "/expand":
            if not self.expand_last():
                self.add_card("note", "Info", "Nothing to expand.")
            self._user_scrolled_line = None
            if self.app:
                self.app.invalidate()
            return

        if cmd == "/clear":
            self.cards.clear()
            self._ends.clear()
            self._total_lines = 0
            self._user_scrolled_line = None
            if self.app:
                self.app.invalidate()
            return

        if cmd == "/compact":
            from src.providers import compact_history

            initial_len = len(self.session.history)
            self.session.history = compact_history(
                self.session.history, max_messages=10
            )
            self.add_card(
                "note",
                "Compact",
                f"Compacted history from {initial_len} to {len(self.session.history)} items.",
            )
            self._user_scrolled_line = None
            if self.app:
                self.app.invalidate()
            return

        res = handle_slash_command(text, self.session)
        if res.output:
            self.add_card("note", "Command", res.output)
        if res.exit_requested and self.app:
            self.app.exit()
        self._user_scrolled_line = None
        if self.app:
            self.app.invalidate()

    def refresh(self):
        if self.app:
            self.app.invalidate()

    async def approve(self, name, args):
        import json
        import difflib
        from pathlib import Path
        from src.popup import ConfirmPopup

        details = json.dumps(args, ensure_ascii=False, indent=2)
        if name in ("write_file", "file_write", "patch_file", "file_patch"):
            path = Path(args["path"])
            if path.is_file() and path.stat().st_size <= 256000:
                before = await asyncio.to_thread(path.read_text)
                after = args.get("content")
                if after is None:
                    old = args.get("old_text", args.get("target"))
                    new = args.get("new_text", args.get("replacement"))
                    after = (
                        before.replace(old, new, 1) if old and new is not None else new
                    )
                if after is not None:
                    details += "\n" + "".join(
                        difflib.unified_diff(
                            before.splitlines(True),
                            after.splitlines(True),
                            fromfile=str(path),
                            tofile=str(path),
                        )
                    )
        popup = ConfirmPopup("Allow once · " + name, os.getcwd() + "\n" + details)
        popup._focus_yes = False
        try:
            return await asyncio.wait_for(self.show_dialog(popup), 120)
        except TimeoutError:
            return False

    def notify(self, title, message):
        card = self.add_card("note", title, message)
        if title == "Login":
            self.login_card = card
        self.refresh()

    def reset_session(self):
        self.repl.reset_context()
        self.clear_transcript()

    def clear_transcript(self):
        self.cards.clear()
        self._ends.clear()
        self._user_scrolled_line = None
        self._total_lines = 0

    async def disconnect(self):
        if self.remote:
            await self.remote.close()
            self.remote = None
            self.session.current_model, self.session.current_provider = (
                self.local_identity
            )
            self.reset_session()

    async def connection(self, cmd, arg):
        from src.external import ExternalAgent
        from src.popup import SelectOption, SelectPopup

        if cmd in ("/connect", "/agent") and not arg:
            arg = await self.show_dialog(
                SelectPopup(
                    title="Frea · models and external sessions",
                    current=self.remote.name if self.remote else "frea",
                    options=[
                        SelectOption(
                            "Frea", "frea", "Return to the Frea persona", "Native"
                        ),
                        SelectOption(
                            "OpenAI",
                            "openai",
                            "OPENAI_API_KEY",
                            "Model providers for Frea",
                        ),
                        SelectOption(
                            "OpenRouter",
                            "openrouter",
                            "OPENROUTER_API_KEY",
                            "Model providers for Frea",
                        ),
                        SelectOption(
                            "Codex",
                            "codex",
                            "ChatGPT or existing account",
                            "External CLI · separate persona",
                        ),
                        SelectOption(
                            "Codex device login",
                            "codex device",
                            "Use a verification code",
                            "External CLI · separate persona",
                        ),
                        SelectOption(
                            "Gemini CLI",
                            "gemini",
                            "Agent Client Protocol",
                            "External CLI · separate persona",
                        ),
                    ],
                )
            )
            if not arg:
                return
        if cmd in ("/agent", "/connect") and arg in ("openai", "openrouter"):
            key = arg.upper() + "_API_KEY"
            if not os.getenv(key):
                raise ValueError(
                    f"Set {key} before starting Frea. Never paste keys into chat."
                )
            await self.disconnect()
            model = "gpt-4o" if arg == "openai" else "openrouter/auto"
            await self._handle_slash_command("/model " + model)
            return
        if cmd == "/disconnect" or (cmd in ("/agent", "/connect") and arg == "frea"):
            await self.disconnect()
            self.notify("Frea", self.session.current_model)
            return
        if cmd in ("/new", "/resume"):
            if self.remote:
                await self.remote.new(cmd == "/resume")
                self.session.current_model = self.remote.name + "/" + self.remote.model
            elif cmd == "/resume":
                if not self.saved_history:
                    raise ValueError("No previous local conversation")
                previous = self.saved_history
                self.saved_history = self.session.history.copy()
                self.restore_history(previous)
                return
            else:
                self.saved_history = self.session.history.copy()
            self.reset_session()
            self.notify(
                "Conversation", "Resumed" if cmd == "/resume" else "New context"
            )
            return
        name, _, auth = arg.partition(" ")
        candidate = ExternalAgent(name, self.approve, self.notify)
        self.notify("Connecting", name + " · Ctrl+C to cancel")
        try:
            await asyncio.wait_for(candidate.connect(auth), 300)
        except BaseException:
            await candidate.close()
            if candidate.methods:
                self.notify(
                    "Authentication",
                    "Use /connect gemini <method> · "
                    + ", ".join(m["id"] for m in candidate.methods),
                )
            raise
        finally:
            if self.login_card in self.cards:
                self.cards.remove(self.login_card)
                self._ends.clear()
                for index, card in enumerate(self.cards):
                    self._track_card(card, index)
            self.login_card = None
        await self.disconnect()
        self.local_identity = self.session.current_model, self.session.current_provider
        self.saved_history = []
        self.remote = candidate
        self.reset_session()
        self.session.current_provider = name
        self.session.current_model = name + "/" + candidate.model
        self.notify("Connected", self.session.current_model)

    async def dispatch(self, text):
        self.active = asyncio.current_task()
        try:
            if text.startswith("/"):
                await self._handle_slash_command(text)
            else:
                await self._run_agent_task(text)
        except asyncio.CancelledError:
            if self.remote:
                await self.disconnect()
            if self.activity in ("Herdr · run", "Herdr · send", "Herdr · interrupt"):
                self.notify(
                    "Herdr Core",
                    "Stopped waiting. The request may still run. Check /agents list before retrying.",
                )
            else:
                self.notify("Cancelled", "Operation interrupted")
        except Exception as exc:
            self.add_card("error", "Error", str(exc) or type(exc).__name__)
        finally:
            self.is_running = False
            self.active = None
            self.activity = ""
            self.refresh()

    async def _run_agent_task(self, text):
        from src.providers import OpenAIProvider

        self.is_running = True
        self.add_card("user", "You", text)
        answer = self.add_card(
            "assistant",
            "Assistant",
            "",
            status="Thinking…",
            model=self.session.current_model,
        )
        self.refresh()
        loop = asyncio.get_running_loop()
        agent = self.agent_loop
        pending = []
        tools = []
        started = loop.time()

        def flush():
            if pending:
                answer.body += "".join(pending)
                pending.clear()
                answer.status = None
                self.refresh()

        async def tick():
            deadline = started + 0.2
            frame = 0
            while True:
                await asyncio.sleep(
                    min(self.interval, 1 / self.fps)
                    if self.motion == "normal"
                    else self.interval
                )
                flush()
                now = loop.time()
                if (
                    now < deadline
                    or self._is_dialog_active
                    or self._user_scrolled_line is not None
                ):
                    continue
                changed = False
                if tools:
                    elapsed = f"running · {int(now-started)}s"
                    if self.activity == "Delegating":
                        backend = getattr(agent.executor.registry, "coordinator", None)
                        if backend and (active := backend.progress()):
                            from src.display import fit

                            elapsed = f"{fit(active,36)} · {int(now-started)}s"
                    if tools[-1].status != elapsed:
                        tools[-1].status = elapsed
                        changed = True
                if (
                    self.motion == "normal"
                    and answer.status
                    and not answer.status.startswith("Stopping")
                ):
                    frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
                    label = answer.status.lstrip(frames + " ")
                    answer.status = frames[frame % len(frames)] + " " + label
                    frame += 1
                    changed = True
                if changed:
                    self.refresh()
                interval = 1 / self.fps if self.motion == "normal" else 1
                deadline += (int((now - deadline) / interval) + 1) * interval

        def tool_start(name, args):
            nonlocal started
            started = loop.time()
            flush()
            from src.display import fit

            label = "$ " + name
            if name in ("delegate_agent", "delegate_team"):
                jobs = args.get("tasks") if name == "delegate_team" else [args]
                names = (
                    ", ".join(
                        str(job.get("template", ""))
                        for job in jobs
                        if isinstance(job, dict)
                    )
                    if isinstance(jobs, list)
                    else ""
                )
                label = "Herdr · " + fit(names or "team", 44)
                self.activity = "Delegating"
            answer.status = "Running " + label.removeprefix("$ ") + "…"
            tools.append(self.add_card("tool", label, "", status="running"))
            self.refresh()

        def tool_end(output, success):
            if tools:
                card = tools.pop()
                elapsed = loop.time() - started
                card.status = "✓ completed" if success else "failed"
                if success and elapsed >= 1:
                    card.status += f" · {elapsed:.1f}s"
                card.finish_tool(output, success)
            self.activity = ""
            answer.status = "Processing…"
            self.refresh()

        ticker = asyncio.create_task(tick())
        try:
            if self.remote:
                try:
                    await self.remote.run(text, pending.append)
                except BaseException:
                    flush()
                    partial = answer.body
                    await self.disconnect()
                    if partial:
                        self.notify("Partial response", partial)
                    self.notify("Disconnected", "Returned to Frea")
                    raise
                flush()
            else:
                agent.history = self.session.history
                agent.cancelled.clear()
                provider = agent.provider
                executor = agent.executor
                old = agent.on_tool_call, agent.on_tool_result, executor.confirm_fn
                agent.on_tool_call = lambda n, a: loop.call_soon_threadsafe(
                    tool_start, n, a
                )
                agent.on_tool_result = lambda n, a, r: loop.call_soon_threadsafe(
                    tool_end, r, agent.tool_success
                )

                def confirm(n, a):
                    if agent.cancelled.is_set():
                        return False
                    return asyncio.run_coroutine_threadsafe(
                        self.approve(n, a), loop
                    ).result()

                executor.confirm_fn = confirm
                if isinstance(provider, OpenAIProvider):
                    provider.on_delta = lambda chunk: loop.call_soon_threadsafe(
                        pending.append, chunk
                    )
                    provider.cancelled = agent.cancelled
                try:
                    from src.tools import command_cancel

                    self.local_running = True
                    token = command_cancel.set(agent.cancelled)
                    try:
                        result = await asyncio.to_thread(agent.run, text)
                    finally:
                        self.local_running = False
                        command_cancel.reset(token)
                finally:
                    agent.on_tool_call, agent.on_tool_result, executor.confirm_fn = old
                    if isinstance(provider, OpenAIProvider):
                        provider.on_delta = None
                flush()
                if agent.cancelled.is_set():
                    raise InterruptedError("Cancelled")
                if not result.success:
                    raise RuntimeError(result.final_answer)
                answer.body = result.final_answer
            answer.collapsed = self.session.response_collapsed
            if not self.remote:
                self.session.record_turn(text, answer.body)
        except Exception as exc:
            self.add_card("error", "Error", str(exc) or type(exc).__name__)
        finally:
            ticker.cancel()
            answer.status = None
            self.is_running = False
            self.refresh()

    def run(self) -> int:
        from prompt_toolkit.application import Application
        from prompt_toolkit.filters import Condition
        from prompt_toolkit.key_binding import (
            DynamicKeyBindings,
            KeyBindings,
            merge_key_bindings,
        )
        from prompt_toolkit.layout import FloatContainer, HSplit, Layout, VSplit, Window

        from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl

        @Condition
        def _not_dialog() -> bool:
            return not self._is_dialog_active

        def _get_dialog_kb() -> Optional[KeyBindings]:
            return self._dialog_kb

        kb = KeyBindings()

        @kb.add("escape", "enter", filter=_not_dialog)
        def _newline(event):
            self.input_buffer.newline()

        @kb.add("enter", filter=_not_dialog)
        def _send(event):
            self.input_buffer.validate_and_handle()

        @kb.add("c-o", filter=_not_dialog)
        def _toggle_fold(event: Any) -> None:
            self.toggle_last_foldable()

        @kb.add("c-c", filter=_not_dialog)
        def _cancel(event: Any) -> None:
            if self.is_running:
                if self.hela_running:
                    self.notify(
                        "HeLa",
                        "Call already sent. Waiting for the runtime to finish or time out.",
                    )
                    return
                if not self.local_running:
                    if self.active:
                        self.active.cancel()
                else:
                    if (
                        self.activity == "Delegating"
                        and not self.agent_loop.cancelled.is_set()
                    ):
                        self.notify(
                            "Herdr Core",
                            "Frea will stop after the call returns. Check /agents list for ongoing work.",
                        )
                    self.agent_loop.cancelled.set()
                    for card in reversed(self.cards):
                        if card.kind == "assistant":
                            card.status = "Stopping…"
                            break
            elif self.input_buffer.text:
                self.input_buffer.reset()
            else:
                event.app.exit()

        @kb.add("c-d", filter=_not_dialog)
        def _eof(event: Any) -> None:
            if not self.input_buffer.text and not self.is_running:
                event.app.exit()

        @kb.add("pageup", filter=_not_dialog)
        def _pageup(event: Any) -> None:
            self.scroll_up(10)

        @kb.add("pagedown", filter=_not_dialog)
        def _pagedown(event: Any) -> None:
            self.scroll_down(10)

        app_kb = merge_key_bindings([DynamicKeyBindings(_get_dialog_kb), kb])

        transcript_control = FormattedTextControl(
            self._get_transcript_tokens,
            focusable=False,
            get_cursor_position=self._get_cursor_position,
        )

        transcript_window = Window(
            content=transcript_control,
            wrap_lines=True,
            always_hide_cursor=True,
        )

        from prompt_toolkit.layout import Dimension

        self.input_window = Window(
            BufferControl(buffer=self.input_buffer),
            height=lambda: Dimension.exact(
                min(6, self.input_buffer.document.line_count)
            ),
            wrap_lines=True,
        )

        prompt_window = VSplit(
            [
                Window(
                    FormattedTextControl([("class:prompt", "❯ ")]),
                    width=2,
                    dont_extend_width=True,
                ),
                self.input_window,
            ]
        )

        def status_tokens():
            from src.display import footer

            state = (
                "Menu"
                if self._is_dialog_active
                else self.activity or "Working"
                if self.is_running
                else "Idle"
            )
            executor = getattr(self.agent_loop, "executor", None)
            mode = getattr(executor, "mode", "ask")
            if not self.remote and mode in ("yolo", "coordinator"):
                state = mode.upper() + " · " + state
            return footer(
                self.app.output.get_size().columns,
                self.session.current_model,
                state,
                0 if self.remote else self.repl.hela_count,
                usage=None if self.remote else getattr(self.agent_loop, "usage", None),
            )

        status_bar = Window(
            FormattedTextControl(status_tokens),
            height=1,
            wrap_lines=False,
            style="bg:#1c1e2b",
        )

        root = HSplit(
            [
                transcript_window,
                Window(height=1, char="─", style=f"fg:{self.theme.border_subtle}"),
                prompt_window,
                status_bar,
            ]
        )

        float_container = FloatContainer(
            content=root,
            floats=self._dialog_floats,
        )

        from src.popup import POPUP_STYLE_DICT

        pt_style = Style.from_dict(
            {
                "prompt": f"{self.theme.primary} bold",
                **POPUP_STYLE_DICT,
            }
        )

        self.app = Application(
            layout=Layout(float_container, focused_element=self.input_window),
            key_bindings=app_kb,
            style=pt_style,
            mouse_support=True,
            full_screen=True,
            min_redraw_interval=0.016,
        )

        try:

            async def run_app():
                try:
                    await self.app.run_async()
                finally:
                    if self.remote:
                        await self.remote.close()

            asyncio.run(run_app())
        except (KeyboardInterrupt, EOFError):
            pass

        return 0


class OpenCodeREPL:
    """Coordinate terminal and stream sessions."""

    def __init__(
        self,
        agent_loop: Optional[AgentLoop] = None,
        agent: Optional[AgentLoop] = None,
        session: Optional[SessionState] = None,
        session_state: Optional[SessionState] = None,
        theme: Theme = THEME,
    ):
        self.agent_loop = agent_loop or agent
        self.session = session or session_state or SessionState()
        self.theme = theme
        self._active_out_stream: Optional[TextIO] = None
        self._current_status: Optional[Any] = None

        # Register model switcher so /model propagates to live provider
        self.session.on_model_switch = self._switch_model
        self.update_tools()
        if isinstance(self.agent_loop, AgentLoop) and hasattr(
            self.agent_loop, "provider"
        ):
            self.session.current_provider = self._provider_name(
                self.agent_loop.provider
            )

        # Wire live tool execution streaming into agent loop
        if self.agent_loop:
            if not getattr(self.agent_loop, "on_tool_call", None):
                self.agent_loop.on_tool_call = self._on_tool_call
            if not getattr(self.agent_loop, "on_tool_result", None):
                self.agent_loop.on_tool_result = self._on_tool_result

    def update_tools(self):
        registry = getattr(getattr(self.agent_loop, "executor", None), "registry", None)
        definitions = getattr(registry, "_tools", {})
        self.session.tool_names = list(definitions)
        delegate = (
            definitions.get("delegate_agent")
            if "delegate_agent" in self.session.tool_names
            else None
        )
        self.delegated = (
            set(delegate.parameters["properties"]["template"]["enum"])
            if delegate
            else set()
        )
        self.hela_count = sum(
            n.startswith("hela-runtime_") for n in self.session.tool_names
        )

    @staticmethod
    def _provider_name(provider):
        return type(provider).__name__.removesuffix("Provider").lower()

    def reset_context(self):
        backend = getattr(
            getattr(getattr(self.agent_loop, "executor", None), "registry", None),
            "coordinator",
            None,
        )
        if backend:
            backend.reset()
        self.session.history.clear()
        self.session.last_response = ""
        if isinstance(self.agent_loop, AgentLoop):
            self.agent_loop.history = self.session.history

    def _switch_model(self, model_name: str) -> None:
        """Hot-swap the underlying provider when the user types /model <name>."""
        from src.providers import get_provider

        new_provider = get_provider(model_name)
        self.reset_context()
        if self.agent_loop:
            self.agent_loop.provider = new_provider
        self.session.current_provider = self._provider_name(new_provider)

    def _on_tool_call(self, name: str, args: Dict[str, Any]) -> None:
        from src.cards import render_tool_call

        if self._current_status:
            self._current_status.update(
                f"[bold {self.theme.secondary}]Running[/] [dim]{name}…[/]"
            )

        banner = render_tool_call(name, args, theme=self.theme)
        if self._active_out_stream and self._active_out_stream != sys.stdout:
            self._active_out_stream.write(f"{banner}\n")
            self._active_out_stream.flush()
        else:
            console.print(banner)

    def _on_tool_result(self, name: str, args: Dict[str, Any], result: str) -> None:
        from src.cards import render_tool_result

        if self._current_status:
            self._current_status.update(
                f"[bold {self.theme.primary}]Processing response…[/] [dim]({self.session.current_model})[/]"
            )

        banner = render_tool_result(name, args, result, theme=self.theme)
        if self._active_out_stream and self._active_out_stream != sys.stdout:
            self._active_out_stream.write(f"{banner}\n")
            self._active_out_stream.flush()
        else:
            console.print(banner)

    def get_stats(self) -> Tuple[int, int]:
        """Compute active tools count and connected MCP servers count."""
        tools_count = 11
        mcp_count = 0
        if (
            self.agent_loop
            and hasattr(self.agent_loop, "executor")
            and hasattr(self.agent_loop.executor, "registry")
        ):
            reg = self.agent_loop.executor.registry
            if hasattr(reg, "_tools"):
                tools_count = len(reg._tools)
            if hasattr(reg, "_mcp_clients"):
                mcp_count = len(reg._mcp_clients)
        return tools_count, mcp_count

    def get_prompt_tokens(self) -> list[tuple[str, str]]:
        """Return styled prompt tokens for prompt_toolkit."""
        return [("class:prompt", "❯ ")]

    def get_status_display(self) -> str:
        """Return formatted status text for the active session."""
        res = handle_slash_command("/status", self.session)
        return res.output or ""

    def handle_input(self, line: str) -> Tuple[bool, str]:
        """Process a single input line, dispatching to slash commands or agent loop."""
        if isinstance(self.agent_loop, AgentLoop) and hasattr(
            self.agent_loop, "provider"
        ):
            self.agent_loop.history = self.session.history
        text = line.strip()
        if not text:
            return False, ""

        if text.startswith("/") and text.split(maxsplit=1)[0] != "/coordinate":
            parts = text.split(maxsplit=1)
            cmd = parts[0].lower()
            arg = parts[1].strip() if len(parts) > 1 else ""

            executor = getattr(self.agent_loop, "executor", None)
            if cmd in ("/mode", "/yolo"):
                if not executor:
                    raise ValueError("No native executor")
                if (cmd, arg.lower()) in (("/mode", "ask"), ("/yolo", "off")):
                    executor.set_mode("ask")
                elif cmd != "/mode" or arg:
                    raise ValueError(
                        "Use /mode ask or /yolo off. Select elevated permissions at startup."
                    )
                return False, "Native permissions · " + executor.mode.upper()
            if cmd == "/tasks":
                from src.tasks import command

                return False, command(arg)
            if cmd == "/usage" and self.agent_loop:
                return False, self.agent_loop.usage.summary()
            if cmd == "/agents" and executor:
                backend = getattr(executor.registry, "coordinator", None)
                if not backend:
                    raise ValueError("Coordinator unavailable")
                return (
                    False,
                    backend.history()
                    if arg == "history"
                    else backend.inspect(arg or "status"),
                )
            if cmd == "/new":
                self.reset_context()
                return False, "New conversation"
            if cmd == "/hela" and self.agent_loop:
                from src.hela import report

                action, _, query = arg.partition(" ")
                try:
                    return False, report(
                        self.agent_loop.executor.registry, action or "status", query
                    )
                except ValueError as exc:
                    return False, str(exc)
            # /model with no arg → interactive popup picker
            if cmd == "/model" and not arg and sys.stdin.isatty():
                from src.popup import model_select_popup

                chosen = model_select_popup(self.session.current_model)
                if chosen:
                    try:
                        self._switch_model(chosen)
                        self.session.current_model = chosen
                        return False, f"Switched model → {chosen}"
                    except Exception as exc:
                        return False, f"Failed to switch model: {exc}"
                return False, ""

            # /mcp with tty → interactive MCP manager popup
            if cmd == "/mcp" and sys.stdin.isatty():
                from src.popup import mcp_popup

                changed = mcp_popup()
                if changed and self.agent_loop and hasattr(self.agent_loop, "executor"):
                    self.agent_loop.executor.reload_mcp_servers()
                    tools_cnt, mcp_cnt = self.get_stats()
                    return (
                        False,
                        f"Reloaded MCP servers: {mcp_cnt} connected, {tools_cnt} total tools active.",
                    )
                return False, ""

            # /exit / /quit with tty → confirm popup
            if cmd in ("/exit", "/quit") and sys.stdin.isatty():
                from src.popup import ConfirmPopup

                confirmed = ConfirmPopup(
                    title="Exit Frea",
                    message="End this session?",
                ).run()
                if confirmed:
                    return True, "Exiting Frea session."
                return False, ""

            res = handle_slash_command(text, self.session)
            if res.failed:
                raise ValueError(res.output)
            return res.exit_requested, res.output or ""

        if not self.agent_loop:
            return False, "Agent loop is not initialized."

        # Active loading / thinking / processing indicator for interactive REPL
        if sys.stdin.isatty() and (
            not self._active_out_stream or self._active_out_stream == sys.stdout
        ):
            with console.status(
                f"[bold {self.theme.primary}]Thinking…[/] [dim]({self.session.current_model})[/]",
                spinner="dots",
                spinner_style=f"bold {self.theme.primary}",
            ) as status:
                self._current_status = status
                try:
                    agent_result = self.agent_loop.run(text)
                finally:
                    self._current_status = None
        else:
            agent_result = self.agent_loop.run(text)

        if getattr(agent_result, "success", True):
            self.session.record_turn(text, agent_result.final_answer)
        from src.cards import render_response_card

        card = render_response_card(
            agent_result.final_answer,
            collapsed=self.session.response_collapsed,
            model=self.session.current_model,
            theme=self.theme,
        )
        return False, card

    def _build_key_bindings(self) -> Any:
        """Create prompt_toolkit KeyBindings supporting Ctrl+O response fold/expand."""
        from prompt_toolkit.key_binding import KeyBindings

        kb = KeyBindings()

        @kb.add("c-o")
        def _toggle_fold(event: Any) -> None:
            self.session.response_collapsed = not self.session.response_collapsed
            event.app.invalidate()

        return kb

    def run_repl(
        self,
        input_stream: Optional[TextIO] = None,
        output_stream: Optional[TextIO] = None,
    ) -> int:
        """Run interactive loop until exit requested or EOF reached."""
        in_stream = input_stream or sys.stdin
        out_stream = output_stream or sys.stdout
        self._active_out_stream = out_stream
        tools_cnt, mcp_cnt = self.get_stats()

        # Stream fallback for non-tty/unit testing
        if input_stream is not None or not sys.stdin.isatty():
            header = render_header(
                self.session.current_model,
                os.getcwd(),
                tools_count=tools_cnt,
                mcp_count=mcp_cnt,
                theme=self.theme,
            )
            out_stream.write(f"{header}\n")
            out_stream.flush()

            while True:
                try:
                    out_stream.write(f"\n[{self.session.current_model}] frea ❯ ")
                    out_stream.flush()

                    line = in_stream.readline()
                    if not line:
                        break

                    should_exit, message = self.handle_input(line)
                    if message:
                        out_stream.write(f"\n{message}\n")
                        out_stream.flush()

                    if should_exit:
                        break
                except ValueError as exc:
                    out_stream.write(f"Error: {exc}\n")
                    out_stream.flush()
                    return 2
                except (KeyboardInterrupt, EOFError):
                    out_stream.write("\nSession interrupted. Exiting.\n")
                    out_stream.flush()
                    break
            return 0

        # Full-screen interactive TUI
        tui = OpenCodeTUI(self)
        return tui.run()


InteractiveREPL = OpenCodeREPL
