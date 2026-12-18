import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Gdk, Gio, GLib, Pango, Gtk4LayerShell as LayerShell  # noqa: E402

import logging

from . import config, views
from . import draggable

# Launcher MUST set LD_PRELOAD=/usr/lib/libgtk4-layer-shell.so before exec —
# setting it from inside Python after GI loads is too late (spike findings).

# Brain progress stages -> loading-label text. Unknown stages are ignored
# (forward compat with new brain stages).
_LOADING_STAGES = {
    "exchange": "checking currency exchange…",
    "listings": "searching trade listings…",
    "uniquescan": "scanning screen for uniques…",
}

_LOG = logging.getLogger("waystone.overlay")

_CSS = b"""
/* Catppuccin Mocha, glass. GTK can't blur what's behind a layer surface, so
   the panel is translucent rather than frosted. Sizes stay in px: the Settings
   text-size slider rescales every font-size (views.scale_css). */
* { font-family: "Inter", "Noto Sans", "Cantarell", sans-serif; }
window { background: transparent; }
scrolledwindow, list, viewport { background: transparent; }
list > row { padding: 0; }
list > row:hover { background: rgba(205,214,244,0.04); }
popover > contents { background: rgba(24,24,37,0.97); color: #cdd6f4;
    border: 1px solid rgba(205,214,244,0.10); border-radius: 14px; padding: 12px; }
.poe-panel { background: rgba(30,30,46,0.90); color: #cdd6f4;
    border: 1px solid rgba(205,214,244,0.10); border-radius: 18px; padding: 10px;
    box-shadow: inset 0 1px rgba(205,214,244,0.06); }
.poe-main { padding: 0; }
.poe-drag { background: transparent; padding: 10px 12px 10px 16px;
    border-bottom: 1px solid rgba(205,214,244,0.07); }
.poe-drag:hover { background: rgba(205,214,244,0.03); }
.poe-title { color: #cdd6f4; font-size: 13px; font-weight: 600; }
.poe-col-left { padding: 16px; }
.poe-split { min-width: 7px; background: linear-gradient(to right, transparent 3px,
    rgba(205,214,244,0.07) 3px, rgba(205,214,244,0.07) 4px, transparent 4px); }
.poe-split:hover, .poe-split-drag { background: linear-gradient(to right, transparent 2px,
    #b4befe 2px, #b4befe 5px, transparent 5px); }
.poe-col-right { padding: 16px; }
.poe-listwrap { background: rgba(17,17,27,0.30); border-radius: 14px; }
.poe-card { background: transparent; border: none; padding: 0; }
.poe-icon-tile { background: rgba(205,214,244,0.05); border: 1px solid rgba(205,214,244,0.16);
    border-radius: 16px; padding: 8px; }
.poe-icon-tile-rare { background: rgba(249,226,175,0.08); border-color: rgba(249,226,175,0.35); }
.poe-icon-tile-unique { background: rgba(250,179,135,0.08); border-color: rgba(250,179,135,0.40); }
.poe-icon-tile-magic { background: rgba(137,180,250,0.08); border-color: rgba(137,180,250,0.35); }
.poe-chip { color: #bac2de; background: rgba(205,214,244,0.07); border-radius: 6px;
    padding: 2px 7px; font-size: 11px; }
.poe-name { color: #f9e2af; font-weight: 600; font-size: 18px; }
.poe-name-unique { color: #fab387; font-weight: 600; font-size: 18px; }
.poe-base { color: #a6adc8; font-size: 12px; }
.poe-label { color: #9399b2; font-size: 10px; font-weight: 600; letter-spacing: 1px; }
.poe-mod { color: #b4befe; font-size: 12px; }
.poe-prop { color: #cdd6f4; font-size: 12px; }
.poe-row { padding: 8px 12px; border-top: 1px solid rgba(205,214,244,0.06); }
.poe-dim { color: #9399b2; font-size: 12px; }
.poe-good { color: #a6e3a1; font-weight: 600; }
.poe-badges { background: transparent; }
.poe-badge { font-family: "JetBrains Mono", monospace; color: #bac2de;
    background: rgba(17,17,27,0.80); border: 1px solid rgba(205,214,244,0.16);
    padding: 2px 7px; border-radius: 8px; font-size: 11px; }
.poe-badge-good { font-family: "JetBrains Mono", monospace; color: #a6e3a1;
    background: rgba(20,38,28,0.88); border: 1px solid rgba(166,227,161,0.50);
    padding: 2px 7px; border-radius: 8px; font-size: 12px; font-weight: 600; }
.poe-price { font-family: "JetBrains Mono", monospace; color: #cdd6f4; font-size: 13px; }
.poe-big { font-family: "JetBrains Mono", monospace; color: #cdd6f4; font-size: 30px; }
entry.poe-vbox { font-family: "JetBrains Mono", monospace; color: #cdd6f4; font-size: 12px;
    background: rgba(17,17,27,0.55); border: 1px solid rgba(205,214,244,0.12);
    border-radius: 8px; min-height: 24px; min-width: 0; padding: 0 6px; box-shadow: none; }
entry.poe-vbox:focus-within { border-color: #b4befe; }
.poe-frow { padding: 3px 8px; border-radius: 10px; }
.poe-tier { font-family: "JetBrains Mono", monospace; color: #89b4fa; font-size: 10px; }
.poe-tier-dim { font-family: "JetBrains Mono", monospace; color: #6c7086; font-size: 10px; }
.poe-stat-on { color: #cdd6f4; font-size: 13px; }
.poe-stat-off { color: #6c7086; font-size: 13px; }
.poe-pad-focus { background: rgba(180,190,254,0.10); border-radius: 10px;
    box-shadow: inset 0 0 0 1px #b4befe; }
button.poe-pad-focus, button.poe-btn-primary.poe-pad-focus, button.poe-tile.poe-pad-focus {
    outline: 2px solid #cdd6f4; outline-offset: 2px; }
button.poe-tile { padding: 0; border: none; background: none; box-shadow: none; }
switch.poe-sw { min-width: 28px; min-height: 14px; padding: 2px; border: none;
    border-radius: 99px; background: #45475a; box-shadow: none; }
switch.poe-sw:checked { background: #a6e3a1; }
switch.poe-sw slider { min-width: 14px; min-height: 14px; margin: 0; border: none;
    border-radius: 99px; background: #11111b; box-shadow: none; }
switch.poe-sw image { color: transparent; }
button.poe-btn { background: transparent; color: #cdd6f4; font-size: 12px; font-weight: 500;
    border: 1px solid rgba(205,214,244,0.14); border-radius: 12px; padding: 8px 16px;
    box-shadow: none; }
button.poe-btn:hover { background: rgba(205,214,244,0.06); }
button.poe-btn:active { background: rgba(205,214,244,0.10); }
button.poe-btn-primary { background: #b4befe; color: #11111b; border: none; font-weight: 600; }
button.poe-btn-primary:hover { background: #c6ceff; }
button.poe-btn-primary.poe-btn-pending { background: #f9e2af; }
button.poe-btn-primary.poe-btn-pending:hover { background: #fbebc8; }
button.poe-icon-btn { background: rgba(205,214,244,0.06); color: #bac2de; border: none;
    border-radius: 99px; min-width: 26px; min-height: 26px; padding: 0; box-shadow: none; }
button.poe-icon-btn:hover, button.poe-icon-btn:checked { background: rgba(205,214,244,0.14); }
.poe-kbd { font-family: "JetBrains Mono", monospace; color: #cdd6f4; font-size: 10px;
    background: rgba(205,214,244,0.08); border: 1px solid rgba(205,214,244,0.14);
    border-radius: 5px; padding: 1px 6px; }
.poe-footer { padding: 8px 12px 8px 16px; border-top: 1px solid rgba(205,214,244,0.07); }
.poe-settings { background: rgba(17,17,27,0.30); border-radius: 14px; padding: 12px 14px;
}
scale trough { background: #45475a; border-radius: 99px; min-height: 4px; border: none; }
scale highlight { background: #b4befe; border-radius: 99px; }
scale slider { background: #cdd6f4; min-width: 14px; min-height: 14px; border-radius: 99px;
    border: none; box-shadow: none; margin: -5px; }
scale value { color: #b4befe; font-family: "JetBrains Mono", monospace; font-size: 11px; }
.poe-th { color: #9399b2; font-size: 12px; font-weight: 600; }
.poe-cur-num { font-family: "JetBrains Mono", monospace; color: #cdd6f4; font-size: 16px; }
.poe-cur-dim { color: #a6adc8; font-size: 13px; }
.poe-pill { background: rgba(205,214,244,0.06); border: 1px solid rgba(205,214,244,0.12);
  border-radius: 999px; padding: 3px 12px; min-height: 0; box-shadow: none; }
.poe-pill:hover { background: rgba(205,214,244,0.10); }
.poe-pill-text { color: #cdd6f4; font-size: 13px; }
button.poe-pill-btn { background: rgba(180,190,254,0.14); color: #b4befe; border: none; box-shadow: none;
  border-radius: 999px; padding: 1px 10px; min-height: 0; font-size: 12px; font-weight: 600; }
button.poe-pill-btn:hover { background: rgba(180,190,254,0.24); }
.poe-dot-ok { color: #a6e3a1; font-size: 9px; }
button.poe-league-item { background: transparent; border: none; box-shadow: none; color: #cdd6f4;
  padding: 6px 12px; border-radius: 8px; }
button.poe-league-item:hover { background: rgba(205,214,244,0.08); }
.poe-cur-th { color: #9399b2; font-size: 12px; font-weight: 600; }
.poe-stat { background: rgba(17,17,27,0.45); border: 1px solid rgba(205,214,244,0.06); border-radius: 12px; padding: 12px 14px; }
.poe-stat-val { font-family: "JetBrains Mono", monospace; color: #cdd6f4; font-size: 15px; font-weight: 600; }
.poe-stat-num { font-family: "JetBrains Mono", monospace; color: #cdd6f4; font-size: 26px; }
.poe-kbd-plain { font-family: "JetBrains Mono", monospace; color: #9399b2; font-size: 12px; }
separator { background: rgba(205,214,244,0.07); min-height: 1px; }
.poe-tabs { background: rgba(17,17,27,0.45); border-radius: 12px; padding: 3px; }
button.poe-tab { background: transparent; color: #a6adc8; border: none; box-shadow: none;
  border-radius: 9px; padding: 3px 12px; min-height: 0; font-size: 12px; font-weight: 500; }
button.poe-tab:hover { background: rgba(205,214,244,0.06); }
button.poe-tab.poe-tab-on { background: rgba(180,190,254,0.16); color: #b4befe; font-weight: 600; }
.poe-note { background: rgba(205,214,244,0.035); border: 1px solid rgba(205,214,244,0.05);
  border-radius: 12px; padding: 8px 10px; }
.poe-note-pinned { background: rgba(205,214,244,0.07); border-color: rgba(205,214,244,0.12); }
.poe-note-when { color: #9399b2; font-size: 11px; }
.poe-note-pinned .poe-note-when { color: #f9e2af; }
.poe-note-text { color: #cdd6f4; font-size: 13px; }
entry.poe-note-entry { color: #cdd6f4; font-size: 13px; background: rgba(17,17,27,0.5);
  border: 1px solid rgba(180,190,254,0.30); border-radius: 12px; padding: 4px 10px; min-height: 30px; box-shadow: none; }
entry.poe-note-entry:focus-within { border-color: #b4befe; }
.poe-rare { color: #f9e2af; }
.poe-currency { color: #94e2d5; }
.poe-uniq { color: #fab387; }
.poe-trend-up { color: #a6e3a1; font-weight: 600; font-size: 12px; }
.poe-trend-down { color: #f38ba8; font-weight: 600; font-size: 12px; }
"""


def _default_pos(mon_w: int) -> tuple[int, int]:
    """Centered-ish panel default on a monitor of width mon_w (width unknown
    pre-layout, so eyeball ~760px)."""
    return (max(0, mon_w // 2 - 380), 80)


def _esc(s) -> str:
    return GLib.markup_escape_text(str(s))


def _icon(path, size: int):
    """Gtk.Image for a cached icon file, or None for text fallback.

    Gtk.Image.set_pixel_size CAPS the render size; Gtk.Picture +
    set_size_request only set a minimum and let big icons stay big.
    """
    if not path:
        return None
    img = Gtk.Image.new_from_file(path)
    img.set_pixel_size(size)
    return img


def _label(markup: str, css: str, xalign: float = 0.0, wrap: bool = True) -> Gtk.Label:
    lbl = Gtk.Label(xalign=xalign, wrap=wrap)
    lbl.set_markup(markup)
    lbl.add_css_class(css)
    return lbl


def _icon_or_text(path, size: int, fallback_text, fallback_css: str = "poe-dim"):
    """Cached icon image, or a text label when the icon is missing."""
    ic = _icon(path, size)
    return ic if ic else _label(_esc(fallback_text), fallback_css)


def _card_header(card: dict) -> Gtk.Widget:
    """Icon + name/base + props line. Shared by the read-only hover card and the
    interactive search card."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

    head = Gtk.Box(spacing=8)
    icon = _icon(card.get("icon"), 44)
    if icon:
        head.append(icon)
    names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    name_css = "poe-name-unique" if card.get("rarity") == "Unique" else "poe-name"
    names.append(_label(f"<b>{_esc(card.get('name', ''))}</b>", name_css, wrap=False))
    if card.get("base"):
        names.append(_label(_esc(card["base"]), "poe-base", wrap=False))
    head.append(names)
    box.append(head)

    if card.get("props"):
        parts = " · ".join(
            f"{_esc(p['text'])} <b>{_esc(p['value'])}</b>" for p in card["props"]
        )
        box.append(_label(parts, "poe-prop", wrap=False))
    return box


def build_card_widget(card: dict) -> Gtk.Widget:
    """Item card: icon + name/base header, grouped mod sections. Used for the
    top looked-up item AND hover popovers (from displayItem)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    box.add_css_class("poe-card")
    box.append(_card_header(card))

    for group_label, lines in card.get("groups", []):
        box.append(_label(_esc(group_label.upper()), "poe-label", wrap=False))
        for line in lines:
            row = Gtk.Box(spacing=8)
            lbl = _label(_esc(line["text"]), "poe-mod")
            lbl.set_max_width_chars(46)
            lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lbl.set_hexpand(True)
            row.append(lbl)
            if line.get("tier"):
                row.append(_label(_esc(line["tier"]), "poe-tier", wrap=False))
            box.append(row)
    return box


_UNIT_COLOR = {"exalted": "#f9e2af", "divine": "#89dceb", "chaos": "#fab387", "mirror": "#cba6f7"}


def _rate_chart(row: dict) -> Gtk.Widget:
    """7-day line chart of one rate (poe2scout daily points), day names under it."""
    hist = row["history"]
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.add_css_class("poe-stat")
    top = Gtk.Box()
    top.append(_label(_esc(row.get("title") or f"{len(hist) - 1} days · in {row['have']}"), "poe-dim", wrap=False))
    top.append(Gtk.Box(hexpand=True))
    top.append(_label(_esc(f"{views._fmt_rate(hist[0])} → {views._fmt_rate(hist[-1])}"), "poe-kbd-plain", wrap=False))
    box.append(top)

    lo, hi = min(hist), max(hist)
    span = (hi - lo) or abs(hi) or 1.0

    days = row["days"]
    label_h = 18 if any(days) else 0

    def draw(_area, cr, w, h):
        pad = 16  # room for a centred day name under the end points
        h -= label_h
        pts = [(pad + i * (w - 2 * pad) / (len(hist) - 1),
                6 + (1 - (v - lo) / span) * (h - 12)) for i, v in enumerate(hist)]
        cr.set_source_rgba(0.576, 0.6, 0.698, 1)  # overlay2 #9399b2
        cr.set_font_size(11)
        for (x, _y), d in zip(pts, days):
            ext = cr.text_extents(d)
            cr.move_to(x - ext.width / 2 - ext.x_bearing, h + label_h - 4)
            cr.show_text(d)
        cr.move_to(pts[0][0], h)
        for x, y in pts:
            cr.line_to(x, y)
        cr.line_to(pts[-1][0], h)
        cr.close_path()
        cr.set_source_rgba(0.706, 0.745, 0.996, 0.12)  # lavender #b4befe
        cr.fill()
        cr.move_to(*pts[0])
        for x, y in pts[1:]:
            cr.line_to(x, y)
        cr.set_source_rgba(0.706, 0.745, 0.996, 1)
        cr.set_line_width(2)
        cr.stroke()
        cr.arc(pts[-1][0], pts[-1][1], 3.5, 0, 6.2832)
        cr.fill()

    area = Gtk.DrawingArea(hexpand=True)
    area.set_content_height(110 + label_h)
    area.set_draw_func(draw)
    box.append(area)
    return box


def build_currency_card(v: dict) -> Gtk.Widget:
    """Currency card: head, two rate tiles with their 7-day change, a chart
    of the first rate, and the exchange-rate list. Chart and changes need
    poe2scout history; the exchange fallback shows tiles and rates only."""
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    card.add_css_class("poe-card")
    rows = v["rows"]

    head = Gtk.Box(spacing=10)
    icon = _icon(v["icon"], 44)
    if icon:
        head.append(icon)
    names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    names.append(_label(f"<b>{_esc(v['name'])}</b>", "poe-name", wrap=False))
    sub = f"stack {v['stack']}"
    if rows and v["stack"] not in ("1", 1):
        sub += f" · ≈ {rows[0]['stack_value']} {rows[0]['have']}"
    names.append(_label(_esc(sub), "poe-base", wrap=False))
    head.append(names)
    card.append(head)

    if not rows:
        card.append(_label("No price data for this currency.", "poe-dim"))
        return card

    tiles = Gtk.Box(spacing=10, homogeneous=True)
    for r in rows[:2]:
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        t.add_css_class("poe-stat")
        t.append(_label(_esc(f"1 {v['name']} buys"), "poe-dim", wrap=False))
        num = Gtk.Box(spacing=8)
        num.append(_label(_esc(r["n"]), "poe-stat-num", wrap=False))
        color = _UNIT_COLOR.get(r["have"], "#cdd6f4")
        unit = _label(f'<span foreground="{color}">{_esc(r["have"])}</span>', "poe-cur-dim", wrap=False)
        unit.set_valign(Gtk.Align.BASELINE)
        num.append(unit)
        t.append(num)
        if r["trend"] is not None:
            up = r["trend"] >= 0
            t.append(_label(_esc(f"{'▲' if up else '▼'} {abs(r['trend']):.1f}% this week"),
                            "poe-trend-up" if up else "poe-trend-down", wrap=False))
        tiles.append(t)
    card.append(tiles)

    if len(rows[0]["history"]) >= 2:
        card.append(_rate_chart(rows[0]))

    rates = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    rates.append(_label("EXCHANGE RATES", "poe-label", wrap=False))
    for r in rows:
        rates.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        line = Gtk.Box(spacing=8)
        line.set_margin_top(8)
        line.set_margin_bottom(8)
        line.append(_icon_or_text(r["icon"], 20, "", "poe-cur-dim"))
        line.append(_label(_esc(r["label"]), "poe-cur-dim", wrap=False))
        line.append(Gtk.Box(hexpand=True))
        line.append(_label(_esc(r["ratio"]), "poe-cur-num", wrap=False))
        rates.append(line)
    card.append(rates)
    return card


class OverlayPanel:
    def __init__(self, app: Gtk.Application, cfg: dict, on_requery=None, on_visibility=None, positions=None):
        self._cfg = cfg
        self._on_requery = on_requery
        self._on_visibility = on_visibility
        self._positions = positions
        self._overrides: dict[int, dict] = {}        # stat overrides, keyed by id -> {"i": id, ...}
        self._prop_overrides: dict[str, dict] = {}   # prop overrides, keyed by key -> {"p": key, ...}
        self._loginbox = None
        self._league_names: list[str] = []
        self.on_league_change = None  # set by the app: league picked in the title bar
        self.on_nav = None    # set by the app: a title-bar tab, "home"/"price"/"stash"
        self.on_home = None   # set by the app: Home actions, (action, arg)
        self._tabs: dict[str, Gtk.Button] = {}
        self.tab: str | None = None  # title-bar tab of the view on screen
        self._home: dict | None = None
        self._home_filter = "all"
        self._requery_id = 0
        self._popovers: list = []
        self._active_pop = None
        self._busy_spinner: Gtk.Spinner | None = None
        # Controller navigation: rows/buttons registered at build time, in
        # display order. Highlight only shows once the D-pad is used.
        self._nav: list[dict] = []
        self._nav_i = 0
        self._side_pos: dict[str, int] = {}  # last nav index per pane
        self._pad_active = False
        self._hat_timer = 0
        self._search_cb = None
        self._search_btn: Gtk.Button | None = None
        self._loading_label: Gtk.Label | None = None
        self._win = Gtk.Window(application=app)
        LayerShell.init_for_window(self._win)
        LayerShell.set_layer(self._win, LayerShell.Layer.OVERLAY)
        # Start NONE; _present switches to EXCLUSIVE so Esc works without a
        # click. The panel pauses game input only while open — user-approved.
        LayerShell.set_keyboard_mode(self._win, LayerShell.KeyboardMode.NONE)

        # Always anchor TOP+LEFT and position via margins so the panel is draggable.
        # Follow the game: attach this surface to the monitor showing a game
        # window (when the game is already running at startup) so saved margins
        # are read relative to THAT monitor's origin, not gtk-layer-shell's
        # default one. The per-present re-attach in _present chases the game
        # between monitors.
        self._game_class = cfg.get("game_window_class", "")
        target = draggable.game_window_monitor(self._game_class)
        gdkm = draggable.attach_monitor(self._win, target.get("name") if target else None)
        saved = positions.get("panel") if positions is not None else None
        if gdkm is not None:
            geo = gdkm.get_geometry()
            self._pos = draggable.position_on_monitor(saved, geo.width, geo.height, _default_pos)
        else:
            # No game monitor (game not running, or resolution failed): union-
            # wide default placement as before.
            mon_w, _mon_h = draggable.monitor_geometry()
            self._pos = saved if saved is not None else _default_pos(mon_w)
        draggable.anchor_top_left(self._win, *self._pos)
        # No fixed default size: the layer-shell surface sizes to its content.
        # Price view keeps the listings column usable via the scroll's min
        # content size; currency view hides the scroll so the window shrinks to
        # the narrow card column.

        provider = Gtk.CssProvider()
        self._provider = provider
        self._scale_save_id = 0
        self._apply_scale(cfg.get("ui_scale", 1.0))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self._card_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        # minimum card width — 350px first test; natural sizing still grows beyond
        saved_split = positions.get("panel_split") if positions is not None else None
        self._card_w = saved_split[0] if saved_split else 390
        self._card_slot.set_size_request(self._card_w, -1)
        # Card column takes its natural width; listings flex on the right.
        self._header = Gtk.Box(spacing=6)  # currency view summary strip only
        self._list = Gtk.ListBox()
        self._list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        # Keep the listings column usable in price view; currency view hides the
        # scroll so these minimums don't pin the window wide.
        # User-resizable via the corner grip; persisted under "panel_size"
        # in the position store (x = width, y = height).
        self._positions = positions
        saved_size = positions.get("panel_size") if positions is not None else None
        self._list_size = saved_size or (480, 520)
        self._scroll.set_min_content_width(self._list_size[0])
        self._scroll.set_min_content_height(self._list_size[1])
        self._scroll.set_child(self._list)
        # Two columns: item + filters left, summary + listings right.
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self._left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._left.add_css_class("poe-col-left")
        self._left.append(self._card_slot)
        self._right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        self._right.add_css_class("poe-col-right")
        self._right.append(self._header)
        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        wrap.add_css_class("poe-listwrap")
        wrap.set_overflow(Gtk.Overflow.HIDDEN)  # clip rows to the rounded corners
        wrap.append(self._scroll)
        self._right.append(wrap)
        self._listwrap = wrap
        # Settings take the listings' place while open, so the panel never
        # grows taller than the screen.
        self._drawer = self._settings()
        self._drawer.set_visible(False)
        self._right.append(self._drawer)
        self._right_wanted = True
        box.append(self._left)
        box.append(self._split_handle())
        box.append(self._right)
        # Vertical root: title bar (drag strip), columns, settings drawer, footer.
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.add_css_class("poe-panel")
        root.add_css_class("poe-main")
        root.set_overflow(Gtk.Overflow.HIDDEN)
        root.append(self._title_bar())
        self._status_slot = Gtk.Box()  # login detection messages
        root.append(self._status_slot)
        root.append(box)
        root.append(self._footer())
        self._win.set_child(root)

        ctl = Gtk.EventControllerKey()
        ctl.connect("key-pressed", self._on_key)
        self._win.add_controller(ctl)

        # A click means the user wants to type (a mod minimum); only then
        # accept keyboard focus. Capture phase, so it fires for any child.
        click = Gtk.GestureClick()
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self._on_panel_click)
        self._win.add_controller(click)

    def _title_bar(self) -> Gtk.Widget:
        bar = draggable.make_drag_handle(self._win, self._get_pos, self._save_pos)
        bar.set_spacing(10)
        bar.append(_label("Waystone", "poe-title", wrap=False))
        bar.append(self._league_pill())
        tabs = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        tabs.add_css_class("poe-tabs")
        for key, text in (("home", "Home"), ("price", "Price check"), ("stash", "Stash")):
            b = Gtk.Button(label=text)
            b.add_css_class("poe-tab")
            b.connect("clicked", lambda _b, k=key: self.on_nav and self.on_nav(k))
            tabs.append(b)
            self._tabs[key] = b
        bar.append(tabs)
        bar.append(Gtk.Box(hexpand=True))
        self._login_slot = Gtk.Box()  # LoginBox pill, see attach_loginbox
        bar.append(self._login_slot)
        close = Gtk.Button(icon_name="window-close-symbolic", tooltip_text="Close (Esc / B)")
        close.add_css_class("poe-icon-btn")
        close.connect("clicked", lambda _b: self.hide())
        bar.append(close)
        return bar

    def _league_pill(self) -> Gtk.Widget:
        """Current league; click opens the roster. A plain Button + Popover
        (not DropDown/MenuButton): those want a keyboard grab, which this
        KeyboardMode.NONE layer surface can't give."""
        btn = Gtk.Button(tooltip_text="Change league", valign=Gtk.Align.CENTER)
        btn.add_css_class("poe-pill")
        row = Gtk.Box(spacing=8)
        row.append(_label("●", "poe-dot-ok", wrap=False))
        self._league_label = _label(_esc(self._cfg.get("league", "")), "poe-pill-text", wrap=False)
        row.append(self._league_label)
        row.append(Gtk.Image(icon_name="pan-down-symbolic"))
        btn.set_child(row)
        self._league_pop = Gtk.Popover()
        self._league_pop.set_autohide(False)
        self._league_pop.set_has_arrow(False)
        self._league_pop.set_parent(btn)
        self._league_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._league_pop.set_child(self._league_list)
        btn.connect("clicked", lambda _b: self._league_pop.popdown()
                    if self._league_pop.get_visible() else self._league_pop.popup())
        self._fill_leagues()
        return btn

    def _fill_leagues(self) -> None:
        cur = self._cfg.get("league", "")
        names = self._league_names if cur in self._league_names else [cur, *self._league_names]
        self._league_label.set_text(cur)
        while (c := self._league_list.get_first_child()) is not None:
            self._league_list.remove(c)
        for name in names:
            b = Gtk.Button(label=("● " if name == cur else "   ") + name)
            b.add_css_class("poe-league-item")
            b.get_child().set_xalign(0.0)
            b.connect("clicked", lambda _b, n=name: self._pick_league(n))
            self._league_list.append(b)

    def _pick_league(self, name: str) -> None:
        self._league_pop.popdown()
        if name == self._cfg.get("league"):
            return
        if self.on_league_change is not None:
            self.on_league_change(name)  # saves cfg["league"] and re-prices
        self._fill_leagues()

    def set_leagues(self, names: list[str]) -> None:
        """Full roster from the brain; until then only the configured league."""
        self._league_names = list(names)
        self._fill_leagues()

    def _footer(self) -> Gtk.Widget:
        row = Gtk.Box(spacing=12)
        row.add_css_class("poe-footer")
        for keys, action in (("D-pad", "navigate"), ("A", "toggle"), ("LT / RT", "tabs"), ("B / Esc", "close")):
            hint = Gtk.Box(spacing=5)
            hint.append(_label(_esc(keys), "poe-kbd", wrap=False))
            hint.append(_label(_esc(action), "poe-dim", wrap=False))
            row.append(hint)
        row.append(Gtk.Box(hexpand=True))
        gear = Gtk.ToggleButton(icon_name="emblem-system-symbolic", tooltip_text="Settings")
        gear.add_css_class("poe-icon-btn")
        gear.connect("toggled", lambda b: self._show_settings(b.get_active()))
        row.append(gear)
        row.append(self._resize_grip())
        return row

    # -- controller navigation --------------------------------------------

    def _nav_highlight(self) -> None:
        if not self._nav:
            return
        self._nav_i = max(0, min(self._nav_i, len(self._nav) - 1))
        for i, n in enumerate(self._nav):
            on = self._pad_active and i == self._nav_i
            if on:
                n["widget"].add_css_class("poe-pad-focus")
            else:
                n["widget"].remove_css_class("poe-pad-focus")
            pop = n.get("pop")
            if pop is not None:
                if on:
                    if self._active_pop is not None and self._active_pop is not pop:
                        self._active_pop.popdown()
                    self._active_pop = pop
                    pop.popup()
                elif self._active_pop is pop:
                    pop.popdown()
                    self._active_pop = None
            if on and n.get("scroll"):
                self._scroll_into_view(n["widget"])

    def _scroll_into_view(self, widget) -> None:
        ok, b = widget.compute_bounds(self._list)
        if not ok:
            return
        adj = self._scroll.get_vadjustment()
        top, bottom = b.get_y(), b.get_y() + b.get_height()
        if top < adj.get_value():
            adj.set_value(top)
        elif bottom > adj.get_value() + adj.get_page_size():
            adj.set_value(bottom - adj.get_page_size())

    def _pad_current(self) -> dict | None:
        self._pad_active = True
        if not self._nav:
            return None
        self._nav_i = max(0, min(self._nav_i, len(self._nav) - 1))
        return self._nav[self._nav_i]

    def pad_move(self, direction: int) -> None:
        if self._pad_current() is None:
            return
        self._nav_i = (self._nav_i + direction) % len(self._nav)
        self._nav_highlight()

    def pad_adjust(self, direction: int) -> None:
        cur = self._pad_current()
        self._nav_highlight()
        if cur is not None and cur.get("adjust"):
            cur["adjust"](direction)

    def pad_activate(self) -> None:
        cur = self._pad_current()
        self._nav_highlight()
        if cur is not None:
            cur["activate"]()

    def pad_search(self) -> None:
        if self._search_cb is not None:
            self._search_cb()

    def pad_trade(self) -> None:
        for n in self._nav:
            if n.get("trade"):
                n["activate"]()
                return

    def pad_side(self, direction: int) -> None:
        """Left/right: jump between the mods pane and the listings, back to
        the row last selected on that side."""
        cur = self._pad_current()
        if cur is None:
            return
        nxt = cur.get("right_to" if direction > 0 else "left_to")
        if nxt is not None:
            self._nav_i = self._nav.index(nxt)
            self._nav_highlight()
            return
        side = cur.get("side", "left")
        want = "right" if direction > 0 else "left"
        if side == want:
            self._nav_highlight()
            return
        self._side_pos[side] = self._nav_i
        targets = [i for i, n in enumerate(self._nav) if n.get("side", "left") == want]
        if targets:
            last = self._side_pos.get(want)
            self._nav_i = last if last in targets else targets[0]
        self._nav_highlight()

    def pad_hat(self, axis: str, value: int) -> None:
        """D-pad: up/down moves (holding repeats: 350ms delay, then every
        90ms, until the hat returns to 0); left/right switches panes."""
        if self._hat_timer:
            GLib.source_remove(self._hat_timer)
            self._hat_timer = 0
        if value == 0:
            return
        if axis == "hat_x":
            self.pad_side(value)
            return
        act = lambda: self.pad_move(value)
        act()

        def _repeat():
            act()
            self._hat_timer = GLib.timeout_add(90, _repeat)
            return GLib.SOURCE_REMOVE

        self._hat_timer = GLib.timeout_add(350, _repeat)

    # -- settings: text size ----------------------------------------------

    def _apply_scale(self, scale: float) -> None:
        # One display-wide provider: badges, league and login boxes scale too.
        self._provider.load_from_data(views.scale_css(_CSS.decode(), scale).encode())

    def _settings(self) -> Gtk.Widget:
        drawer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        drawer.add_css_class("poe-settings")
        drawer.append(_label("SETTINGS", "poe-label", wrap=False))
        row = Gtk.Box(spacing=8)
        row.append(_label("Text size", "poe-prop", wrap=False))
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.75, 2.0, 0.05)
        scale.set_value(self._cfg.get("ui_scale", 1.0))
        scale.set_digits(2)
        scale.set_draw_value(True)
        scale.set_hexpand(True)
        scale.set_size_request(160, -1)

        def _changed(sc):
            v = round(sc.get_value(), 2)
            self._cfg["ui_scale"] = v
            self._apply_scale(v)
            self._settle_size()
            # Debounced: a slider drag would otherwise rewrite config.toml
            # on every step.
            if self._scale_save_id:
                GLib.source_remove(self._scale_save_id)
            self._scale_save_id = GLib.timeout_add(500, self._save_scale)

        scale.connect("value-changed", _changed)
        row.append(scale)
        drawer.append(row)
        auto = Gtk.Box(spacing=10)
        sw = Gtk.Switch(active=bool(self._cfg.get("auto_search", False)),
                        valign=Gtk.Align.CENTER)
        sw.add_css_class("poe-sw")
        auto.append(sw)
        auto.append(_label("Search automatically when a mod changes", "poe-prop", wrap=False))
        drawer.append(auto)
        drawer.append(_label("Off: press Search after changing mods. Each search is a "
                             "trade request, and the trade site rate-limits.", "poe-dim"))

        def _auto_changed(s, _p):
            self._cfg["auto_search"] = s.get_active()
            try:
                config.save_auto_search(None, s.get_active())
            except OSError as e:
                _LOG.warning("could not persist auto_search: %s", e)

        sw.connect("notify::active", _auto_changed)
        drawer.append(_label("KEYBINDS", "poe-label", wrap=False))
        grid = Gtk.Grid(column_spacing=14, row_spacing=4)
        for i, (keys, action) in enumerate(views.keybind_rows(self._cfg)):
            k = _label(_esc(keys), "poe-kbd", wrap=False)
            k.set_halign(Gtk.Align.START)
            grid.attach(k, 0, i, 1, 1)
            grid.attach(_label(_esc(action), "poe-dim", wrap=False), 1, i, 1, 1)
        drawer.append(grid)
        return drawer

    def _save_scale(self):
        self._scale_save_id = 0
        try:
            config.save_ui_scale(None, self._cfg["ui_scale"])
        except OSError as e:
            _LOG.warning("could not persist ui_scale: %s", e)
        return GLib.SOURCE_REMOVE

    # -- resize grip ------------------------------------------------------

    def _resize_grip(self) -> Gtk.Widget:
        grip = Gtk.Label(label="◢")
        grip.add_css_class("poe-dim")
        grip.set_cursor_from_name("se-resize")

        # Gesture on the WINDOW, not the grip: the window's top-left is
        # anchored, so window coordinates stay fixed while it grows. The grip
        # itself moves with the edge, which would feed back into the offset.
        drag = Gtk.GestureDrag()
        live = {"on": False, "w": 0, "h": 0, "last": 0}

        def _begin(g, x, y):
            ok, b = grip.compute_bounds(self._win)
            pad = 6  # forgiving hit area around the small glyph
            if not ok or not (b.get_x() - pad <= x <= b.get_x() + b.get_width() + pad
                              and b.get_y() - pad <= y <= b.get_y() + b.get_height() + pad):
                live["on"] = False
                g.set_state(Gtk.EventSequenceState.DENIED)
                return
            live.update(on=True, w=self._list_size[0], h=self._list_size[1], last=0)
            g.set_state(Gtk.EventSequenceState.CLAIMED)

        def _update(_g, dx, dy):
            if not live["on"]:
                return
            now = GLib.get_monotonic_time()
            if now - live["last"] < 16_000:  # ~60 resizes/s
                return
            live["last"] = now
            self._set_list_size(live["w"] + dx, live["h"] + dy)

        def _end(_g, _dx, _dy):
            if live["on"] and self._positions is not None:
                self._positions.set("panel_size", *self._list_size)
            live["on"] = False

        drag.connect("drag-begin", _begin)
        drag.connect("drag-update", _update)
        drag.connect("drag-end", _end)
        self._win.add_controller(drag)
        return grip

    def _split_handle(self) -> Gtk.Widget:
        """Drag to set the item column's width. Like the corner grip, the
        gesture sits on the window: the handle moves with the drag."""
        self._split = Gtk.Box()
        self._split.add_css_class("poe-split")
        self._split.set_cursor_from_name("col-resize")
        drag = Gtk.GestureDrag()
        live = {"on": False, "w": 0, "last": 0}

        def _begin(g, x, y):
            ok, b = self._split.compute_bounds(self._win)
            if not ok or not self._split.get_visible() or not (
                    b.get_x() - 3 <= x <= b.get_x() + b.get_width() + 3
                    and b.get_y() <= y <= b.get_y() + b.get_height()):
                live["on"] = False
                g.set_state(Gtk.EventSequenceState.DENIED)
                return
            live.update(on=True, w=self._card_w, last=0)
            self._split.add_css_class("poe-split-drag")
            g.set_state(Gtk.EventSequenceState.CLAIMED)

        def _update(_g, dx, _dy):
            if not live["on"]:
                return
            now = GLib.get_monotonic_time()
            if now - live["last"] < 16_000:
                return
            live["last"] = now
            self._card_w = max(300, min(1000, int(live["w"] + dx)))
            self._card_slot.set_size_request(self._card_w, -1)
            self._settle_size()

        def _end(_g, _dx, _dy):
            if live["on"] and self._positions is not None:
                self._positions.set("panel_split", self._card_w, 0)
            live["on"] = False
            self._split.remove_css_class("poe-split-drag")

        drag.connect("drag-begin", _begin)
        drag.connect("drag-update", _update)
        drag.connect("drag-end", _end)
        self._win.add_controller(drag)
        return self._split

    def _set_list_size(self, w, h) -> None:
        w, h = max(300, int(w)), max(200, int(h))
        self._list_size = (w, h)
        self._scroll.set_min_content_width(w)
        self._scroll.set_min_content_height(h)
        # GTK windows never shrink on their own; reset so a smaller drag shrinks.
        self._settle_size()

    def _on_panel_click(self, *_):
        LayerShell.set_keyboard_mode(self._win, LayerShell.KeyboardMode.ON_DEMAND)

    def _on_key(self, _ctl, keyval, *_):
        # Diagnostic: the panel holding keyboard focus would swallow the
        # injected Ctrl+Alt+C meant for the game.
        _LOG.info("panel has keyboard focus: got key %s", Gdk.keyval_name(keyval))
        if keyval == Gdk.KEY_Escape:
            # Entry focus lives in a Gtk.Text child; first Esc drops focus so the
            # box stops swallowing keys, second Esc hides the panel.
            focus = self._win.get_focus()
            if isinstance(focus, (Gtk.Entry, Gtk.Text)):
                self._win.set_focus(None)
                return
            self.hide()

    # -- drag-to-move ------------------------------------------------------

    def _get_pos(self):
        return self._pos

    def _save_pos(self, x: int, y: int) -> None:
        w, h = self._win.get_width(), self._win.get_height()
        if w > 0 and h > 0:
            mon_w, mon_h = draggable.monitor_geometry()
            x, y = draggable.clamp_position(x, y, mon_w, mon_h, w, h)
        self._pos = (int(x), int(y))
        if self._positions is not None:
            self._positions.set("panel", *self._pos)
        draggable.set_position(self._win, *self._pos)

    def _cancel_requery(self):
        if self._requery_id:
            GLib.source_remove(self._requery_id)
            self._requery_id = 0

    def _clear(self):
        # show_stash makes the scroll as wide as its table; undo that here.
        self._scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self._cancel_requery()
        if self._busy_spinner is not None:
            self._busy_spinner.stop()
            self._busy_spinner.set_visible(False)
        for pop in self._popovers:
            pop.popdown()
            pop.unparent()
        self._popovers = []
        self._active_pop = None
        self._loading_label = None
        self._nav = []
        self._side_pos = {}
        self._search_cb = None
        self._search_btn = None
        for container in (self._list, self._card_slot, self._header):
            while (child := container.get_first_child()) is not None:
                container.remove(child)

    def _price_row(self, r: dict) -> Gtk.Widget:
        row = Gtk.Box(spacing=8)
        row.add_css_class("poe-row")
        amount = f"<b><u>{_esc(r['amount'])} ×</u></b>" if r["mine"] else f"<b>{_esc(r['amount'])} ×</b>"
        row.append(_label(amount, "poe-price", wrap=False))
        icon = _icon(r["icon"], 24)
        if icon:
            row.append(icon)
        else:
            parts = r["price"].split(" ", 1)
            fallback = parts[1] if len(parts) > 1 else ""
            row.append(_label(_esc(fallback), "poe-dim", wrap=False))
        dot = "●" if r["status"] == "online" else "○"
        who = _label(
            f"{dot} {_esc(r['ign'] or r['seller'])} · {_esc(r['age'])}", "poe-dim", 1.0, wrap=False
        )
        who.set_hexpand(True)
        row.append(who)

        if r.get("display_item"):
            pop = Gtk.Popover()
            pop.set_parent(row)
            pop.set_autohide(False)
            pop.set_position(Gtk.PositionType.RIGHT)
            sw = Gtk.ScrolledWindow(max_content_height=480, propagate_natural_height=True,
                                    max_content_width=380, propagate_natural_width=True)
            sw.set_child(build_card_widget(views.display_item_card(r["display_item"])))
            pop.set_child(sw)
            self._popovers.append(pop)

            pending = {"id": 0}

            def _on_enter(*_):
                # Instant switch: hide whatever popover is showing now, skipping
                # its leave debounce, so hovering down the list never lingers.
                if self._active_pop is not None and self._active_pop is not pop:
                    self._active_pop.popdown()
                if pending["id"]:
                    GLib.source_remove(pending["id"])
                    pending["id"] = 0
                self._active_pop = pop
                pop.popup()

            def _popdown():
                pending["id"] = 0
                if pop.get_parent() is not None:
                    pop.popdown()
                if self._active_pop is pop:
                    self._active_pop = None
                return GLib.SOURCE_REMOVE

            def _on_leave(*_):
                if pending["id"]:
                    GLib.source_remove(pending["id"])
                pending["id"] = GLib.timeout_add(150, _popdown)

            motion = Gtk.EventControllerMotion()
            motion.connect("enter", _on_enter)
            motion.connect("leave", _on_leave)
            row.add_controller(motion)
        # Controller: listings are the right-hand pane; selecting one shows
        # its item card. A or a click opens the trade search it came from:
        # trade2 has no page for a single listing.
        pop_ref = self._popovers[-1] if r.get("display_item") else None

        def _open_trade(*_):
            res = getattr(self, "_result", None)
            if res is not None:
                self._open_uri(views.trade_url(res, self._cfg["league"]))

        click = Gtk.GestureClick()
        click.connect("released", _open_trade)
        row.add_controller(click)
        row.set_cursor_from_name("pointer")
        row.set_tooltip_text("Open on the trade site")
        self._nav.append({"widget": row, "activate": _open_trade,
                          "pop": pop_ref, "scroll": True, "side": "right"})
        return row

    # -- public API (GLib main thread only) --------------------------------

    def attach_loginbox(self, box) -> None:
        """Put the LoginBox pill on the right of the title bar, its status
        message under the title bar."""
        self._loginbox = box
        self._login_slot.append(box.widget)
        self._status_slot.append(box.status)

    def show_loading(self) -> None:
        self._nav_i = 0
        self._pad_active = False
        # New lookup: drop any pending user intent from the previous item.
        self._overrides = {}
        self._prop_overrides = {}
        self._clear()
        self._cols(False, True)
        self._loading_label = _label("checking price…", "poe-dim", wrap=False)
        self._header.append(self._loading_label)
        self._list.append(Gtk.Spinner(spinning=True))
        self._present()

    def set_loading_stage(self, stage: str) -> None:
        """Update the loading text while a lookup is in flight; no-op once
        results are delivered (label cleared) or for unknown stages."""
        text = _LOADING_STAGES.get(stage)
        if text is None or self._loading_label is None:
            return
        self._loading_label.set_label(text)

    def _overrides_list(self) -> list[dict]:
        # Merge stat ({"i": id}) and prop ({"p": key}) overrides into one list.
        out = [{"i": sid, **fields} for sid, fields in self._overrides.items()]
        out += [{"p": key, **fields} for key, fields in self._prop_overrides.items()]
        return out

    def _dispatch_requery(self) -> None:
        # on_requery returns True when dispatched, False when dropped by the
        # in-flight guard. On a drop, re-arm via _schedule_requery: the retry
        # fires 800ms later, by when the in-flight request will have cleared —
        # without this the user's last edit is silently lost (lost-update race).
        if self._on_requery is None:
            return
        overrides_list = self._overrides_list()
        if self._on_requery(overrides_list):
            if self._busy_spinner is not None:
                self._busy_spinner.set_visible(True)
                self._busy_spinner.start()
        else:
            self._schedule_requery(retry=True)  # retry even with auto search off

    def _schedule_requery(self, retry: bool = False) -> None:
        self._cancel_requery()
        if not retry and not self._cfg.get("auto_search", False):
            # Changes wait for Search (rate limits); overrides are kept.
            self._mark_pending()
            return

        def _fire():
            self._requery_id = 0
            self._dispatch_requery()
            return GLib.SOURCE_REMOVE

        self._requery_id = GLib.timeout_add(800, _fire)

    def _mark_pending(self) -> None:
        """Search shows a dot while mod changes wait for it. The card (and
        the button) is rebuilt from the next search result, which clears it."""
        btn = self._search_btn
        if btn is None or btn.has_css_class("poe-btn-pending"):
            return
        btn.set_label("Search  ●")
        btn.add_css_class("poe-btn-pending")
        btn.set_tooltip_text("Mods changed since the last search")

    def _interactive_card(self, result: dict) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.add_css_class("poe-card")

        # Header (mockup A): big 128px item icon on the left, a vertical box on
        # the right carrying name, base, and the prop rows — so properties sit
        # visually "next to the icon". (The hover-popover _card_header stays 44px.)
        card = views.item_card(result.get("item"))
        prop_rows = views.prop_rows(result)
        head = Gtk.Box(spacing=14)
        icon = _icon((card or {}).get("icon"), 112) if card else None
        if icon:
            tile = Gtk.Box()
            tile.add_css_class("poe-icon-tile")
            rarity = (card.get("rarity") or "").lower()
            if rarity in ("rare", "unique", "magic"):
                tile.add_css_class(f"poe-icon-tile-{rarity}")
            tile.append(icon)
            # The icon opens the item's poe2wiki page.
            wiki = Gtk.Button(child=tile, tooltip_text="Open on poe2wiki", valign=Gtk.Align.START)
            wiki.add_css_class("poe-tile")
            wiki.set_cursor_from_name("pointer")

            def _open_wiki(_b=None, card=card):
                self._open_uri(views.wiki_url(card))

            wiki.connect("clicked", _open_wiki)
            self._nav.append({"widget": wiki, "activate": _open_wiki})
            head.append(wiki)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        info.set_hexpand(True)
        if card:
            name_css = "poe-name-unique" if card.get("rarity") == "Unique" else "poe-name"
            info.append(_label(f"<b>{_esc(card.get('name', ''))}</b>", name_css, wrap=False))
            if card.get("base"):
                info.append(_label(_esc(card["base"]), "poe-base", wrap=False))
            if card.get("chips"):
                chips = Gtk.Box(spacing=6)
                chips.set_margin_top(6)
                for c in card["chips"]:
                    chips.append(_label(_esc(c), "poe-chip", wrap=False))
                info.append(chips)
        # Props (Quality/Evasion/ES/Armour/RW/ilvl etc.) render directly under the
        # name/base block, same filter-row widget as stats but routed to {"p": key}.
        info.set_valign(Gtk.Align.CENTER)
        head.append(info)
        box.append(head)
        if card and card.get("stats"):
            # Headline numbers as tiles, up to three per row.
            grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
            for i, st in enumerate(card["stats"]):
                t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
                t.add_css_class("poe-stat")
                t.append(_label(_esc(st["label"]), "poe-dim", wrap=False))
                val = _label(_esc(st["value"]), "poe-stat-val", wrap=False)
                val.set_ellipsize(Pango.EllipsizeMode.END)  # never widen the column
                val.set_tooltip_text(st["value"])
                t.append(val)
                grid.attach(t, i % 3, i // 3, 1, 1)
            box.append(grid)
        # Props get the full column width; beside the icon they wrap per word.
        if prop_rows:
            box.append(_label("PROPERTIES", "poe-label", wrap=False))
            for r in prop_rows:
                box.append(self._filter_row(r))

        for group_label, rows in views.stat_groups(result):
            box.append(_label(_esc(group_label.upper()), "poe-label", wrap=False))
            for r in rows:
                box.append(self._info_row(r) if r.get("display_only") else self._filter_row(r))

        # Search button + busy spinner row
        btn_row = Gtk.Box(spacing=8, orientation=Gtk.Orientation.HORIZONTAL)
        btn_row.set_margin_top(8)
        search_btn = Gtk.Button(label="Search", hexpand=True)
        search_btn.add_css_class("poe-btn")
        search_btn.add_css_class("poe-btn-primary")
        self._search_btn = search_btn
        spinner = Gtk.Spinner()
        spinner.set_visible(False)
        self._busy_spinner = spinner

        def _on_search(_btn):
            self._cancel_requery()
            self._dispatch_requery()

        search_btn.connect("clicked", _on_search)
        self._search_cb = lambda: _on_search(None)
        btn_row.append(search_btn)
        self._nav.append({"widget": search_btn, "activate": self._search_cb})
        btn_row.append(self._trade_button(result))
        # Side by side: right from Search reaches Trade site, left comes back.
        self._nav[-2]["right_to"] = self._nav[-1]
        self._nav[-1]["left_to"] = self._nav[-2]
        btn_row.append(spinner)
        box.append(btn_row)

        return box

    def _summary(self, result: dict) -> Gtk.Widget:
        """Lowest listing, big, over the listings column; count on the right."""
        summary = views.price_summary(result)
        row = Gtk.Box(spacing=8)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        left.append(_label("Lowest listing", "poe-dim", wrap=False))
        price = Gtk.Box(spacing=8)
        if summary["min"] is not None:
            price.append(_label(_esc(summary["min"]), "poe-big", wrap=False))
            icon = _icon(summary["icon"], 28)
            if icon:
                price.append(icon)
            elif summary["currency"]:
                price.append(_label(_esc(summary["currency"]), "poe-base", wrap=False))
        else:
            price.append(_label("—", "poe-big", wrap=False))
        left.append(price)
        row.append(left)
        row.append(Gtk.Box(hexpand=True))
        count = _label(_esc(summary["count"]), "poe-dim", 1.0, wrap=False)
        count.set_valign(Gtk.Align.END)
        row.append(count)
        return row

    def _trade_button(self, result: dict) -> Gtk.Widget:
        """Opens this result on pathofexile.com in the default browser. The
        URL is built at click time so a league switch since render is honored."""
        btn = Gtk.Button(label="Trade site ↗", hexpand=True)
        btn.add_css_class("poe-btn")

        def _on_click(_btn):
            self._open_uri(views.trade_url(result, self._cfg["league"]))

        btn.connect("clicked", _on_click)
        self._nav.append({"widget": btn, "activate": lambda: _on_click(None),
                          "trade": True})
        return btn

    def _open_uri(self, url: str) -> None:
        try:
            Gio.AppInfo.launch_default_for_uri(url, None)
        except GLib.Error as e:
            self.show_error(f"could not open browser: {e.message}")

    def _info_row(self, r: dict) -> Gtk.Widget:
        """A mod the searcher has no filter for (local weapon damage and
        speed count through the DPS/APS properties): shown, not toggleable."""
        row = Gtk.Box(spacing=10)
        row.add_css_class("poe-frow")
        row.set_tooltip_text("Counted in the item's DPS / attack speed filters")
        pad = Gtk.Box()
        pad.set_size_request(32, -1)  # line up with the switches above
        row.append(pad)
        text = _label(_esc(r["label"]), "poe-stat-off")
        text.set_max_width_chars(46)
        text.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        text.set_hexpand(True)
        row.append(text)
        if r.get("tier"):
            row.append(_label(_esc(r["tier"]), "poe-tier-dim", wrap=False))
        return row

    def _filter_row(self, r: dict) -> Gtk.Widget:
        """Editable+toggleable filter row, shared by stats and props.

        Prop rows (kind=="prop") route to self._prop_overrides keyed by the bare
        prop key (the "p:" id prefix is stripped) and emit {"p": key}; every other
        row (stats, and property-tagged stats with kind=="stat") routes to
        self._overrides keyed by integer id and emits {"i": id}.
        """
        if r.get("kind") == "prop":
            store = self._prop_overrides
            key = r["id"][2:] if r["id"].startswith("p:") else r["id"]
        else:
            store = self._overrides
            key = r["id"]
        enabled = r["enabled"]
        css = "poe-stat-on" if enabled else "poe-stat-off"

        row = Gtk.Box(spacing=10)
        row.add_css_class("poe-frow")
        sw = Gtk.Switch(active=enabled, valign=Gtk.Align.CENTER, focusable=False)
        sw.add_css_class("poe-sw")
        row.append(sw)

        text = Gtk.Label(xalign=0.0, hexpand=True)
        # Bounded soft-wrap: max_width_chars caps natural width so the
        # GTK min>natural measure warning cannot return (wrap=True alone,
        # with no upper bound, triggers it on wide stat strings).
        text.set_wrap(True)
        text.set_max_width_chars(46)
        text.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        # Human-readable label: value substituted into the `#` template
        # ("30 to Dexterity", "Item Level 80"); falls back to the raw template.
        text.set_text(r.get("label") or r["text"])  # plain text, no markup
        text.add_css_class(css)
        row.append(text)
        if r.get("tier"):
            tier = _label(_esc(r["tier"]), "poe-tier", wrap=False)
            tier.set_valign(Gtk.Align.CENTER)
            row.append(tier)

        # Roll-less stats (value is None) have no number to filter on, so they get
        # a fixed-width placeholder instead of a dead, useless min-Entry.
        if r["value"] is None:
            placeholder = Gtk.Label(label="—", width_chars=4)
            placeholder.add_css_class("poe-dim")
            row.append(placeholder)
        else:
            entry = Gtk.Entry(width_chars=4, valign=Gtk.Align.CENTER)
            entry.set_max_width_chars(4)
            entry.add_css_class("poe-vbox")
            entry.set_text(r["min"] if r["min"] is not None else "")
            entry.set_alignment(0.5)
            row.append(entry)

            def _on_changed(_e):
                raw = entry.get_text().strip()
                if raw == "":
                    store.setdefault(key, {})["min"] = None
                else:
                    try:
                        val = float(raw)
                    except ValueError:
                        return  # invalid — leave override untouched, don't requery
                    store.setdefault(key, {})["min"] = val
                self._schedule_requery()

            # connect AFTER set_text: a 'changed' handler live during the programmatic fill would write spurious overrides and requery-loop on every rebuild.
            entry.connect("changed", _on_changed)

            def _adjust(direction):
                raw = entry.get_text().strip()
                try:
                    cur = float(raw) if raw else None
                except ValueError:
                    cur = None
                v = views.step_min(cur, direction)
                entry.set_text(str(int(v)) if float(v).is_integer() else str(v))

        # The switch is the single source of truth; text click and pad A flip it.
        def _on_switch(_sw, _pspec):
            on = sw.get_active()
            store.setdefault(key, {})["enabled"] = on
            text.remove_css_class("poe-stat-off" if on else "poe-stat-on")
            text.add_css_class("poe-stat-on" if on else "poe-stat-off")
            self._schedule_requery()

        sw.connect("notify::active", _on_switch)

        def _flip(*_):
            sw.set_active(not sw.get_active())

        # Gesture on the text label only — Entry clicks must not toggle.
        click = Gtk.GestureClick()
        click.connect("pressed", _flip)
        text.add_controller(click)
        self._nav.append({
            "widget": row,
            "activate": _flip,
            "adjust": _adjust if r["value"] is not None else None,
        })
        return row

    def set_tab(self, key: str | None) -> None:
        """Highlight the title-bar tab for the view on screen (None: none)."""
        self.tab = key
        for k, b in self._tabs.items():
            if k == key:
                b.add_css_class("poe-tab-on")
            else:
                b.remove_css_class("poe-tab-on")

    def show_price(self, result: dict) -> None:
        # NOTE: overrides are NOT cleared here — requery responses re-render and
        # brain echoes effective state, so self._overrides stays the source of
        # pending user intent across requeries (cleared only in show_loading).
        # _clear stops/hides the busy spinner before we rebuild.
        self._clear()
        self._cols(True, True)
        self.set_tab("price")
        self._result = result  # listing rows open its trade search
        self._card_slot.append(self._interactive_card(result))
        self._header.append(self._summary(result))
        for r in views.price_rows(result):
            self._list.append(self._price_row(r))
        self._nav_highlight()
        # Size settling is handled by _present's idle _settle_size, which runs
        # after this rebuilt content has been laid out.
        # Don't re-present a panel the user already dismissed with Esc — a stale
        # in-flight response must not pop the overlay back up.
        if self.is_visible():
            self._present()

    def show_currency(self, result: dict) -> None:
        # Single-column view (mockup B): head card + grid stacked in the card
        # slot; the listings scroll is hidden so the unanchored layer window
        # shrinks toward the narrow content instead of the two-column layout.
        self._clear()
        self._cols(True, False)
        self.set_tab("price")
        v = views.currency_view(result)
        self._card_slot.append(build_currency_card(v))
        row = Gtk.Box()
        row.set_margin_top(14)
        row.append(self._trade_button(result))
        self._card_slot.append(row)
        self._nav_highlight()
        # Size settling is handled by _present's idle _settle_size, which runs
        # after this rebuilt content has been laid out.
        if self.is_visible():
            self._present()

    def show_uniques(self, matches: list[dict], min_exalted: float,
                     elapsed: float | None = None) -> None:
        """Unique-scan results: one row per matched item, sorted by price
        (views.unique_rows), valuable rows highlighted. `elapsed` = hotkey
        press to panel delivery, shown so perceived latency stays honest."""
        self._clear()
        self._cols(False, True)
        self.set_tab(None)
        rows = views.unique_rows(matches, min_exalted)
        timing = f" — {elapsed:.1f}s" if elapsed is not None else ""
        self._header.append(
            _label(f"uniques on screen ({len(rows)}){timing}", "poe-dim", wrap=False)
        )
        if not rows:
            self._list.append(_label("nothing recognized", "poe-dim"))
        for r in rows:
            row = Gtk.Box(spacing=8)
            row.add_css_class("poe-row")
            name = _label(
                _esc(r["name"]),
                "poe-name-unique" if r["kind"] == "unique" else "poe-prop",
                wrap=False,
            )
            name.set_hexpand(True)
            price = _label(f'{_esc(r["price"])} ex',
                           "poe-good" if r["good"] else "poe-dim", wrap=False)
            row.append(name)
            if r.get("trend"):
                row.append(_label(_esc(r["trend"]), "poe-dim", wrap=False))
            row.append(price)
            self._list.append(row)
        # Scan results always pop the panel: the hotkey is an explicit ask,
        # unlike a stale in-flight price response racing a dismissed panel.
        self._present()

    def show_stash(self, v: dict, unknown: int = 0, unread: int = 0) -> None:
        """Stash tracker: net worth, its 7-day chart and where the change
        came from on the left; the holdings table on the right."""
        self._clear()
        self._cols(True, True)
        self.set_tab("stash")
        fmt = lambda x, d=1: f"{x:,.{d}f}"
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tile.add_css_class("poe-stat")
        tile.append(_label("Stash net worth · currency tab", "poe-dim", wrap=False))
        big = Gtk.Box(spacing=8)
        big.append(_label(_esc(fmt(v["worth_div"])), "poe-big", wrap=False))
        unit = _label('<span foreground="#89dceb">divine</span>', "poe-cur-dim", wrap=False)
        unit.set_valign(Gtk.Align.BASELINE)
        big.append(unit)
        tile.append(big)
        sub = f"≈ {fmt(v['worth_ex'], 0)} exalted"
        if v.get("worth_chaos"):
            sub += f" · {fmt(v['worth_chaos'], 0)} chaos"
        tile.append(_label(_esc(sub), "poe-kbd-plain", wrap=False))
        if v.get("delta_div") is not None:
            up = v["delta_div"] >= 0
            pct = f" ({v['delta_pct']:+.1f}%)" if v.get("delta_pct") is not None else ""
            tile.append(_label(_esc(f"{'▲' if up else '▼'} {abs(v['delta_div']):,.1f} div{pct} this week"),
                               "poe-trend-up" if up else "poe-trend-down", wrap=False))
        else:
            tile.append(_label("Scan again later to see the change over the week.", "poe-dim"))
        left.append(tile)

        if len(v["history"]) >= 2:
            left.append(_rate_chart({"history": v["history"], "days": v["days"], "have": "divine",
                                     "title": f"{len(v['history'])} scans this week · in divine"}))

        if v.get("farmed_div") is not None:
            split = Gtk.Box(spacing=10, homogeneous=True)
            for label, val in (("Farmed · more currency", v["farmed_div"]),
                               ("Market · price changes", v["market_div"])):
                t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                t.add_css_class("poe-stat")
                t.append(_label(_esc(label), "poe-dim", wrap=False))
                t.append(_label(_esc(f"{val:+,.1f} div"),
                                "poe-trend-up" if val >= 0 else "poe-trend-down", wrap=False))
                split.append(t)
            left.append(split)
        if v.get("movers"):
            left.append(_label("AMOUNT MOVED · IN DIVINE", "poe-label", wrap=False))
            peak = max(abs(m["div"]) for m in v["movers"]) or 1.0
            for m in v["movers"]:
                line = Gtk.Box(spacing=8)
                name = _label(_esc(m["name"]), "poe-cur-dim", wrap=False)
                name.set_size_request(150, -1)
                name.set_ellipsize(Pango.EllipsizeMode.END)
                line.append(name)
                area = Gtk.DrawingArea(hexpand=True, content_height=10)

                def draw(_a, cr, w, h, frac=m["div"] / peak):
                    mid = w * 0.3
                    cr.set_source_rgba(0.804, 0.839, 0.957, 0.18)
                    cr.rectangle(mid, 0, 1, h)
                    cr.fill()
                    if frac >= 0:
                        cr.set_source_rgba(0.651, 0.890, 0.631, 1)  # green #a6e3a1
                        cr.rectangle(mid + 1, 1, frac * (w - mid - 1), h - 2)
                    else:
                        cr.set_source_rgba(0.953, 0.545, 0.659, 1)  # red #f38ba8
                        cr.rectangle(mid + frac * mid, 1, -frac * mid, h - 2)
                    cr.fill()

                area.set_draw_func(draw)
                area.set_valign(Gtk.Align.CENTER)
                line.append(area)
                line.append(_label(_esc(f"{m['div']:+,.{2 if abs(m['div']) < 10 else 1}f}"),
                                   "poe-trend-up" if m["div"] >= 0 else "poe-trend-down", wrap=False))
                left.append(line)
        self._card_slot.append(left)

        notes = []
        if unknown:
            notes.append(f"{unknown} slot{'s' if unknown > 1 else ''} not recognised")
        if unread:
            notes.append(f"{unread} count{'s' if unread > 1 else ''} unreadable, left out")
        self._header.append(_label(
            _esc(f"Holdings · {len(v['rows'])} currencies" + (" · " + ", ".join(notes) if notes else "")),
            "poe-dim", wrap=False))
        grid = Gtk.Grid(column_spacing=14, row_spacing=8)
        heads = ("Currency", "Amount", "Change", "Price (ex)", "Price 7d", "Value (div)")
        for c, h in enumerate(heads):
            grid.attach(_label(_esc(h), "poe-cur-th", xalign=0.0 if c == 0 else 1.0, wrap=False), c, 0, 1, 1)
        for i, r in enumerate(v["rows"], start=1):
            name = _label(_esc(r["name"]), "poe-prop", wrap=False)
            name.set_hexpand(True)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_width_chars(14)
            name.set_tooltip_text(r["name"])
            grid.attach(name, 0, i, 1, 1)
            chg = r["change"]
            cells = [
                (fmt(r["count"], 0), "poe-cur-num"),
                ("—" if not chg else f"{chg:+,}", "poe-dim" if not chg else
                 ("poe-trend-up" if chg > 0 else "poe-trend-down")),
                (views._fmt_rate(r["price"]), "poe-kbd-plain"),
                ("—" if r["trend"] is None else f"{'▲' if r['trend'] >= 0 else '▼'} {abs(r['trend']):.1f}%",
                 "poe-dim" if r["trend"] is None else ("poe-trend-up" if r["trend"] >= 0 else "poe-trend-down")),
                (fmt(r["value_div"], 2 if r["value_div"] < 10 else 1), "poe-cur-num"),
            ]
            for c, (text, css) in enumerate(cells, start=1):
                grid.attach(_label(_esc(text), css, xalign=1.0, wrap=False), c, i, 1, 1)
        self._list.append(grid)
        # No sideways scrolling: the panel grows to fit every column.
        self._scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._present()

    def show_home(self, v: dict) -> None:
        """Home: stash net worth and notes on the left, recent lookups on the
        right. v = {"stash": summary|None, "stash_when": str, "lookups": [...],
        "notes": [...]} (see App.home_view)."""
        self._clear()
        self._cols(True, True)
        self.set_tab("home")
        self._home = v
        act = lambda action, arg=None: self.on_home and self.on_home(action, arg)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        left.set_size_request(340, -1)

        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tile.add_css_class("poe-stat")
        tile.append(_label("Stash net worth · currency tab", "poe-dim", wrap=False))
        st = v.get("stash")
        if st:
            big = Gtk.Box(spacing=8)
            big.append(_label(_esc(f"{st['worth_div']:,.1f}"), "poe-big", wrap=False))
            unit = _label('<span foreground="#89dceb">divine</span>', "poe-cur-dim", wrap=False)
            unit.set_valign(Gtk.Align.BASELINE)
            big.append(unit)
            tile.append(big)
            tile.append(_label(_esc(f"≈ {st['worth_ex']:,.0f} exalted"), "poe-kbd-plain", wrap=False))
            if st.get("delta_div") is not None:
                up = st["delta_div"] >= 0
                pct = f" ({st['delta_pct']:+.1f}%)" if st.get("delta_pct") is not None else ""
                tile.append(_label(_esc(f"{'▲' if up else '▼'} {abs(st['delta_div']):,.1f} div{pct} this week"),
                                   "poe-trend-up" if up else "poe-trend-down", wrap=False))
        else:
            tile.append(_label("No stash scan yet: open the Currency tab in your stash and press Alt+S.",
                               "poe-dim"))
        foot = Gtk.Box(spacing=8)
        foot.set_margin_top(6)
        foot.append(_label(_esc(v.get("stash_when", "")), "poe-dim", wrap=False))
        foot.append(Gtk.Box(hexpand=True))
        if st:
            open_stash = Gtk.Button(label="Open stash")
            open_stash.add_css_class("poe-btn")
            open_stash.add_css_class("poe-btn-primary")
            open_stash.connect("clicked", lambda _b: act("stash"))
            foot.append(open_stash)
            self._nav.append({"widget": open_stash, "activate": lambda: act("stash"), "side": "left"})
        tile.append(foot)
        left.append(tile)
        if st and len(st.get("history", [])) >= 2:
            left.append(_rate_chart({"history": st["history"], "days": st["days"], "have": "divine",
                                     "title": f"{len(st['history'])} scans this week · in divine"}))

        left.append(_label("NOTES", "poe-label", wrap=False))
        for n in v.get("notes", []):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.add_css_class("poe-note")
            if n.get("pinned"):
                box.add_css_class("poe-note-pinned")
            top = Gtk.Box(spacing=4)
            top.append(_label(_esc(("Pinned · " if n.get("pinned") else "") + n["when"]), "poe-note-when", wrap=False))
            top.append(Gtk.Box(hexpand=True))
            for icon, tip, action in (("view-pin-symbolic", "Unpin" if n.get("pinned") else "Pin", "pin"),
                                      ("user-trash-symbolic", "Delete note", "delete")):
                b = Gtk.Button(icon_name=icon, tooltip_text=tip)
                b.add_css_class("poe-icon-btn")
                b.connect("clicked", lambda _b, a=action, t=n["t"]: act(a, t))
                top.append(b)
            box.append(top)
            text = _label(_esc(n["text"]), "poe-note-text")
            text.set_max_width_chars(40)
            box.append(text)
            left.append(box)
        entry = Gtk.Entry(placeholder_text="Write a note…", hexpand=True)
        entry.add_css_class("poe-note-entry")

        def _add(*_):
            text = entry.get_text().strip()
            if text:
                act("note", text)

        entry.connect("activate", _add)
        add = Gtk.Button(label="Add")
        add.add_css_class("poe-pill-btn")
        add.connect("clicked", _add)
        row = Gtk.Box(spacing=8)
        row.append(entry)
        row.append(add)
        left.append(row)
        self._card_slot.append(left)

        head = Gtk.Box(spacing=10)
        head.append(_label("RECENT LOOKUPS", "poe-label", wrap=False))
        head.append(_label(_esc(f"last {len(v.get('lookups', []))} · this league"), "poe-dim", wrap=False))
        head.append(Gtk.Box(hexpand=True))
        filt = Gtk.Box(spacing=2)
        filt.add_css_class("poe-tabs")
        for key, text in (("all", "All"), ("gear", "Gear"), ("unique", "Uniques"), ("currency", "Currency")):
            b = Gtk.Button(label=text)
            b.add_css_class("poe-tab")
            if key == self._home_filter:
                b.add_css_class("poe-tab-on")
            b.connect("clicked", lambda _b, k=key: self._set_home_filter(k))
            filt.append(b)
        head.append(filt)
        self._header.append(head)
        self._fill_lookups()
        self._present()

    def _set_home_filter(self, key: str) -> None:
        self._home_filter = key
        if self._home is not None:
            self.show_home(self._home)

    def _fill_lookups(self) -> None:
        act = lambda action, arg=None: self.on_home and self.on_home(action, arg)
        rows = [e for e in (self._home or {}).get("lookups", [])
                if self._home_filter == "all" or e["kind"] == self._home_filter]
        if not rows:
            self._list.append(_label("No lookups yet: price-check an item with Alt+Z or Share."
                                     if self._home_filter == "all" else "None of this type yet.", "poe-dim"))
            return
        grid = Gtk.Grid(column_spacing=14, row_spacing=10)
        grid.set_margin_end(10)
        grid.set_margin_start(10)
        for c, h in enumerate(("When", "Item", "Priced at", "Now", "")):
            grid.attach(_label(_esc(h), "poe-cur-th", xalign=1.0 if c in (2, 3) else 0.0, wrap=False), c, 0, 1, 1)
        css = {"Unique": "poe-uniq", "Rare": "poe-rare", "Currency": "poe-currency"}
        for i, e in enumerate(rows, start=1):
            grid.attach(_label(_esc(e["when"]), "poe-dim", wrap=False), 0, i, 1, 1)
            item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            item.set_hexpand(True)
            name = _label(f"<b>{_esc(e['name'])}</b>", css.get(e.get("rarity"), "poe-prop"), wrap=False)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_width_chars(18)
            item.append(name)
            sub = _label(_esc(e.get("sub", "")), "poe-base", wrap=False)
            sub.set_ellipsize(Pango.EllipsizeMode.END)
            item.append(sub)
            grid.attach(item, 1, i, 1, 1)
            grid.attach(_label(_esc(e["price"]), "poe-kbd-plain", xalign=1.0, wrap=False), 2, i, 1, 1)
            d = e.get("dir", 0)
            now = ("▲ " if d > 0 else "▼ " if d < 0 else "") + e["now"]
            grid.attach(_label(_esc(now), "poe-trend-up" if d > 0 else "poe-trend-down" if d < 0 else "poe-kbd-plain",
                               xalign=1.0, wrap=False), 3, i, 1, 1)
            btn = Gtk.Button(label="Open", valign=Gtk.Align.CENTER, tooltip_text="Price-check it again")
            btn.add_css_class("poe-pill-btn")
            btn.connect("clicked", lambda _b, x=e: act("open", x))
            grid.attach(btn, 4, i, 1, 1)
            self._nav.append({"widget": btn, "activate": lambda x=e: act("open", x),
                              "side": "right", "scroll": True})
        self._list.append(grid)

    def show_error(self, message: str) -> None:
        self._clear()
        self._cols(False, True)
        self._list.append(_label(_esc(message), "poe-dim"))
        if self.is_visible():
            self._present()

    def _show_settings(self, on: bool) -> None:
        self._drawer.set_visible(on)
        self._listwrap.set_visible(not on)
        self._right.set_visible(on or self._right_wanted)
        self._split.set_visible(self._left.get_visible() and self._right.get_visible())
        self._settle_size()

    def _cols(self, left: bool, right: bool) -> None:
        self._right_wanted = right
        self._left.set_visible(left)
        self._right.set_visible(right or self._drawer.get_visible())
        # Divider only between two visible columns.
        self._split.set_visible(self._left.get_visible() and self._right.get_visible())

    def is_visible(self) -> bool:
        return self._win.get_visible()

    def hide(self) -> None:
        self._cancel_requery()
        self.pad_hat("hat_x", 0)  # stop any held-D-pad repeat
        self._win.set_visible(False)
        # GTK4 windows never shrink once grown. Reset the default size to 1×1 so
        # that on the next present() the window re-sizes to its natural content
        # width/height rather than keeping the previous (larger) surface.
        self._win.set_default_size(1, 1)
        self._league_pop.popdown()
        # Release keyboard so the game regains input the moment the panel hides.
        LayerShell.set_keyboard_mode(self._win, LayerShell.KeyboardMode.NONE)
        if self._on_visibility is not None:
            self._on_visibility(False)

    def _present(self):
        # Follow the game across monitors: re-attach on every present (the game
        # may have moved since the last lookup). Margins are read relative to
        # the target monitor's origin; saved margins are kept when they fit,
        # else defaulted onto that monitor. Failure to resolve keeps the
        # current monitor and position.
        target = draggable.game_window_monitor(self._game_class)
        gdkm = draggable.attach_monitor(self._win, target.get("name") if target else None)
        if gdkm is not None:
            geo = gdkm.get_geometry()
            self._pos = draggable.position_on_monitor(
                self._pos, geo.width, geo.height, _default_pos
            )
        # NONE until the user clicks the panel (see _on_panel_click). With
        # niri's focus-follows-mouse an ON_DEMAND panel takes keyboard focus
        # whenever the cursor rests on it, and the next Alt+Z/Share copy then
        # misses the game. Esc doesn't need panel focus: it's a niri bind.
        LayerShell.set_keyboard_mode(self._win, LayerShell.KeyboardMode.NONE)
        # Start minimal so the layout grows to natural size rather than committing
        # at a stale/huge allocation from the previous (larger) content.
        self._win.set_default_size(1, 1)
        self._win.present()
        # Re-assert the saved/centered spot after present — also exercises the
        # live-margin-after-present path the drag relies on.
        draggable.set_position(self._win, *self._pos)
        if self._on_visibility is not None:
            self._on_visibility(True)
        # The content was just rebuilt; its natural size isn't known until the
        # next layout pass. Re-commit the margin + force a resize on idle so the
        # surface settles to natural size instead of presenting huge (what a
        # manual drag was doing by hand).
        GLib.idle_add(self._settle_size)

    def _settle_size(self):
        self._win.set_default_size(1, 1)
        self._win.queue_resize()
        draggable.set_position(self._win, *self._pos)
        return GLib.SOURCE_REMOVE
