import subprocess
from types import SimpleNamespace

import pytest

from poed import capture
from poed.capture import grab_item_text, is_game_focused, _inject_copy

ITEM = "Item Class: Wands\nRarity: Magic\nVolatile Wand of the Apt\n"


def test_guard_matches_niri_app_id():
    assert is_game_focused("steam_app_2694490", _app_id="steam_app_2694490")
    assert not is_game_focused("steam_app_2694490", _app_id="firefox")


def test_guard_handles_no_focused_window(monkeypatch):
    monkeypatch.setattr(capture.niri, "focused_app_id", lambda: None)
    assert not is_game_focused("steam_app_2694490")


# ---------------------------------------------------------------------------
# _inject_copy return value
# ---------------------------------------------------------------------------


def test_inject_copy_returns_true_on_success(monkeypatch):
    """subprocess.run rc==0 → _inject_copy returns True."""
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    assert _inject_copy() is True


def test_inject_copy_returns_false_on_nonzero_rc(monkeypatch):
    """subprocess.run rc!=0 → _inject_copy returns False."""
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr="error"),
    )
    assert _inject_copy() is False


def test_inject_copy_returns_false_on_os_error(monkeypatch):
    """OSError (ydotool not found) → _inject_copy returns False."""
    def _raise(*a, **kw):
        raise OSError("not found")
    monkeypatch.setattr(subprocess, "run", _raise)
    assert _inject_copy() is False


def test_read_clipboard_survives_binary_content(monkeypatch):
    """Screenshot-to-clipboard puts PNG bytes there; must not raise (found live:
    UnicodeDecodeError crashed the price worker when clipboard held an image)."""
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=0, stdout=b"\x89PNG\r\n\x1a\n\x00binary", stderr=b""
        ),
    )
    text = capture._read_clipboard()
    assert isinstance(text, str)
    assert not capture._looks_like_item(text)


# ---------------------------------------------------------------------------
# grab_item_text retry logic
# ---------------------------------------------------------------------------


def test_grab_retries_inject_once_on_first_failure(monkeypatch):
    """If first inject returns False, grab retries once; if retry True, proceeds."""
    monkeypatch.setattr(capture, "is_game_focused", lambda gc: True)

    inject_calls = []

    def fake_inject():
        inject_calls.append(1)
        # First call fails, second succeeds.
        return len(inject_calls) > 1

    monkeypatch.setattr(capture, "_inject_copy", fake_inject)
    monkeypatch.setattr(capture, "_set_clipboard", lambda t: None)
    reads = iter(["stale-old", ITEM])
    monkeypatch.setattr(capture, "_read_clipboard", lambda: next(reads))

    result = grab_item_text("steam_app_2694490")

    assert result == ITEM
    assert len(inject_calls) == 2, f"Expected 2 inject calls, got {len(inject_calls)}"


def test_grab_changed_content_accepted(monkeypatch):
    monkeypatch.setattr(capture, "is_game_focused", lambda gc: True)
    monkeypatch.setattr(capture, "_set_clipboard", lambda t: None)
    monkeypatch.setattr(capture, "_inject_copy", lambda: True)
    reads = iter(["stale-old", ITEM])
    monkeypatch.setattr(capture, "_read_clipboard", lambda: next(reads))
    assert grab_item_text("steam_app_2694490") == ITEM


def test_grab_non_item_rejected(monkeypatch):
    monkeypatch.setattr(capture, "is_game_focused", lambda gc: True)
    monkeypatch.setattr(capture, "_inject_copy", lambda: True)
    monkeypatch.setattr(capture, "_set_clipboard", lambda t: None)
    monkeypatch.setattr(capture, "_SLEEP", 0)
    monkeypatch.setattr(capture, "_read_clipboard", lambda: "just some chat text")
    assert grab_item_text("steam_app_2694490") is None


def test_grab_failed_copy_never_returns_stale_item(monkeypatch):
    """Nothing hovered: the game copies nothing. The old item must not be
    re-priced, and the user's clipboard is put back."""
    monkeypatch.setattr(capture, "is_game_focused", lambda gc: True)
    monkeypatch.setattr(capture, "_inject_copy", lambda: True)
    monkeypatch.setattr(capture, "_SLEEP", 0)
    clip = {"v": ITEM}
    sets = []

    def fake_set(text):
        sets.append(text)
        clip["v"] = text or ""

    monkeypatch.setattr(capture, "_set_clipboard", fake_set)
    monkeypatch.setattr(capture, "_read_clipboard", lambda: clip["v"])
    assert grab_item_text("steam_app_2694490") is None
    assert sets == [None, ITEM]  # cleared, then restored


def test_grab_same_item_twice_still_works(monkeypatch):
    monkeypatch.setattr(capture, "is_game_focused", lambda gc: True)
    monkeypatch.setattr(capture, "_set_clipboard", lambda t: None)
    monkeypatch.setattr(capture, "_inject_copy", lambda: True)
    reads = iter([ITEM, ITEM])  # baseline, then the fresh copy (same text)
    monkeypatch.setattr(capture, "_read_clipboard", lambda: next(reads))
    assert grab_item_text("steam_app_2694490") == ITEM


def test_grab_not_focused_returns_none(monkeypatch):
    monkeypatch.setattr(capture, "is_game_focused", lambda gc: False)
    assert grab_item_text("steam_app_2694490") is None


def test_inject_copy_uses_uinput_keycodes(monkeypatch):
    """wtype's virtual keyboard arrives garbled through xwayland-satellite
    (Ctrl+Alt+C showed up as Escape, 2026-12-17); ydotool's uinput keycodes
    arrive intact. Pin the evdev sequence: LCTRL(29) LALT(56) C(46)."""
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"] = argv
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert _inject_copy() is True
    argv = seen["argv"]
    assert argv[:2] == ["ydotool", "key"]
    keys = [a for a in argv[4:] if a != "0"]
    assert keys == ["29:1", "56:1", "46:1", "46:0", "56:0", "29:0"]
    # 60ms+ held before C goes down and before it comes up (-d 20, two pads)
    i = argv.index("46:1")
    assert argv[2:4] == ["-d", "20"]
    assert argv[i - 2:i] == ["0", "0"] and argv[i + 1:i + 3] == ["0", "0"]
