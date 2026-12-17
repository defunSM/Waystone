import logging
import pathlib
import re
import tomllib

_LOG = logging.getLogger("waystone.config")

DEFAULTS = {
    "league": "Conquerors of Wraeclast",  # current league (PoE2 1.0)
    "account_name": "",
    "hotkey_price": "ALT+z",       # Ctrl+D's pass-through habits collided with game keys; Alt+Z is free
    "game_window_class": "steam_app_2694490",  # PoE2 under Proton; verify with: niri msg focused-window
    "poesessid": "",  # paste from browser devtools (Cookie POESESSID). Grants
                      # account access — keep config.toml private (chmod 600).
    "unique_min_exalted": 1.0,  # unique-scan: highlight items worth >= this (exalted)
    "unique_scan_min_price": 0.0,  # unique-scan: ignore items worth < this (exalted).
        # Shrinks the match corpus for faster scans, at a MEASURED misID
        # cost (2026-06-11): a filtered-out item's cell gets claimed by a
        # surviving lookalike at a believable price — at 2.0 the ritual CT
        # shot relabeled ~2ex Omen of Resurgence as "Omen of Sinistral
        # Erasure 843ex" (the true item rounded just under the filter).
        # With the coarse-to-fine pyramid, full-corpus scans run ~1.2s, so
        # the filter buys ~0.6s for that risk. 0 = off (recommended).
    "ui_scale": 1.0,  # overlay text size multiplier (panel Settings slider)
    "auto_search": False,  # re-search on every mod toggle / minimum change
}


# Written on first run. Values must mirror DEFAULTS —
# test_created_template_roundtrips_to_defaults pins the sync.
TEMPLATE = """\
# Waystone config — created automatically on first run.
# Values below are the defaults; edit and restart to apply.

# Current PoE2 league for price lookups.
league = "{league}"

# Your account name (marks your own listings).
account_name = "{account_name}"

# Price-check hotkey. Unique-scan is ALT+x.
hotkey_price = "{hotkey_price}"

# niri app_id of the game (verify with: niri msg focused-window).
game_window_class = "{game_window_class}"

# Optional session cookie (browser devtools -> Cookie POESESSID).
# Grants account access — this file stays chmod 600 for that reason.
poesessid = "{poesessid}"

# Unique-scan: highlight items worth >= this (exalted).
unique_min_exalted = {unique_min_exalted}

# Unique-scan: skip items worth < this (exalted) for faster scans, at a
# measured misidentification risk. 0 = off (recommended).
unique_scan_min_price = {unique_scan_min_price}

# Overlay text size multiplier; the panel's Settings slider writes this.
ui_scale = {ui_scale}

# Re-search on every mod toggle or minimum change. Off by default: each
# change is a trade request, and the trade site rate-limits. When off, press
# Search. The panel's Settings switch writes this.
auto_search = {auto_search_toml}
"""


def migrate_dir(old: pathlib.Path, new: pathlib.Path) -> None:
    """One-shot rename from the pre-Waystone dir name; best-effort."""
    if old.is_dir() and not new.exists():
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            old.rename(new)
            _LOG.info("migrated %s -> %s", old, new)
        except OSError as e:
            _LOG.warning("could not migrate %s -> %s: %s", old, new, e)


def default_path() -> pathlib.Path:
    base = pathlib.Path.home() / ".config"
    migrate_dir(base / "poe2-overlay", base / "waystone")
    return base / "waystone/config.toml"


def _save_line(p: pathlib.Path | None, key: str, toml_value: str) -> None:
    """Persist one `key = value` line: surgical replace so user comments and
    the rest of the file survive; appended when the key is missing."""
    if p is None:
        p = default_path()
    if not p.exists():
        load(p)  # writes the template
    lines = p.read_text().splitlines(keepends=True)
    new = f"{key} = {toml_value}"
    for i, line in enumerate(lines):
        m = re.match(rf"(\s*{key}\s*=\s*(?:\"[^\"]*\"|[^#\s]+))(.*\n?)", line)
        if m:
            lines[i] = new + m.group(2)
            break
    else:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.append(new + "\n")
    p.write_text("".join(lines))


def save_league(p: pathlib.Path | None, league: str) -> None:
    """Persist the league dropdown choice."""
    _save_line(p, "league", '"%s"' % league.replace("\\", "\\\\").replace('"', '\\"'))


def save_ui_scale(p: pathlib.Path | None, scale: float) -> None:
    _save_line(p, "ui_scale", repr(round(float(scale), 2)))


def save_auto_search(p: pathlib.Path | None, on: bool) -> None:
    _save_line(p, "auto_search", "true" if on else "false")


def load(p: pathlib.Path | None = None) -> dict:
    if p is None:
        p = default_path()
    cfg = dict(DEFAULTS)
    if p.exists():
        try:
            cfg.update(tomllib.loads(p.read_text()))
        except tomllib.TOMLDecodeError as e:
            raise SystemExit(f"config error in {p}: {e}")
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch(mode=0o600)
        p.write_text(TEMPLATE.format(**DEFAULTS, auto_search_toml=str(DEFAULTS["auto_search"]).lower()))
        _LOG.info("wrote default config to %s", p)
    return cfg
