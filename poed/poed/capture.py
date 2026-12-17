import logging
import subprocess
import time

from poed import niri

_LOG = logging.getLogger("waystone.capture")

_RETRIES = 8
_SLEEP = 0.05


def is_game_focused(game_class: str, _app_id: str | None = None) -> bool:
    """True iff niri's focused window has app_id == game_class.

    _app_id lets tests skip the IPC call. Failures degrade to False."""
    if _app_id is None:
        _app_id = niri.focused_app_id()
    return _app_id == game_class


def _read_clipboard() -> str:
    # Bytes + lossy decode, NOT text=True: the clipboard can hold arbitrary
    # binary (e.g. a screenshot PNG), and a strict decode raises
    # UnicodeDecodeError out of the price worker. Garbage decodes to garbage
    # and fails the item pre-filter instead.
    try:
        r = subprocess.run(
            ["wl-paste", "--no-newline"],
            capture_output=True,
            timeout=1.0,
        )
        return r.stdout.decode("utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def _inject_copy() -> bool:
    # ydotool injects evdev keycodes through /dev/uinput (needs the ydotool
    # user service and the `input` group). Not wtype: its virtual-keyboard
    # keymap gets mangled by xwayland-satellite, so Ctrl+Alt+C reached X11 apps
    # as Escape (verified 2026-12-17). 60ms key delay: a bare ctrl+c can race
    # the game's input polling and deliver 'c' without ctrl, which opens the
    # character panel. Only two gaps need that: modifiers held before C goes
    # down, and C held before it goes up. "0" is a no-op token that ydotool
    # turns into one more delay, so a 20ms step pads just those gaps to 60ms
    # (200ms total instead of 360ms with -d 60 after every event). Small TOCTOU vs the focus guard; worst case a stray
    # Ctrl+Alt+C lands elsewhere, which is harmless.
    # Ctrl+ALT+C: the game's "advanced item text" copy. Plain Ctrl+C lacks the
    # { Prefix Modifier ... (Tier: N) } blocks the parser needs to categorise
    # mods (prefix/suffix groups, tiers, roll bounds on the card).
    # evdev codes: 29 KEY_LEFTCTRL, 56 KEY_LEFTALT, 46 KEY_C; :1 down, :0 up.
    try:
        r = subprocess.run(
            ["ydotool", "key", "-d", "20",
             "29:1", "56:1", "0", "0", "46:1", "0", "0", "46:0", "56:0", "29:0"],
            capture_output=True,
            text=True,
            timeout=2.0,
        )
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _looks_like_item(text: str) -> bool:
    # Cheap pre-filter; brain's parser is the real validator.
    return text.startswith("Item Class:")


def _head(text: str) -> str:
    return repr(text.split("\n", 1)[0][:60])


def grab_item_text(game_class: str) -> str | None:
    if not is_game_focused(game_class):
        _LOG.info("copy: game not focused (niri app_id=%s)", niri.focused_app_id())
        return None
    # Clear first, so the only item text we can read back is a fresh copy.
    # Without this a failed copy (nothing hovered) silently re-priced
    # whatever item was already on the clipboard.
    baseline = _read_clipboard()
    _set_clipboard(None)
    t0 = time.monotonic()
    ok = _inject_copy()
    if not ok:
        # First inject failed (ydotool non-zero exit); retry once before giving up.
        ok = _inject_copy()
    text = ""
    for _ in range(_RETRIES):
        text = _read_clipboard()
        if _looks_like_item(text):
            _LOG.info("copy: item after %.0fms", (time.monotonic() - t0) * 1000)
            return text
        time.sleep(_SLEEP)
    _LOG.info(
        "copy: nothing copied after %.0fms (inject_ok=%s clipboard=%s)",
        (time.monotonic() - t0) * 1000, ok, _head(text),
    )
    if baseline:
        _set_clipboard(baseline)  # give the user their clipboard back
    return None


def _set_clipboard(text: str | None) -> None:
    """wl-copy the text, or clear the clipboard for None. Best effort."""
    cmd = ["wl-copy", "--clear"] if text is None else ["wl-copy"]
    try:
        subprocess.run(cmd, input=(text or "").encode(), timeout=1.0,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
