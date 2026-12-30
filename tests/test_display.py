from unittest.mock import Mock

import pytest
from prompt_toolkit.utils import get_cwidth

from src.config import DEFAULT_CONFIG, load_frea_config
from src.display import fit, footer, welcome
from src.popup import SelectOption, SelectPopup


def plain(tokens):
    return "".join(t[1] for t in tokens)


@pytest.mark.parametrize(
    "width,height", [(32, 10), (40, 12), (60, 19), (80, 24), (110, 26), (120, 32)]
)
def test_welcome_and_footer_fit(width, height):
    home = plain(welcome(width, height, "/projects/" + "長" * 100, 87))
    assert max(map(get_cwidth, home.splitlines())) < width
    assert len(home.splitlines()) <= height - 4
    assert "/help" in home
    for state in ("Idle", "Working", "Menu"):
        for model in ("openrouter/auto", "模型" * 90):
            line = plain(footer(width, model, state, 87))
            assert get_cwidth(line) <= width
            assert state in line and line.endswith("/help")
            if width >= 40 and model == "openrouter/auto":
                assert line.count(model) == 1


def test_offline_and_external_home():
    assert "/mcp" in plain(welcome(80, 24, "/tmp", 0))
    remote = plain(welcome(80, 24, "/tmp", 87, remote=True))
    assert "87 tools" not in remote and "/hela tools" not in remote


def test_picker_cell_width_and_filter(monkeypatch):
    picker = SelectPopup(
        "Demo",
        [
            SelectOption("長" * 60, "a", "Test", "Genome"),
            SelectOption("Other", "b", "Example", "Enzyme"),
        ],
    )
    for width in (36, 76, 94):
        monkeypatch.setattr(picker, "_width", lambda: width)
        text = plain(picker._build_list_text())
        assert max(map(get_cwidth, text.splitlines())) <= width - 2
    picker._apply_filter("genome")
    assert "ENZYME" not in plain(picker._build_list_text())
    assert [o.value for o in picker._filtered] == ["a"]
    assert fit("北海島", 5) == "北海…"


def test_config_readonly_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(
        "src.config.ensure_config_scaffold", Mock(side_effect=PermissionError())
    )
    assert load_frea_config() == DEFAULT_CONFIG
    path = tmp_path / "frea/config.json"
    path.parent.mkdir()
    path.write_text('{"model":"custom"}')
    assert load_frea_config()["model"] == "custom"


def test_herdr_home_and_remote():
    home = plain(welcome(80, 24, "/tmp", 42, hc=True, delegated=2))
    assert "Herdr · 2 allowed" in home and "/agents" in home
    remote = plain(welcome(80, 24, "/tmp", 42, remote=True, hc=True))
    assert "/disconnect" in remote and "/agents" not in remote
    for width in range(25, 110):
        line = plain(footer(width, "模型" * 40, "Loading agents", 100))
        assert get_cwidth(line) <= width


@pytest.mark.parametrize("height", [22, 23])
def test_compact_coordinator_layout(height):
    for width in range(32, 161):
        home = plain(welcome(width, height, "長" * 80, 87, hc=True, delegated=3))
        assert len(home.splitlines()) <= height - 4
        line = plain(footer(width, "openrouter/auto", "COORDINATOR · Delegating", 87))
        assert get_cwidth(line) <= width
        if width == 40:
            assert "Coord" in line and "openrouter/auto" in line
