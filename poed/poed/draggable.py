"""Drag-to-move for layer-shell surfaces.

Layer-shell windows have no compositor titlebar; we anchor a surface to
TOP+LEFT and treat its TOP/LEFT margins as (y, x). A grab-handle strip with a
Gtk.GestureDrag drives those margins live, then reports the final position so
callers can persist it.

ponytail: niri has no cursor-position IPC, so drag reads the gesture offset.
Margin commits are async, which makes the panel trail the pointer (about half
speed). If that gets annoying, the fix is a global-coordinate source: on
Hyprland, `hyprctl cursorpos` (see upstream waystone).
"""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk, Gdk, GLib, Gtk4LayerShell as LayerShell  # noqa: E402

from poed import niri  # noqa: E402


def monitor_geometry() -> tuple[int, int]:
    """Union extent (width, height) across all monitors in px.

    Returns the far edge of the multi-monitor layout — max(geo.x + geo.width)
    and max(geo.y + geo.height) — not a single monitor. Returning only the
    first monitor walls off any wider/taller sibling screen during clamp (the
    game runs on the 3440-wide DP-3, not the 2560 first monitor). Any failure
    falls back to 1920x1080.
    """
    try:
        monitors = Gdk.Display.get_default().get_monitors()
        max_w, max_h = 0, 0
        for i in range(monitors.get_n_items()):
            mon = monitors.get_item(i)
            if mon is None:
                continue
            geo = mon.get_geometry()
            max_w = max(max_w, geo.x + geo.width)
            max_h = max(max_h, geo.y + geo.height)
        if max_w > 0 and max_h > 0:
            return max_w, max_h
    except Exception:
        pass
    return (1920, 1080)


def game_window_monitor(game_class: str) -> dict | None:
    """Compositor output {name,x,y,width,height} showing a game window.

    The overlay chases this monitor so the panel renders on the same screen as
    the game instead of gtk-layer-shell's default one. None on any failure,
    letting callers keep their previous (union/default) placement.
    """
    name = niri.game_output(game_class)
    if name is None:
        return None
    return next((o for o in niri.outputs() if o["name"] == name), {"name": name})


def gdk_monitor_by_name(name: str) -> Gdk.Monitor | None:
    """Gdk monitor whose connector matches `name` (a niri output name);
    None when headless (tests) or the name isn't on this display."""
    display = Gdk.Display.get_default()
    if display is None:
        return None
    mons = display.get_monitors()
    for i in range(mons.get_n_items()):
        mon = mons.get_item(i)
        if mon is None:
            continue
        if mon.get_connector() == name:
            return mon
    return None


def attach_monitor(win, name: str | None) -> Gdk.Monitor | None:
    """Attach `win` to the monitor named `name`; returns its Gdk.Monitor or None.

    None means the name is unknown to the running display (or headless) and the
    surface stays on gtk-layer-shell's default monitor. The returned monitor
    lets callers read its geometry for margin placement.
    """
    if not name:
        return None
    mon = gdk_monitor_by_name(name)
    if mon is not None:
        LayerShell.set_monitor(win, mon)
    return mon


def position_on_monitor(saved, mon_w, mon_h, fallback) -> tuple[int, int]:
    """Margins for a surface on a monitor of (mon_w, mon_h).

    `saved` margins win when they fit inside the monitor — layer-shell margins
    are relative to the ATTACHED monitor's origin, so the same numbers mean the
    same spot on every monitor. A monitor switch must never leave the surface
    parked at stale margins off-screen, so non-fitting saved margins fall back
    to `fallback(mon_w)` (a per-widget default, e.g. centered).
    """
    if saved is not None and 0 <= saved[0] < mon_w and 0 <= saved[1] < mon_h:
        return int(saved[0]), int(saved[1])
    return fallback(int(mon_w))


def clamp_position(x, y, mon_w, mon_h, win_w, win_h):
    """Keep a window fully on-screen; window-larger-than-monitor pins to 0."""
    max_x = max(0, mon_w - win_w)
    max_y = max(0, mon_h - win_h)
    return (max(0, min(int(x), max_x)), max(0, min(int(y), max_y)))


def anchor_top_left(win, x: int, y: int) -> None:
    """Anchor the surface to TOP+LEFT and place it via margins (x=LEFT, y=TOP)."""
    LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
    LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
    LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, False)
    LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, False)
    set_position(win, x, y)


def set_position(win, x: int, y: int) -> None:
    LayerShell.set_margin(win, LayerShell.Edge.LEFT, int(x))
    LayerShell.set_margin(win, LayerShell.Edge.TOP, int(y))


def make_drag_handle(win, get_xy, on_moved) -> Gtk.Widget:
    """A grab strip; dragging it moves `win` via margins.

    get_xy() -> (x, y) current committed position.
    on_moved(x, y) called on drag-end with the final clamped position.
    """
    handle = Gtk.Box()
    handle.add_css_class("poe-drag")
    handle.set_size_request(-1, 14)
    grip = Gtk.Label(label="⠿⠿⠿")
    grip.add_css_class("poe-dim")
    handle.append(grip)

    drag = Gtk.GestureDrag()
    live = {
        "x": 0, "y": 0, "x0": 0, "y0": 0,
        # Captured once at drag-begin: monitor union + window size are
        # invariant for the duration of a drag.
        "mon": (1920, 1080), "wh": (0, 0),
        # Last update, GLib monotonic µs — caps margin commits at ~100/s.
        "last_poll": 0,
    }

    def on_begin(_g, _sx, _sy):
        live["x0"], live["y0"] = live["x"], live["y"] = get_xy()
        live["mon"] = monitor_geometry()
        live["wh"] = (win.get_width(), win.get_height())
        live["last_poll"] = 0

    def on_update(_g, off_x, off_y):
        now = GLib.get_monotonic_time()
        if now - live["last_poll"] < 10_000:
            return
        live["last_poll"] = now
        nx, ny = live["x0"] + off_x, live["y0"] + off_y
        mon_w, mon_h = live["mon"]
        w, h = live["wh"]
        if w > 0 and h > 0:
            nx, ny = clamp_position(nx, ny, mon_w, mon_h, w, h)
        live["x"], live["y"] = int(nx), int(ny)
        set_position(win, live["x"], live["y"])

    def on_end(_g, _ox, _oy):
        on_moved(live["x"], live["y"])

    drag.connect("drag-begin", on_begin)
    drag.connect("drag-update", on_update)
    drag.connect("drag-end", on_end)
    handle.add_controller(drag)
    return handle
