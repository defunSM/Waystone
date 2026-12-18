import struct

from poed import gamepad

FMT = "llHHi"  # struct input_event on 64-bit: timeval, type, code, value


def ev(type_, code, value):
    return struct.pack(FMT, 0, 0, type_, code, value)


def test_events_reports_button_downs_and_dpad():
    buf = (ev(0x03, 2, 120) + ev(0x01, 305, 1) + ev(0x01, 167, 1)
           + ev(0x03, gamepad.ABS_HAT0Y, -1) + ev(0, 0, 0))
    assert gamepad.events(buf) == [("trig_l", 120),
        ("key", gamepad.BTN_EAST), ("key", gamepad.KEY_RECORD), ("hat_y", -1)]


def test_events_ignores_releases_repeats_and_partials():
    assert gamepad.events(ev(0x01, 305, 0)) == []   # release
    assert gamepad.events(ev(0x01, 167, 2)) == []   # autorepeat
    assert gamepad.events(ev(0x03, 2, 1)) == [("trig_l", 1)]  # trigger (ABS_Z)
    assert gamepad.events(b"\x00" * 7) == []        # partial read
    # D-pad release (hat back to 0) is reported, so held-repeat can stop.
    assert gamepad.events(ev(0x03, gamepad.ABS_HAT0X, 0)) == [("hat_x", 0)]


def test_device_paths_only_event_joysticks(tmp_path):
    for n in ["usb-Pad-event-joystick", "usb-Pad-joystick", "usb-Kbd-event-kbd"]:
        (tmp_path / n).touch()
    assert [p.split("/")[-1] for p in gamepad.device_paths(str(tmp_path))] == [
        "usb-Pad-event-joystick"]


def test_mask_struct_layout():
    # struct input_mask { __u32 type; __u32 codes_size; __u64 codes_ptr; }
    blob, keep = gamepad._mask_arg(0x03, allow=(16, 17))
    assert len(blob) == 16
    type_, size, ptr = struct.unpack("IIQ", blob)
    assert type_ == 0x03 and size == len(keep.raw) and ptr != 0
    # Only the D-pad hat codes 16/17 pass: byte 2, bits 0 and 1.
    assert keep.raw[2] == 0b11 and sum(keep.raw) == 0b11


def test_grab_ioctl_number():
    # _IOW('E', 0x90, int)
    assert gamepad._EVIOCGRAB == (1 << 30) | (4 << 16) | (ord("E") << 8) | 0x90


def test_stick_events_and_direction():
    import struct
    from poed import gamepad
    buf = struct.pack("llHHi", 0, 0, gamepad.EV_ABS, gamepad.ABS_Y, -30000)
    assert gamepad.events(buf) == [("stick_y", -30000)]
    lo, hi = -32768, 32767
    assert gamepad.stick_dir(-30000, lo, hi, 0) == -1      # pushed up
    assert gamepad.stick_dir(-12000, lo, hi, 0) == 0       # under engage
    assert gamepad.stick_dir(-12000, lo, hi, -1) == -1     # held: hysteresis
    assert gamepad.stick_dir(-3000, lo, hi, -1) == 0       # released
    assert gamepad.stick_dir(25000, lo, hi, -1) == 1       # flicked down


def test_is_gamepad_needs_south_button():
    bits = bytearray(96)
    assert not gamepad.is_gamepad(bytes(bits))      # keyboard's joystick interface
    assert not gamepad.is_gamepad(b"")              # ioctl failed
    bits[gamepad.BTN_SOUTH // 8] |= 1 << (gamepad.BTN_SOUTH % 8)
    assert gamepad.is_gamepad(bytes(bits))


def test_trigger_held_hysteresis():
    assert not gamepad.trigger_held(300, 0, 1023, False)   # light touch
    assert gamepad.trigger_held(700, 0, 1023, False)       # pulled past half
    assert gamepad.trigger_held(400, 0, 1023, True)        # held: hysteresis
    assert not gamepad.trigger_held(200, 0, 1023, True)    # released


def test_regrab_keeps_trigger_state():
    """Each view change re-shows the panel and calls grab(True) again; that
    must not forget a held RT (it fired a second tab switch on release)."""
    pad = gamepad.Pad(lambda *_: None)
    pad.grab(True)
    pad._trig[("pad", "trig_r")] = True
    pad.grab(True)
    assert pad._trig == {("pad", "trig_r"): True}
    pad.grab(False)
    assert pad._trig == {}
