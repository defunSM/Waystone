from poed.draggable import (
    clamp_position,
    position_on_monitor,
    gdk_monitor_by_name,
    attach_monitor,
)


def test_clamp_within_bounds_unchanged():
    assert clamp_position(100, 200, 2560, 1440, 400, 600) == (100, 200)


def test_clamp_negative_to_zero():
    assert clamp_position(-50, -10, 2560, 1440, 400, 600) == (0, 0)


def test_clamp_past_right_bottom_edges():
    # window must stay fully on-screen: max x = mon_w - win_w
    assert clamp_position(9999, 9999, 2560, 1440, 400, 600) == (2160, 840)


def test_clamp_window_larger_than_monitor_pins_zero():
    assert clamp_position(50, 50, 800, 600, 1000, 700) == (0, 0)


def test_position_on_monitor_keeps_fitting_saved():
    assert position_on_monitor((1519, 365), 3440, 1440, lambda _mw: (0, 80)) == (1519, 365)


def test_position_on_monitor_defaults_when_saved_off_monitor():
    # Saved margins larger than the target monitor (game moved to a smaller
    # monitor) must not park the surface off-screen.
    assert position_on_monitor((1519, 711), 1440, 2560, lambda mw: (mw // 2 - 380, 80)) == (340, 80)


def test_position_on_monitor_none_saved_uses_default():
    assert position_on_monitor(None, 3440, 1440, lambda mw: (int(mw * 0.35), 0)) == (1204, 0)


def test_position_on_monitor_edge_off_monitor_is_defaulted():
    # A margin exactly at mon_w would place the surface fully off-monitor.
    assert position_on_monitor((3440, 1440), 3440, 1440, lambda _mw: (0, 0)) == (0, 0)


def test_gdk_monitor_by_name_headless_none(monkeypatch):
    # No display available (CI / plain pytest): must not raise or match.
    from poed import draggable
    from poed.draggable import gdk_monitor_by_name

    monkeypatch.setattr(draggable.Gdk.Display, "get_default", lambda: None)
    assert gdk_monitor_by_name("DP-1") is None


def test_attach_monitor_headless_never_calls_layer_shell(monkeypatch):
    from poed import draggable
    from poed.draggable import attach_monitor

    monkeypatch.setattr(draggable.Gdk.Display, "get_default", lambda: None)
    assert attach_monitor(object(), "DP-1") is None
    assert attach_monitor(object(), None) is None
    assert attach_monitor(object(), "") is None
