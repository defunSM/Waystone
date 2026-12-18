import os
import sys

# GL renderer: GTK's Vulkan one logs VK_ERROR_OUT_OF_DATE_KHR on every
# layer-surface resize under niri (harmless, but noisy).
os.environ.setdefault("GSK_RENDERER", "gl")

_LAYER_SHELL = "/usr/lib/libgtk4-layer-shell.so"
if "libgtk4-layer-shell" not in os.environ.get("LD_PRELOAD", "") and os.path.exists(_LAYER_SHELL):
    env = dict(os.environ)
    env["LD_PRELOAD"] = f"{_LAYER_SHELL} {env.get('LD_PRELOAD', '')}".strip()
    os.execve(sys.executable, [sys.executable, "-m", "poed", *sys.argv[1:]], env)

import logging
import signal
import threading
import time
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
gi.require_version("GLibUnix", "2.0")
from gi.repository import Gtk, Gio, GLib, GLibUnix  # noqa: E402

from poed import config
from poed import log as log_mod
from poed import capture
from poed import sessid as sessid_mod
from poed import history, stashlog, stashscan
from poed.badges import BadgeLayer
from poed import brain as brain_module
from poed.brain import Brain
from poed import draggable
from poed import uniquescan
from poed import gamepad, niri
from poed.loginbox import LoginBox
from poed.loginstate import LoginState
from poed.overlay import OverlayPanel
from poed.positions import PositionStore


_REHOVER_MS = 150  # pointer back to the game after the panel hides

def _note_when(t, now):
    """"14:20" today, "Yesterday", else "Mar 4"."""
    d, today = datetime.fromtimestamp(t), datetime.fromtimestamp(now)
    if d.date() == today.date():
        return d.strftime("%H:%M")
    if (today.date() - d.date()).days == 1:
        return "Yesterday"
    return d.strftime("%b %-d")


class App:
    def __init__(self, application, cfg, brain, positions, binds, login_state):
        self.application = application
        self.cfg = cfg
        self.brain = brain
        self.positions = positions
        self.binds = binds
        self.login_state = login_state
        self.panel = None
        self.loginbox = None
        self.badges = None
        self.in_flight = False
        self.last_clipboard = None
        self.last_result = None  # the Price check tab shows it again
        self.gen = 0
        # Kept so the event-stream child isn't GC'd while alive.
        self._events = None
        # Controller: Share = price check anywhere; the rest drives the panel
        # while it's open (see on_pad).
        self.pad = gamepad.Pad(self.on_pad)

    def _deliver(self, gen, result):
        # Drop results from a superseded lookup: a new on_activated bumps gen,
        # so a slow in-flight requery can't clobber a fresh price view.
        if gen != self.gen:
            return GLib.SOURCE_REMOVE
        self.last_result = result
        if result.get("kind") == "currency":
            self.panel.show_currency(result)
        else:
            self.panel.show_price(result)
        return GLib.SOURCE_REMOVE

    def _deliver_error(self, gen, message):
        if gen != self.gen:
            return GLib.SOURCE_REMOVE
        self.panel.show_error(message)
        return GLib.SOURCE_REMOVE

    def _show_loading(self, gen):
        if gen == self.gen:
            self.panel.show_loading()
        return GLib.SOURCE_REMOVE

    def _progress(self, gen, stage):
        if gen != self.gen:
            return GLib.SOURCE_REMOVE
        self.panel.set_loading_stage(stage)
        return GLib.SOURCE_REMOVE

    def _deliver_uniques(self, gen, matches, output, t0):
        if gen != self.gen:
            return GLib.SOURCE_REMOVE
        self.panel.show_uniques(
            matches, self.cfg["unique_min_exalted"],
            elapsed=time.monotonic() - t0,
        )
        if self.badges is not None:
            self.badges.show(matches, self.cfg["unique_min_exalted"], output)
        return GLib.SOURCE_REMOVE

    def run_price(self):
        gen = self.gen
        try:
            text = capture.grab_item_text(self.cfg["game_window_class"])
            if text is None:
                # Open the panel for this one: show_error alone only
                # updates a panel that's already visible.
                GLib.idle_add(self._show_loading, gen)
                GLib.idle_add(self._deliver_error, gen,
                              "nothing copied: with the controller, move the mouse pointer off the game "
                              "window; with the mouse, put the pointer on the item")
                return
            # Only now open the panel (see on_activated).
            GLib.idle_add(self._show_loading, gen)
            self._price_text(text, gen)
        except (RuntimeError, OSError, TimeoutError) as e:
            GLib.idle_add(self._deliver_error, gen, str(e))
        finally:
            self.in_flight = False

    def _price_text(self, text, gen):
        """Price item text, show it, and save it to the lookup history."""
        self.last_clipboard = text
        result = self.brain.request(
            {"cmd": "price", "clipboard": text, "league": self.cfg["league"]},
            on_progress=lambda stage: GLib.idle_add(self._progress, gen, stage),
        )
        GLib.idle_add(self._deliver, gen, result)
        try:
            entry = history.record(result, text, self.cfg["league"])
            if entry is not None:
                history.add_lookup(entry)
        except OSError as e:
            _LOG.warning("lookup history not saved: %s", e)

    # -- Home screen and title-bar tabs -------------------------------------

    def _rows(self):
        """poe2scout rows (warm after startup: milliseconds)."""
        return self.brain.request({"cmd": "uniqueprices", "league": self.cfg["league"]}, timeout=120.0)

    def _stash_view(self, rows):
        league = self.cfg["league"]
        snaps = [s for s in stashlog.load() if s.get("league") == league]
        if not snaps:
            return None, None
        trends = {n: r.get("trend") for n, r in rows.items() if r.get("trend") is not None}
        return stashlog.summary(snaps, trends), snaps[-1]["t"]

    def home_view(self, rows):
        now = time.time()
        stash, t = self._stash_view(rows)
        lookups = []
        for e in history.load_lookups(self.cfg["league"]):
            price_now, d = history.now_price(e, rows)
            lookups.append({**e, "when": history.ago(e["t"], now), "now": price_now, "dir": d})
        notes = [{**n, "when": _note_when(n["t"], now)} for n in history.load_notes()]
        when = ""
        if t is not None:
            a = history.ago(t, now)
            when = "Last scan just now" if a == "now" else f"Last scan {a} ago"
        return {"stash": stash, "stash_when": when, "lookups": lookups, "notes": notes}

    def open_home(self):
        self.gen += 1
        gen = self.gen
        self.panel.show_loading()

        def run():
            try:
                v = self.home_view(self._rows())
            except (RuntimeError, OSError, TimeoutError) as e:
                GLib.idle_add(self._deliver_error, gen, str(e))
                return
            GLib.idle_add(lambda: (gen == self.gen and self.panel.show_home(v), False)[1])

        threading.Thread(target=run, daemon=True).start()

    def open_stash_view(self):
        """The last saved scan, re-summarised; no new screenshot."""
        self.gen += 1
        gen = self.gen
        self.panel.show_loading()

        def run():
            try:
                view, _t = self._stash_view(self._rows())
            except (RuntimeError, OSError, TimeoutError) as e:
                GLib.idle_add(self._deliver_error, gen, str(e))
                return
            if view is None:
                GLib.idle_add(self._deliver_error, gen,
                              "no stash scan yet: open your stash on the Currency tab, then press Alt+S")
            else:
                GLib.idle_add(self._deliver_stash, gen, view, 0, 0)

        threading.Thread(target=run, daemon=True).start()

    def cycle_tab(self, step):
        """LT/RT: previous/next title-bar tab, wrapping. From a view with no
        tab (a unique scan, an error) RT goes to Home, LT to Stash."""
        tabs = ["home", "price", "stash"]
        cur = self.panel.tab
        i = tabs.index(cur) + step if cur in tabs else (0 if step > 0 else -1)
        self.on_nav(tabs[i % len(tabs)])

    def on_nav(self, tab):
        self.panel.set_tab(tab)  # now, so LT/RT keep stepping even past an error
        if tab == "home":
            self.open_home()
        elif tab == "stash":
            self.open_stash_view()
        elif self.last_result is not None:
            self.gen += 1  # a late requery must not replace this
            self._deliver(self.gen, self.last_result)
        else:
            self.panel.show_error("no price check yet: hover an item and press Alt+Z (or Share)")

    def on_home(self, action, arg):
        try:
            if action == "note":
                history.add_note(arg)
            elif action == "pin":
                history.toggle_pin(arg)
            elif action == "delete":
                history.delete_note(arg)
        except OSError as e:
            _LOG.warning("notes not saved: %s", e)
        if action in ("note", "pin", "delete"):
            self.open_home()
        elif action == "stash":
            self.open_stash_view()
        elif action == "open" and not self.in_flight:
            # Re-price from the saved item text: no copy, no game needed.
            self.gen += 1
            gen = self.gen
            self.in_flight = True
            self.panel.show_loading()

            def run():
                try:
                    self._price_text(arg["clipboard"], gen)
                except (RuntimeError, OSError, TimeoutError) as e:
                    GLib.idle_add(self._deliver_error, gen, str(e))
                finally:
                    self.in_flight = False

            threading.Thread(target=run, daemon=True).start()

    def on_requery(self, overrides):
        # Returns True when dispatched, False when dropped — the overlay
        # debounce re-arms on a False so the user's last edit isn't lost.
        if self.in_flight or not self.last_clipboard:
            return False
        self.in_flight = True
        gen = self.gen

        def run_requery():
            try:
                result = self.brain.request(
                    {
                        "cmd": "requery",
                        "clipboard": self.last_clipboard,
                        "league": self.cfg["league"],
                        "overrides": overrides,
                    },
                    on_progress=lambda stage: GLib.idle_add(self._progress, gen, stage),
                )
                GLib.idle_add(self._deliver, gen, result)
            except (RuntimeError, OSError, TimeoutError) as e:
                GLib.idle_add(self._deliver_error, gen, str(e))
            finally:
                self.in_flight = False

        threading.Thread(target=run_requery, daemon=True).start()
        return True

    def _run_login(self, *, startup: bool):
        # Worker body shared by the Login button and startup auto-login:
        # config sid wins, else Firefox auto-detect. The sid VALUE is never
        # printed or logged — only the boolean "was logged in" flag persists.
        # On success the flag is set; on a missing/invalid session the
        # startup path falls back to anonymous quietly (status line only).
        box = self.loginbox
        sid = self.cfg["poesessid"] or sessid_mod.autodetect()
        if not sid:
            # pathofexile.com's POESESSID is a browser-session cookie —
            # Firefox keeps it in memory only, never on disk, so autodetect
            # can't see it. Manual paste is the standard workflow (same as
            # EE2/Awakened). On startup this just means "stay anonymous".
            msg = (
                "previous session not found — paste POESESSID into config.toml"
                if startup
                else "no session — log in on pathofexile.com in Firefox or Zen, or paste POESESSID into config.toml "
                "(F12 on pathofexile.com → Storage → Cookies)"
            )
            GLib.idle_add(box.set_status, msg)
            return
        GLib.idle_add(box.set_busy)
        try:
            result = self.brain.request({"cmd": "login", "sessionId": sid})
            self.login_state.set(True)
            GLib.idle_add(box.set_logged_in, result.get("name", ""))
        except (RuntimeError, OSError, TimeoutError) as e:
            GLib.idle_add(box.set_anonymous)
            GLib.idle_add(box.set_status, str(e))

    def on_login(self):
        threading.Thread(
            target=self._run_login, kwargs={"startup": False}, daemon=True
        ).start()

    def resume_login(self):
        # Startup: if the user was logged in last session, re-run the same
        # resolution the Login click does. Failure stays anonymous quietly.
        if not self.login_state.logged_in():
            return
        _LOG.info("resuming previous login")
        threading.Thread(
            target=self._run_login, kwargs={"startup": True}, daemon=True
        ).start()

    def on_logout(self):
        box = self.loginbox

        def run_logout():
            try:
                self.brain.request({"cmd": "logout"})
                self.login_state.set(False)
                GLib.idle_add(box.set_anonymous)
            except (RuntimeError, OSError, TimeoutError) as e:
                GLib.idle_add(box.set_status, str(e))

        threading.Thread(target=run_logout, daemon=True).start()

    def warm_prices(self):
        """Pull the league's prices and icons in the background, so the first
        Alt+X / Alt+S / currency look-up doesn't wait seconds for poe2scout.
        The brain shares one in-flight pull, so a scan started meanwhile just
        joins it."""
        league = self.cfg["league"]

        def run():
            t0 = time.monotonic()
            try:
                self.brain.request({"cmd": "uniqueprices", "league": league}, timeout=120.0)
            except (RuntimeError, OSError, TimeoutError) as e:
                _LOG.warning("price warm-up failed: %s", e)
                return
            _LOG.info("prices warm for %s in %.1fs", league, time.monotonic() - t0)

        threading.Thread(target=run, daemon=True).start()

    def on_league_changed(self, league):
        if league == self.cfg["league"]:
            return
        self.cfg["league"] = league
        _LOG.info("league changed to %s", league)
        try:
            config.save_league(None, league)
        except OSError as e:
            _LOG.warning("could not persist league: %s", e)
        self.warm_prices()
        # Old-league badges are wrong now; next Alt+X scans the new league.
        if self.badges is not None:
            self.badges.hide()
        # Re-price the visible item in the new league (fresh query, no overrides).
        if self.panel is not None and self.panel.is_visible() and self.last_clipboard:
            self.on_requery([])
        # Re-warm poe2scout snapshot + unique corpus for the new league.
        threading.Thread(
            target=uniquescan.warm, args=(self.brain, self.cfg), daemon=True
        ).start()

    def on_visibility(self, visible):
        # Bind/unbind the consuming Esc only while the panel is shown.
        self.binds.set_panel_visible(visible)
        # Exclusive controller while the panel is open: Steam (and through it
        # the game) stops seeing D-pad/A/B/X/Y used for panel navigation.
        self.pad.grab(visible)
        if not visible:
            # Badges live and die with the panel (Esc dismisses both).
            if self.badges is not None:
                self.badges.hide()

    def on_pad(self, kind, value):
        if kind == "key" and value == gamepad.KEY_RECORD:
            _LOG.info("controller Share pressed")
            self.on_activated("price-check")
            return
        panel = self.panel
        # Everything else is the game's input unless the panel is open (and
        # then the controller is grabbed, so the game doesn't see it).
        if panel is None or not panel.is_visible():
            return
        if kind in ("hat_x", "hat_y"):
            panel.pad_hat(kind, value)
        elif value == gamepad.BTN_EAST:
            self.on_activated("panel-close")
        elif value == gamepad.BTN_SOUTH:
            panel.pad_activate()
        elif value == gamepad.BTN_X:
            panel.pad_search()
        elif value == gamepad.BTN_Y:
            panel.pad_trade()
        elif value == gamepad.BTN_TL:
            panel.pad_adjust(-1)
        elif value == gamepad.BTN_TR:
            panel.pad_adjust(1)
        elif value in (gamepad.BTN_TL2, gamepad.BTN_TR2):
            self.cycle_tab(-1 if value == gamepad.BTN_TL2 else 1)

    def on_activated(self, shortcut_id):
        _LOG.info("trigger: %s", shortcut_id)
        panel = self.panel
        if shortcut_id == "panel-close":
            # Esc: close the panel from any focus state, ahead of the
            # in-flight / focus guards (those gate price lookups, not close).
            if panel is not None:
                panel.hide()
            return
        if panel is None:
            return
        if shortcut_id == "home":
            if not self.in_flight:
                self.open_home()
            return
        if self.in_flight:
            return
        # Focus guard applies to price-check only: it injects Ctrl+C into the
        # focused window. unique-scan just screenshots the monitor — requiring
        # game FOCUS silently ate presses whenever the panel held focus (the
        # timer instrumentation caught 3 presses -> 1 scan, 2026-06-11).
        # The dynamic Alt+X bind already guarantees a game window exists.
        if shortcut_id not in ("unique-scan", "stash-scan") and not capture.is_game_focused(
            self.cfg["game_window_class"]
        ):
            _LOG.info("%s: ignored, game window not focused", shortcut_id)
            return
        # New lookup supersedes any in-flight requery still in the brain.
        self.gen += 1
        self.in_flight = True
        if self.badges is not None:
            self.badges.hide()  # stale badges must not outlive their screen
        if shortcut_id == "stash-scan":
            # The panel sits over the stash: hide it before the screenshot.
            run = lambda: threading.Thread(target=self.run_stash_scan, daemon=True).start()
            if panel.is_visible():
                panel.hide()
                GLib.timeout_add(_REHOVER_MS, lambda: (run(), False)[1])
            else:
                run()
        elif shortcut_id == "unique-scan":
            panel.show_loading()
            panel.set_loading_stage("uniquescan")
            # t0 = hotkey arrival in poed: the user's perceived latency clock
            # (niri -> sh -> FIFO -> us is upstream of this and unmeasurable here).
            threading.Thread(
                target=self.run_unique_scan, args=(time.monotonic(),), daemon=True
            ).start()
        else:
            # No panel until the item is copied: with niri's focus-follows-mouse
            # the panel takes keyboard focus as soon as it maps under the
            # cursor, and the Ctrl+Alt+C would then miss the game.
            start = lambda: threading.Thread(target=self.run_price, daemon=True).start()
            if panel.is_visible():
                # An open panel (e.g. the last result) can sit over the item:
                # while the pointer is on it the game hovers nothing and
                # copies nothing. Hide it, give the game a moment to get the
                # pointer back and re-hover, then copy.
                panel.hide()
                GLib.timeout_add(_REHOVER_MS, lambda: (start(), False)[1])
            else:
                start()

    def run_stash_scan(self):
        gen = self.gen
        try:
            target = draggable.game_window_monitor(self.cfg["game_window_class"])
            output = target.get("name") if target else None
            if output is None:
                GLib.idle_add(self._show_loading, gen)
                GLib.idle_add(self._deliver_error, gen, "no active monitor found")
                return
            img = uniquescan.grab_output(output)  # before the panel reappears
            GLib.idle_add(self._show_loading, gen)
            if img is None:
                GLib.idle_add(self._deliver_error, gen, "screen capture failed")
                return
            rows = self.brain.request(
                {"cmd": "uniqueprices", "league": self.cfg["league"]}, timeout=120.0)
            scan = stashscan.scan_image(img, rows)
            if not scan["items"]:
                GLib.idle_add(self._deliver_error, gen,
                              "no currency found: open your stash on the Currency tab, then press Alt+S")
                return
            divine = (rows.get("Divine Orb") or {}).get("price") or 1.0
            snaps = stashlog.add(scan, self.cfg["league"], divine)
            trends = {n: r.get("trend") for n, r in rows.items() if r.get("trend") is not None}
            view = stashlog.summary(snaps, trends)
            unread = sum(1 for i in scan["items"] if i.get("unread"))
            _LOG.info("stash: %d currencies, %d unknown slots, %d unread, %.1f div",
                      len(scan["items"]), scan["unknown"], unread, view["worth_div"])
            GLib.idle_add(self._deliver_stash, gen, view, scan["unknown"], unread)
        except (RuntimeError, OSError, TimeoutError) as e:
            GLib.idle_add(self._deliver_error, gen, str(e))
        finally:
            self.in_flight = False

    def _deliver_stash(self, gen, view, unknown, unread):
        if gen == self.gen:
            self.panel.show_stash(view, unknown, unread)
        return GLib.SOURCE_REMOVE

    def run_unique_scan(self, t0):
        gen = self.gen
        try:
            # First call after a cold icon cache downloads ~1100 icons
            # brain-side — generous timeout; warm calls answer in <1s.
            rows = self.brain.request(
                {"cmd": "uniqueprices", "league": self.cfg["league"]},
                timeout=120.0,
            )
            t_rows = time.monotonic()
            rows = uniquescan.filter_rows(rows, self.cfg["unique_scan_min_price"])
            # Scan the GAME's monitor (the window tracking on the Alt+X bind
            # guarantees one exists), not the focused window's — poed may hold
            # focus after a price look-up, and active_game_output() would then
            # screenshot the panel's own monitor.
            target = draggable.game_window_monitor(self.cfg["game_window_class"])
            output = target.get("name") if target else None
            if output is None:
                GLib.idle_add(self._deliver_error, gen, "no active monitor found")
                return
            matches = uniquescan.scan_screen(output, rows)
            t_scan = time.monotonic()
            if matches is None:
                GLib.idle_add(self._deliver_error, gen, "screen capture failed")
                return
            _LOG.info(
                "uniquescan: rows=%.2fs capture+match=%.2fs worker-total=%.2fs",
                t_rows - t0, t_scan - t_rows, t_scan - t0,
            )
            GLib.idle_add(self._deliver_uniques, gen, matches, output, t0)
        except (RuntimeError, OSError, TimeoutError) as e:
            GLib.idle_add(self._deliver_error, gen, str(e))
        finally:
            self.in_flight = False

    def on_activate(self, application):
        application.hold()
        self.panel = OverlayPanel(
            application, self.cfg, on_requery=self.on_requery,
            on_visibility=self.on_visibility, positions=self.positions,
        )
        loginbox = LoginBox(self.on_login, self.on_logout)
        self.loginbox = loginbox
        self.panel.attach_loginbox(loginbox)
        # Restore last session's login if the flag is set (resolves a fresh
        # POESESSID live; the value itself is never persisted).
        self.resume_login()
        self.panel.on_league_change = self.on_league_changed
        self.panel.on_nav = self.on_nav
        self.panel.on_home = self.on_home
        self.badges = BadgeLayer(application)

        def fetch_leagues():
            # Roster is cosmetic until it arrives; failure leaves the
            # configured league as the only entry.
            try:
                entries = self.brain.request({"cmd": "leagues"})
                names = [e["id"] for e in entries]
            except (RuntimeError, OSError, TimeoutError) as e:
                _LOG.warning("league roster unavailable: %s", e)
                return
            _LOG.info("league roster: %s", ", ".join(names))
            GLib.idle_add(self.panel.set_leagues, names)

        threading.Thread(target=fetch_leagues, daemon=True).start()
        self.warm_prices()

        if not niri.config_has_include():
            _LOG.warning(
                "hotkeys disabled: add this line to ~/.config/niri/config.kdl: "
                'include optional=true "%s"', niri.BINDS_PATH,
            )
        self.binds.sync()  # create the file so the include resolves
        self.pad.start()

        fifo = niri.open_fifo()
        fifo_buf = b""

        def on_trigger(fd, _cond, _data):
            nonlocal fifo_buf
            try:
                fifo_buf += os.read(fd, 4096)
            except BlockingIOError:
                return GLib.SOURCE_CONTINUE
            while b"\n" in fifo_buf:
                line, fifo_buf = fifo_buf.split(b"\n", 1)
                sid = line.decode("utf-8", "replace").strip()
                if sid in ("price-check", "unique-scan", "stash-scan", "home", "panel-close"):
                    self.on_activated(sid)
            return GLib.SOURCE_CONTINUE

        GLibUnix.fd_add_full(
            GLib.PRIORITY_DEFAULT, fifo, GLib.IOCondition.IN, on_trigger, None,
        )

        try:
            events = self.binds.event_stream()
        except OSError as e:
            _LOG.warning("niri: event stream unavailable (%s); hotkeys stay unbound", e)
        else:
            self._events = events
            ev_fd = events.stdout.fileno()
            os.set_blocking(ev_fd, False)
            ev_buf = b""

            def on_niri_event(fd, _cond, _data):
                nonlocal ev_buf
                try:
                    chunk = os.read(fd, 65536)
                except BlockingIOError:
                    return GLib.SOURCE_CONTINUE
                if not chunk:
                    _LOG.warning("niri: event stream closed; hotkeys unbound until restart")
                    self.binds.stop()
                    return GLib.SOURCE_REMOVE
                ev_buf += chunk
                while b"\n" in ev_buf:
                    line, ev_buf = ev_buf.split(b"\n", 1)
                    self.binds.handle_line(line.decode("utf-8", "replace"))
                return GLib.SOURCE_CONTINUE

            GLibUnix.fd_add_full(
                GLib.PRIORITY_DEFAULT, ev_fd, GLib.IOCondition.IN, on_niri_event, None,
            )

        def on_sigint():
            return self._shutdown("Ctrl+C received")

        def on_sigterm():
            return self._shutdown("SIGTERM received")

        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, on_sigint)
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, on_sigterm)

        # Warm the unique-scan corpus in the background (brain snapshot +
        # icons + poed templates) so the first Alt+X is as fast as the rest.
        threading.Thread(
            target=uniquescan.warm, args=(self.brain, self.cfg), daemon=True
        ).start()

    def _shutdown(self, label):
        _LOG.info("exit: %s, quitting.", label)
        self.binds.stop()
        self.pad.stop()
        if self._events is not None:
            self._events.terminate()
        self.application.quit()
        return GLib.SOURCE_REMOVE


_LOG = logging.getLogger("waystone")


def main():
    log_mod.setup(debug="--debug" in sys.argv or bool(os.environ.get("WAYSTONE_DEBUG")))
    cfg = config.load()
    # Login is click-driven, but persists across restarts: if the user was
    # logged in last session (login.json flag), on_activate re-runs the same
    # resolution a Login click does. The session VALUE is never persisted —
    # the configured poesessid is still honored as the initial brain env.
    sessid = cfg["poesessid"] or ""
    sock = os.path.join(
        os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "waystone-brain.sock"
    )
    brain = Brain(
        brain_dir=brain_module.resolve_brain_dir(),
        socket_path=sock,
        # POE2_LEAGUE steers the brain's startup warm (it otherwise warms
        # "Standard" regardless of config); per-request league still wins.
        env_extra={
            "POE2_LEAGUE": cfg["league"],
            **({"POE2_SESSID": sessid} if sessid else {}),
        },
    )
    brain.start()
    binds = niri.NiriBinds(
        cfg["game_window_class"],
        [(cfg["hotkey_price"], "price-check"), ("ALT+x", "unique-scan"), ("ALT+s", "stash-scan"), ("ALT+w", "home")],
    )
    positions = PositionStore()  # per-panel saved positions (XDG state)
    login_state = LoginState()  # boolean "was logged in" flag (XDG state)
    app_obj = None
    try:
        _LOG.info("brain up: %s", brain.request({"cmd": "ping"}))

        app = Gtk.Application(
            application_id="io.github.kriskruse.waystone",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        app_obj = App(app, cfg, brain, positions, binds, login_state)
        app.connect("activate", app_obj.on_activate)
        app.run(None)
    finally:
        brain.stop()
        binds.stop()


if __name__ == "__main__":
    main()
