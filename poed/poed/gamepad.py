"""Controller buttons: Share price-checks, B closes the panel (like Esc).

Reads raw evdev events from /dev/input/by-id/*-event-joystick (the user must
be in the `input` group). Listens for poed's whole lifetime and rescans every
few seconds, so a controller plugged in later gets picked up. Unlike the
niri key binds, presses aren't consumed: the game still sees them, which is
why price check sits on Share (PoE2 doesn't use it).

Stick and trigger movement (EV_ABS) is masked off in the kernel with
EVIOCSMASK, except the D-pad hat axes (this pad reports the D-pad as
ABS_HAT0X/Y). Otherwise every stick wiggle would wake Python ~1000x/s.
The left stick is let through only while the panel holds the grab, and is
turned into the same -1/0/1 events as the D-pad. So are the analog triggers
(xpad reports LT/RT as ABS_Z/ABS_RZ), turned into BTN_TL2/BTN_TR2 presses. Key and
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
BTN_TL = 310      # LB
BTN_TR = 311      # RB
BTN_TL2 = 312     # LT (pads that report triggers as buttons; xpad's become these)
BTN_TR2 = 313     # RT
KEY_RECORD = 167  # Xbox Series Share button (xpad)
ABS_X, ABS_Y = 0, 1             # left stick
ABS_Z, ABS_RZ = 2, 5            # xpad analog triggers LT, RT
ABS_HAT0X, ABS_HAT0Y = 16, 17  # D-pad: -1/0/1
_EVIOCSMASK = 0x40104593  # _IOW('E', 0x93, struct input_mask)
_EVIOCGRAB = 0x40044590   # _IOW('E', 0x90, int)
_KEY_BITS = 96            # (KEY_MAX + 1) / 8
_EVIOCGBIT_KEY = 0x80000000 | (_KEY_BITS << 16) | (0x45 << 8) | (0x20 + EV_KEY)
_EVIOCGABS = 0x80184540   # _IOR('E', 0x40 + axis, struct input_absinfo)
_ON, _OFF = 0.5, 0.3      # stick deflection to engage / release (hysteresis)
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
        elif type_ == EV_ABS and code in (ABS_X, ABS_Y):
            out.append(("stick_x" if code == ABS_X else "stick_y", value))
        elif type_ == EV_ABS and code in (ABS_Z, ABS_RZ):
            out.append(("trig_l" if code == ABS_Z else "trig_r", value))
    return out


def stick_dir(value: int, lo: int, hi: int, prev: int) -> int:
    """Raw stick axis -> -1/0/1 like a hat, with hysteresis so a stick held
    near the threshold doesn't chatter."""
    half = (hi - lo) / 2 or 1
    x = (value - (lo + hi) / 2) / half
    if prev and x * prev > _OFF:
        return prev
    return (x > _ON) - (x < -_ON)


def trigger_held(value: int, lo: int, hi: int, prev: bool) -> bool:
    """Analog trigger pulled past half (released below 30%: hysteresis)."""
    x = (value - lo) / ((hi - lo) or 1)
    return x > (_OFF if prev else _ON)


def _has_key(key_bits: bytes, code: int) -> bool:
    return len(key_bits) > code // 8 and bool(key_bits[code // 8] >> (code % 8) & 1)


def is_gamepad(key_bits: bytes) -> bool:
    """A real controller reports a south face button (A / Cross). Keyboards
    with a joystick-class interface (NuPhy Air75's if02) don't, and must not
    be grabbed while the panel is open."""
    return _has_key(key_bits, BTN_SOUTH)


def _key_bits(fd: int) -> bytes:
    try:
        return fcntl.ioctl(fd, _EVIOCGBIT_KEY, bytes(_KEY_BITS))
    except OSError:
        return b""


def _abs_range(fd: int, axis: int) -> tuple[int, int]:
    try:
        buf = fcntl.ioctl(fd, _EVIOCGABS + axis, bytes(24))
        _val, lo, hi = struct.unpack_from("iii", buf)
        if hi > lo:
            return lo, hi
    except OSError:
        pass
    return -32768, 32767  # xpad


def _abs_value(fd: int, axis: int, default: int) -> int:
    try:
        return struct.unpack_from("i", fcntl.ioctl(fd, _EVIOCGABS + axis, bytes(24)))[0]
    except OSError:
        return default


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
        self._ignored: set[str] = set()  # joystick-class devices that aren't gamepads
        self._timer = 0
        self._grabbed = False
        self._stick: dict[tuple[str, str], int] = {}   # (path, axis) -> last dir
        self._ranges: dict[tuple[str, int], tuple[int, int]] = {}
        self._trig: dict[tuple[str, str], bool] = {}    # (path, trig_l|r) -> held
        self._trig_keys: set[str] = set()  # pads with real BTN_TL2: skip their axes

    def grab(self, on: bool) -> None:
        """Exclusive access (EVIOCGRAB) to every open controller, or release.
        Controllers found by a later rescan get the current state.

        The panel calls this on every re-show (each view change), so a call
        that changes nothing must keep the stick/trigger state: resetting it
        while RT was still held made the next small trigger movement count
        as a second pull (two tabs at once, wrapping round)."""
        if on == self._grabbed:
            return
        self._grabbed = on
        self._stick = {}
        self._trig = {}
        for path, (fd, _src) in self._watches.items():
            self._set_grab(fd, path)
            self._set_mask(fd)
            if on:
                self._seed_triggers(fd, path)

    def _seed_triggers(self, fd: int, path: str) -> None:
        """A trigger already pulled when the panel opens isn't a new press."""
        for kind, axis in (("trig_l", ABS_Z), ("trig_r", ABS_RZ)):
            lo, hi = self._ranges.get((path, axis), (0, 1023))
            self._trig[(path, kind)] = trigger_held(_abs_value(fd, axis, lo), lo, hi, False)

    def _set_mask(self, fd: int) -> None:
        sticks = (ABS_X, ABS_Y, ABS_Z, ABS_RZ) if self._grabbed else ()
        for t, allow in ((EV_ABS, (ABS_HAT0X, ABS_HAT0Y) + sticks), (EV_MSC, ())):
            arg, _keep = _mask_arg(t, allow)
            try:
                fcntl.ioctl(fd, _EVIOCSMASK, arg)
            except OSError:
                pass  # old kernel: works, just more wakeups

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
            if path in self._watches or path in self._ignored:
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError as e:
                _LOG.debug("skip %s: %s", path, e)
                continue
            bits = _key_bits(fd)
            if not is_gamepad(bits):
                os.close(fd)
                self._ignored.add(path)  # don't reopen it every rescan
                _LOG.info("ignoring (not a gamepad): %s", os.path.basename(path))
                continue
            self._set_mask(fd)
            for axis in (ABS_X, ABS_Y, ABS_Z, ABS_RZ):
                self._ranges[(path, axis)] = _abs_range(fd, axis)
            if _has_key(bits, BTN_TL2):
                self._trig_keys.add(path)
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
            if kind.startswith("trig_"):
                if not self._grabbed or path in self._trig_keys:
                    continue  # its BTN_TL2/TR2 key events already arrive
                lo, hi = self._ranges.get((path, ABS_Z if kind == "trig_l" else ABS_RZ), (0, 1023))
                prev = self._trig.get((path, kind), False)
                held = trigger_held(value, lo, hi, prev)
                self._trig[(path, kind)] = held
                if held and not prev:
                    self._on_event("key", BTN_TL2 if kind == "trig_l" else BTN_TR2)
                continue
            if kind.startswith("stick_"):
                if not self._grabbed:
                    continue  # mask change not applied yet
                hat = "hat_x" if kind == "stick_x" else "hat_y"
                lo, hi = self._ranges.get((path, ABS_X if hat == "hat_x" else ABS_Y),
                                          (-32768, 32767))
                prev = self._stick.get((path, hat), 0)
                d = stick_dir(value, lo, hi, prev)
                if d == prev:
                    continue
                self._stick[(path, hat)] = d
                kind, value = hat, d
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
