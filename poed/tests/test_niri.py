from poed import niri


def testniri_key():
    assert niri.niri_key("ALT+z") == "Alt+Z"
    assert niri.niri_key("ALT_SHIFT+d") == "Alt+Shift+D"
    assert niri.niri_key("Escape") == "Escape"


def test_render_binds():
    kdl = niri.render_binds([("ALT+z", "price-check")], "/run/x.fifo")
    assert 'Alt+Z repeat=false { spawn "sh" "-c" "echo price-check 1<>/run/x.fifo"; }' in kdl
    assert niri.render_binds([]).endswith("binds {\n}\n")


def test_game_output():
    wins = [{"id": 1, "app_id": "g", "workspace_id": 7, "is_focused": False}]
    ws = [{"id": 7, "output": "DP-3"}]
    assert niri.game_output("g", wins, ws) == "DP-3"
    assert niri.game_output("x", wins, ws) is None


def test_binds_follow_game_window_and_panel(tmp_path):
    path = tmp_path / "b.kdl"
    b = niri.NiriBinds("g", [("ALT+z", "price-check")], path=str(path), fifo="/f")
    b.sync()
    assert "Alt+Z" not in path.read_text()
    b.handle_line('{"WindowOpenedOrChanged":{"window":{"id":5,"app_id":"g"}}}')
    assert "Alt+Z" in path.read_text()
    b.set_panel_visible(True)
    assert "Escape" in path.read_text()
    b.handle_line('{"WindowClosed":{"id":5}}')
    text = path.read_text()
    assert "Alt+Z" not in text and "Escape" in text
    b.stop()
    assert path.read_text().endswith("binds {\n}\n")
