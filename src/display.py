"""Cell-aware layouts for the interactive Frea terminal."""

from prompt_toolkit.utils import get_cwidth

PEACH = "fg:#ffb88a bold"
VIOLET = "fg:#c4a7ff bold"
MUTED = "fg:#b4b9cb"
TEXT = "fg:#eeeef6"
GREEN = "fg:#83deb4 bold"

LOGO = (
    "█▀▀▀▀  █▀▀▀▄  █▀▀▀▀  ▄▀▀▀▄",
    "█▄▄▄   █▄▄▄▀  █▄▄▄   █▄▄▄█",
    "█      █  ▀▄  █      █   █",
    "▀      ▀   ▀  ▀▀▀▀▀  ▀   ▀",
)


def fit(value, width):
    """Keep a label inside its terminal cell budget."""
    value = " ".join(value.splitlines()).expandtabs(2)
    if width < 1:
        return ""
    if get_cwidth(value) <= width:
        return value
    used = 0
    for i, char in enumerate(value):
        used += get_cwidth(char)
        if used >= width:
            return value[:i] + "…"
    return value


def welcome(
    width, height, directory, count, remote=False, compact=False, hc=False, delegated=0
):
    width = max(1, width - 1)
    tokens = []

    def center(style, value):
        label = fit(value, width)
        tokens.append(
            (
                style,
                label.center(len(label) + width - get_cwidth(label)).rstrip() + "\n",
            )
        )

    if compact:
        tokens.append((PEACH, " FREA "))
        tokens.append((MUTED, fit(" /  " + directory, width - 6) + "\n"))
        return tokens

    large = width >= 54 and height >= 20
    if large:
        tokens.append(("", "\n" * max(1, (height - 17) // 2)))
        for line in LOGO:
            tokens.append(("", " " * ((width - len(line)) // 2)))
            tokens.extend([(VIOLET, line[:13]), (PEACH, line[13:] + "\n")])
        center(
            MUTED,
            "One persona. Many agents. One interface." if not remote else "F R E A",
        )
        tokens.append(("", "\n"))
    else:
        center(PEACH, "F R E A   /   CLI")
    center(TEXT, directory)
    if not remote:
        hela = f"● HeLa · {count} tools" if count else "HeLa offline · /mcp"
        herdr = f"Herdr · {delegated} allowed" if delegated else "Herdr · manual"
        if hc and get_cwidth(hela + herdr) + 5 <= width:
            center(TEXT, hela + "   │ " + herdr)
        else:
            center(GREEN if count else MUTED, hela)

    if height >= 12:
        tokens.append(("", "\n"))
    actions = [
        ("/connect", "Models and agents"),
        ("/agents", "Project agents")
        if hc and not remote
        else ("/disconnect", "Return to Frea")
        if remote
        else ("/model", "Select a model"),
        ("/hela tools", "Browse HeLa tools")
        if count and not remote
        else ("/status", "Session details"),
        ("/help", "View commands"),
    ]
    if large:
        center(MUTED, "─────────   Quick start   ─────────")
        tokens.append(("", "\n"))
    for cmd, desc in actions:
        if height < 12 and cmd not in ("/connect", "/help"):
            continue
        left = max(0, (width - 32) // 2)
        tokens.append((VIOLET, " " * left + fit(cmd.ljust(14), width)))
        tokens.append((TEXT, fit(desc, width - left - 14) + "\n"))
    if height >= 24:
        tokens.append(("", "\n"))
        center(MUTED, "Enter to send   ·   Esc then Enter for a new line")
    return tokens


def footer(width, model, state, count, usage=None):
    budget = max(0, width - 2)
    right = "/help" if width < 80 else "Ctrl+O fold   /help"
    if usage and usage.measured and width >= 100:
        mark = "+" if usage.measured < usage.calls else ""
        detail = f"{usage.inputs + usage.outputs:,}{mark} tok"
        if usage.priced == usage.calls:
            detail += f" · ${usage.cost:.4f}"
        if len(detail) + len(state) + len(right) + 40 < width:
            right = detail + "   " + right
    if width < 56 and state.startswith("COORDINATOR · "):
        state = "Coord · " + state.removeprefix("COORDINATOR · ")
        if width < 44:
            state = state.replace("Delegating", "Run")
    if budget < len(right) + len(state) + 5:
        return [(TEXT, fit(state, budget))]
    left = " " + state
    if count and width >= 56:
        left += f"   HeLa {count}"
    remaining = budget - len(left) - len(right)
    value = fit(model, remaining - 4) if remaining >= 10 else ""
    gap = max(1, width - len(left) - len(right) - get_cwidth(value) - 4)
    return [
        (GREEN if state == "Idle" else PEACH, left),
        (VIOLET, "   " + value),
        (MUTED, " " * gap + right),
    ]
