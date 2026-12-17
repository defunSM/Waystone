"""Price check must copy the item BEFORE the panel opens: with niri's
focus-follows-mouse the panel takes keyboard focus as soon as it maps under
the cursor, and the copy then finds no focused game window (logs 2026-12-17:
panel shown, then `copy: game not focused (niri app_id=None)`)."""
import os
from types import SimpleNamespace


def test_copy_happens_before_panel_shows(monkeypatch):
    # poed.__main__ re-execs itself to LD_PRELOAD layer-shell unless the
    # preload is already there; pretend it is, so importing doesn't exec.
    monkeypatch.setenv("LD_PRELOAD", "libgtk4-layer-shell.so")
    from poed import __main__ as main_mod
    events = []
    panel = SimpleNamespace(
        show_loading=lambda: events.append("show"),
        set_loading_stage=lambda s: None,
        is_visible=lambda: False,
    )
    monkeypatch.setattr(main_mod.capture, "is_game_focused", lambda gc: True)
    monkeypatch.setattr(main_mod.capture, "grab_item_text",
                        lambda gc: events.append("copy") or "Item Class: Boots\n")
    monkeypatch.setattr(main_mod.GLib, "idle_add", lambda fn, *a: fn(*a))
    started = []
    monkeypatch.setattr(main_mod.threading, "Thread",
                        lambda target, **kw: SimpleNamespace(start=lambda: started.append(target)))
    brain = SimpleNamespace(request=lambda *a, **kw: {"kind": "price"})
    app = main_mod.App(None, {"game_window_class": "g", "league": "L"}, brain,
                       None, SimpleNamespace(), None)
    app.panel = panel
    app._deliver = lambda gen, result: events.append("result")

    app.on_activated("price-check")
    assert events == []          # nothing shown before the worker copies
    started[0]()                 # run the worker
    assert events == ["copy", "show", "result"]


def test_pad_routing_and_grab(monkeypatch):
    monkeypatch.setenv("LD_PRELOAD", "libgtk4-layer-shell.so")
    from poed import __main__ as main_mod
    from poed import gamepad as g

    calls = []
    visible = {"on": False}
    panel = SimpleNamespace(
        is_visible=lambda: visible["on"],
        hide=lambda: calls.append("hide"),
        pad_activate=lambda: calls.append("activate"),
        pad_search=lambda: calls.append("search"),
        pad_trade=lambda: calls.append("trade"),
        pad_hat=lambda axis, v: calls.append((axis, v)),
        pad_adjust=lambda d: calls.append(("adjust", d)),
    )
    binds = SimpleNamespace(set_panel_visible=lambda v: None)
    app = main_mod.App(None, {"game_window_class": "g", "league": "L"},
                       None, None, binds, None)
    app.panel = panel
    grabs = []
    app.pad = SimpleNamespace(grab=grabs.append)
    app.on_activated = lambda sid: calls.append(sid)

    # Panel closed: only Share does anything; A/B/D-pad belong to the game.
    for ev in [("key", g.BTN_SOUTH), ("key", g.BTN_EAST), ("hat_y", 1),
               ("key", g.KEY_RECORD)]:
        app.on_pad(*ev)
    assert calls == ["price-check"]

    calls.clear()
    visible["on"] = True
    app.on_visibility(True)
    for ev in [("key", g.BTN_SOUTH), ("key", g.BTN_X), ("key", g.BTN_Y),
               ("hat_x", -1), ("key", g.BTN_TL), ("key", g.BTN_TR), ("key", g.BTN_EAST)]:
        app.on_pad(*ev)
    assert calls == ["activate", "search", "trade", ("hat_x", -1),
                     ("adjust", -1), ("adjust", 1), "panel-close"]
    app.on_visibility(False)
    assert grabs == [True, False]


def test_open_panel_hides_before_copy(monkeypatch):
    """The panel over the item steals the hover: hide it, then copy."""
    monkeypatch.setenv("LD_PRELOAD", "libgtk4-layer-shell.so")
    from poed import __main__ as main_mod
    events = []
    panel = SimpleNamespace(is_visible=lambda: True, hide=lambda: events.append("hide"))
    monkeypatch.setattr(main_mod.capture, "is_game_focused", lambda gc: True)
    timers = []
    monkeypatch.setattr(main_mod.GLib, "timeout_add", lambda ms, fn: timers.append((ms, fn)))
    monkeypatch.setattr(main_mod.threading, "Thread",
                        lambda target, **kw: SimpleNamespace(start=lambda: events.append("copy")))
    app = main_mod.App(None, {"game_window_class": "g", "league": "L"}, None,
                       None, SimpleNamespace(), None)
    app.panel = panel
    app.on_activated("price-check")
    assert events == ["hide"]            # copy waits for the game to re-hover
    (ms, fn), = timers
    assert ms > 0 and fn() is False      # one-shot
    assert events == ["hide", "copy"]
