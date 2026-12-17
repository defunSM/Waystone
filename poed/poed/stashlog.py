"""Stash snapshots on disk, and the numbers the Stash view shows.

One snapshot per scan: {t, league, items {name: count}, prices {name:
exalted each}, divine (exalted per divine)}. Prices are stored with the
counts so a later summary can split the change in worth into "farmed"
(more currency, at today's prices) and "market" (the old stash re-priced):

    worth_now - worth_then = farmed + market
    farmed = sum((q_now - q_then) * p_now)
    market = sum(q_then * (p_now - p_then))
"""

import json
import os
import time
from datetime import datetime
from pathlib import Path

KEEP = 1000          # snapshots kept per file (~3 a day for a year)
WINDOW = 7 * 86400   # the summary compares against the stash a week ago


def default_path() -> Path:
    state = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local/state"))
    return state / "waystone" / "stash.json"


def load(path: Path | None = None) -> list[dict]:
    try:
        data = json.loads((path or default_path()).read_text())
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def add(scan: dict, league: str, divine: float, path: Path | None = None,
        now: float | None = None) -> list[dict]:
    """Append this scan as a snapshot (unread counts left out) and return
    the league's snapshots, oldest first."""
    path = path or default_path()
    snaps = load(path)
    items = {i["name"]: i["count"] for i in scan["items"] if not i.get("unread")}
    snaps.append({
        "t": now if now is not None else time.time(),
        "league": league,
        "items": items,
        "prices": {i["name"]: i["price"] for i in scan["items"]},
        "divine": divine,
    })
    snaps = snaps[-KEEP:]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snaps))
    tmp.replace(path)
    return [s for s in snaps if s.get("league") == league]


def _worth(s: dict) -> float:
    return sum(q * s["prices"].get(n, 0) for n, q in s["items"].items())


def summary(snaps: list[dict], trends: dict | None = None) -> dict | None:
    """View data for the latest snapshot vs the oldest one within WINDOW.
    `trends`: poe2scout 7-day % per name, for the price column."""
    if not snaps:
        return None
    cur = snaps[-1]
    dp = cur["divine"] or 1.0
    recent = [s for s in snaps[:-1] if s["t"] >= cur["t"] - WINDOW]
    base = recent[0] if recent else None
    worth = _worth(cur)
    chaos = cur["prices"].get("Chaos Orb")

    rows = []
    for n, q in cur["items"].items():
        p = cur["prices"].get(n, 0)
        rows.append({
            "name": n, "count": q, "price": p, "value_div": q * p / dp,
            "change": q - base["items"].get(n, 0) if base else None,
            "trend": (trends or {}).get(n),
        })
    if base:  # currencies spent to zero since the base
        for n, q in base["items"].items():
            if n not in cur["items"]:
                rows.append({"name": n, "count": 0, "price": cur["prices"].get(n, 0),
                             "value_div": 0.0, "change": -q, "trend": (trends or {}).get(n)})
    rows.sort(key=lambda r: -r["value_div"])
    for r in rows:
        r["share"] = r["value_div"] * dp / worth * 100 if worth else 0.0

    out = {
        "worth_div": worth / dp, "worth_ex": worth,
        "worth_chaos": worth / chaos if chaos else None,
        "rows": rows, "when": cur["t"], "since": base["t"] if base else None,
        "history": [_worth(s) / (s["divine"] or 1.0) for s in [*recent, cur]],
        "days": [datetime.fromtimestamp(s["t"]).strftime("%a") for s in recent] + ["Now"],
    }
    if base:
        then = _worth(base)
        farmed = sum((cur["items"].get(n, 0) - base["items"].get(n, 0)) * cur["prices"].get(n, 0)
                     for n in set(cur["items"]) | set(base["items"]))
        market = sum(q * (cur["prices"].get(n, 0) - base["prices"].get(n, 0))
                     for n, q in base["items"].items())
        out.update({
            "delta_div": (worth - then) / dp,
            "delta_pct": (worth - then) / then * 100 if then else None,
            "farmed_div": farmed / dp, "market_div": market / dp,
            "movers": sorted(
                ({"name": r["name"], "div": r["change"] * r["price"] / dp}
                 for r in rows if r["change"]),
                key=lambda m: -abs(m["div"]))[:6],
        })
    return out
