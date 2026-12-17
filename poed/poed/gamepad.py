"""Controller buttons: Share price-checks, B closes the panel (like Esc).

Reads raw evdev events from /dev/input/by-id/*-event-joystick (the user must
be in the `input` group). Listens for poed's whole lifetime and rescans every
few seconds, so a controller plugged in later gets picked up. Unlike the
niri key binds, presses aren't consumed: the game still sees them, which is
why price check sits on Share (PoE2 doesn't use it).

Stick and trigger movement (EV_ABS) is masked off in the kernel with
EVIOCSMASK, except the D-pad hat axes (this pad reports the D-pad as
ABS_HAT0X/Y). Otherwise every stick wiggle would wake Python ~1000x/s. Key and
SYN events stay unmasked: evdev only wakes readers on SYN_REPORT, and it
drops reports that are empty after masking.

While the panel is open, grab(True) takes the controller exclusively
(EVIOCGRAB). Steam reads this same evdev node and the game reads Steam's
virtual pad, so neither sees panel navigation.
"""
import ctypes
import fcntl
import glob
import logging
import os
import struct

import gi

gi.require_version("GLib", "2.0")
gi.require_version("GLibUnix", "2.0")
from gi.repository import GLib, GLibUnix  # noqa: E402

_LOG = logging.getLogger("waystone.gamepad")

_EVENT = struct.Struct("llHHi")  # struct input_event (64-bit): timeval, type, code, value
EV_KEY, EV_ABS, EV_MSC = 0x01, 0x03, 0x04
BTN_SOUTH = 304   # A
BTN_EAST = 305    # B on Xbox layouts, Circle on PlayStation
BTN_X = 307       # X (xpad)
BTN_Y = 308       # Y (xpad)
KEY_RECORD = 167  # Xbox Series Share button (xpad)
ABS_HAT0X, ABS_HAT0Y = 16, 17  # D-pad: -1/0/1
_EVIOCSMASK = 0x40104593  # _IOW('E', 0x93, struct input_mask)
_EVIOCGRAB = 0x40044590   # _IOW('E', 0x90, int)
_RESCAN_S = 3


def events(buf: bytes) -> list[tuple[str, int]]:
    """("key", code) for button downs, ("hat_x"|"hat_y", -1/0/1) for D-pad."""
    out = []
    for i in range(len(buf) // _EVENT.size):
        _s, _us, type_, code, value = _EVENT.unpack_from(buf, i * _EVENT.size)
        if type_ == EV_KEY and value == 1:
            out.append(("key", code))
        elif type_ == EV_ABS and code in (ABS_HAT0X, ABS_HAT0Y):
            out.append(("hat_x" if code == ABS_HAT0X else "hat_y", value))
    return out


def device_paths(by_id: str = "/dev/input/by-id") -> list[str]:
    return sorted(glob.glob(os.path.join(by_id, "*-event-joystick")))


def _mask_arg(type_: int, allow=()):
    """struct input_mask letting only codes in `allow` of `type_` through;
    returns (bytes, buffer). Keep the buffer alive until the ioctl returns."""
    codes = ctypes.create_string_buffer(64)  # zero bit = blocked
    for c in allow:
        codes[c // 8] = codes.raw[c // 8] | (1 << (c % 8))
    return struct.pack("IIQ", type_, len(codes), ctypes.addressof(codes)), codes


class Pad:
    """Calls on_event(kind, value) for each event from events(), on any
    controller."""

    def __init__(self, on_event):
        self._on_event = on_event
        self._watches: dict[str, tuple[int, int]] = {}  # path -> (fd, source id)
        self._timer = 0
        self._grabbed = False

    def grab(self, on: bool) -> None:
        """Exclusive access (EVIOCGRAB) to every open controller, or release.
        Controllers found by a later rescan get the current state."""
        self._grabbed = on
        for path, (fd, _src) in self._watches.items():
            self._set_grab(fd, path)

    def _set_grab(self, fd: int, path: str) -> None:
        try:
            fcntl.ioctl(fd, _EVIOCGRAB, 1 if self._grabbed else 0)
        except OSError as e:
            # EBUSY: someone else holds the grab; EINVAL: releasing an
            # ungrabbed fd. Either way navigation still reaches us.
            _LOG.debug("grab=%s %s: %s", self._grabbed, os.path.basename(path), e)

    def start(self) -> None:
        self._scan()
        self._timer = GLib.timeout_add_seconds(_RESCAN_S, self._scan)

    def _scan(self):
        for path in device_paths():
            if path in self._watches:
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError as e:
                _LOG.debug("skip %s: %s", path, e)
                continue
            for t, allow in ((EV_ABS, (ABS_HAT0X, ABS_HAT0Y)), (EV_MSC, ())):
                arg, _keep = _mask_arg(t, allow)
                try:
                    fcntl.ioctl(fd, _EVIOCSMASK, arg)
                except OSError:
                    pass  # old kernel: works, just more wakeups
            if self._grabbed:
                self._set_grab(fd, path)
            src = GLibUnix.fd_add_full(
                GLib.PRIORITY_DEFAULT, fd,
                GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR,
                self._on_ready, path,
            )
            self._watches[path] = (fd, src)
            _LOG.info("listening: %s", os.path.basename(path))
        return GLib.SOURCE_CONTINUE

    def _on_ready(self, fd, cond, path):
        buf = b""
        if not cond & (GLib.IOCondition.HUP | GLib.IOCondition.ERR):
            try:
                buf = os.read(fd, _EVENT.size * 64)
            except BlockingIOError:
                return GLib.SOURCE_CONTINUE
            except OSError:
                pass
        if not buf:  # unplugged
            self._watches.pop(path, None)
            os.close(fd)
            return GLib.SOURCE_REMOVE
        for kind, value in events(buf):
            self._on_event(kind, value)
        return GLib.SOURCE_CONTINUE

    def stop(self) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        for fd, src in self._watches.values():
            GLib.source_remove(src)
            os.close(fd)
        self._watches = {}
