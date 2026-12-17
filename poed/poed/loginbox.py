"""Login/status pill for the panel's title bar.

Click-only: the Login button is the sole trigger for cookie detection; the
panel never auto-detects at startup. Shows ○ anonymous / ● <account name>
and one button that swaps Login/Logout per state. `status` is a separate
label the panel puts under the title bar for detection messages.

All text is set via Gtk.Label.set_text (no markup) — the account name is a
remote value, and set_text needs no escaping.
"""

import logging

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

_LOG = logging.getLogger("waystone.login")


class LoginBox:
    def __init__(self, on_login, on_logout):
        self._on_login = on_login
        self._on_logout = on_logout
        self._mode = "anonymous"  # "anonymous" | "logged_in" (button label source)

        self.widget = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        self.widget.add_css_class("poe-pill")
        self._dot = Gtk.Label()
        self._name = Gtk.Label(xalign=0.0)
        self._name.add_css_class("poe-pill-text")
        self._btn = Gtk.Button()
        self._btn.add_css_class("poe-pill-btn")
        self._btn.connect("clicked", self._on_click)
        self.widget.append(self._dot)
        self.widget.append(self._name)
        self.widget.append(self._btn)

        self.status = Gtk.Label(xalign=0.0, wrap=True, visible=False,
                                margin_start=18, margin_end=18, margin_bottom=6)
        self.status.add_css_class("poe-dim")
        self.set_anonymous()

    def _on_click(self, _btn):
        _LOG.info("button clicked")
        if self._mode == "logged_in":
            self._on_logout()
        else:
            # Visibly react before on_login runs — detection can fail fast and
            # would otherwise leave the button looking dead.
            self.set_busy()
            self._on_login()

    def _show(self, dot: str, name: str, button: str, status: str = "") -> None:
        self._dot.set_text(dot)
        self._dot.set_css_classes(["poe-dot-ok" if dot == "●" else "poe-dim"])
        self._name.set_text(name)
        # Logged out shows just the button: the title bar stays narrow.
        self._dot.set_visible(name != "anonymous")
        self._name.set_visible(name != "anonymous")
        self._btn.set_label(button)
        self.status.set_text(status)
        self.status.set_visible(bool(status))

    # -- public API (GLib main thread only) --------------------------------

    def set_anonymous(self) -> None:
        self._mode = "anonymous"
        self._show("○", "anonymous", "Login")

    def set_busy(self) -> None:
        self._show("○", "checking…", self._btn.get_label() or "Login")

    def set_logged_in(self, name: str) -> None:
        _LOG.info("verified")
        self._mode = "logged_in"
        self._show("●", name or "logged in", "Logout")

    def set_status(self, message: str) -> None:
        _LOG.info("status — %s", message)
        # Detection failed/finished without logging in: back to anonymous so
        # the user can read the message and retry.
        self._mode = "anonymous"
        self._show("○", "anonymous", "Login", message)
