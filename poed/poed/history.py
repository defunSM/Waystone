"""Lookup history and notes for the Home screen, saved on this PC next to
stash.json ($XDG_STATE_HOME/waystone/). Plain JSON lists, written atomically."""
import json
import os
import time
from pathlib import Path

from poed import views

KEEP = 50  # lookups kept (newest first)


def _dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "waystone"


def _load(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _save(path: Path, data: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


# -- lookups ---------------------------------------------------------------

def lookups_path() -> Path:
    return _dir() / "lookups.json"


def record(result: dict, clipboard: str, league: str) -> dict | None:
    """One history entry for a fresh price/currency result, or None when the
    result has nothing to show (no item). `clipboard` lets Open re-price it."""
    if result.get("kind") == "currency":
        ex = next((r for r in result.get("rates", []) if r.get("have") == "exalted"), None)
        stack = result.get("stack", 1) or 1
        return {
            "kind": "currency",
            "name": result.get("name", ""),
            "sub": f"Stack of {stack}",
            "rarity": "Currency",
            "price": f"{views._trim(ex['rawUnit'])} ex" if ex else "—",
            "price_ex": ex["rawUnit"] if ex else None,
            "clipboard": clipboard, "league": league,
        }
    item = result.get("item") or {}
    if not item.get("name") and not item.get("baseType"):
        return None
    rarity = item.get("rarity", "")
    s = views.price_summary(result)
    unit = {"exalted": "ex", "divine": "div"}.get(s["currency"], s["currency"])
    price = f"{s['min']} {unit}" if s["min"] else "no listings"
    exalted = s["min"] is not None and s["currency"] == "exalted"
    return {
        "kind": "unique" if rarity == "Unique" else "gear",
        "name": item.get("name") or item.get("baseType", ""),
        "sub": " · ".join(x for x in (rarity, item.get("baseType", "")) if x),
        "rarity": rarity,
        "price": price,
        "price_ex": float(s["min"]) if exalted else None,
        "clipboard": clipboard, "league": league,
    }


def add_lookup(entry: dict, path: Path | None = None, now: float | None = None) -> list[dict]:
    """Prepend entry (dropping an older copy of the same item text), keep
    KEEP, save; returns the list, newest first."""
    path = path or lookups_path()
    entry = {**entry, "t": now if now is not None else time.time()}
    data = [e for e in _load(path) if e.get("clipboard") != entry["clipboard"]]
    data = [entry, *data][:KEEP]
    _save(path, data)
    return data


def load_lookups(league: str, path: Path | None = None) -> list[dict]:
    return [e for e in _load(path or lookups_path()) if e.get("league") == league]


def ago(t: float, now: float | None = None) -> str:
    s = max(0, (now if now is not None else time.time()) - t)
    if s < 60:
        return "now"
    if s < 3600:
        return f"{int(s // 60)}m"
    if s < 86400:
        return f"{int(s // 3600)}h"
    return f"{int(s // 86400)}d"


def now_price(entry: dict, rows: dict) -> tuple[str, int]:
    """("41 ex", direction) from poe2scout rows for currency and uniques,
    direction +1/-1/0 against the price at lookup; ("—", 0) for gear."""
    if entry.get("kind") == "gear":
        return "—", 0
    row = rows.get(entry.get("name", ""))
    p = row.get("price") if row else None
    if not p:
        return "—", 0
    then = entry.get("price_ex")
    d = 0 if not then or abs(p - then) / then < 0.02 else (1 if p > then else -1)
    return f"{views._trim(round(p, 2) if p < 10 else round(p))} ex", d


# -- notes -----------------------------------------------------------------

def notes_path() -> Path:
    return _dir() / "notes.json"


def load_notes(path: Path | None = None) -> list[dict]:
    """Pinned first, then newest first."""
    notes = _load(path or notes_path())
    return sorted(notes, key=lambda n: (not n.get("pinned"), -n.get("t", 0)))


def add_note(text: str, path: Path | None = None, now: float | None = None) -> list[dict]:
    path = path or notes_path()
    text = text.strip()
    if text:
        _save(path, [*_load(path), {"t": now if now is not None else time.time(),
                                    "text": text, "pinned": False}])
    return load_notes(path)


def _edit_note(t: float, path: Path | None, fn) -> list[dict]:
    path = path or notes_path()
    out = []
    for n in _load(path):
        if n.get("t") == t:
            n = fn(n)
            if n is None:
                continue
        out.append(n)
    _save(path, out)
    return load_notes(path)


def toggle_pin(t: float, path: Path | None = None) -> list[dict]:
    return _edit_note(t, path, lambda n: {**n, "pinned": not n.get("pinned")})


def delete_note(t: float, path: Path | None = None) -> list[dict]:
    return _edit_note(t, path, lambda n: None)
