from poed import stashlog

DAY = 86400


def _scan(items, prices):
    return {"items": [{"name": n, "count": q, "price": prices[n]} for n, q in items.items()]}


def test_farmed_plus_market_is_the_change(tmp_path):
    p = tmp_path / "stash.json"
    prices0 = {"Divine Orb": 200, "Chaos Orb": 10, "Exalted Orb": 1}
    prices1 = {"Divine Orb": 230, "Chaos Orb": 12, "Exalted Orb": 1}
    stashlog.add(_scan({"Divine Orb": 10, "Chaos Orb": 100, "Exalted Orb": 500}, prices0),
                 "L", 200, path=p, now=1000.0)
    snaps = stashlog.add(_scan({"Divine Orb": 12, "Chaos Orb": 50, "Exalted Orb": 500}, prices1),
                         "L", 230, path=p, now=1000.0 + 6 * DAY)
    s = stashlog.summary(snaps, {"Divine Orb": 15.0})
    then, now = 10 * 200 + 1000 + 500, 12 * 230 + 600 + 500
    assert round(s["worth_ex"]) == now
    assert abs((s["farmed_div"] + s["market_div"]) * 230 - (now - then)) < 1e-6
    assert round(s["farmed_div"] * 230) == 2 * 230 - 50 * 12
    rows = {r["name"]: r for r in s["rows"]}
    assert rows["Divine Orb"]["change"] == 2 and rows["Divine Orb"]["trend"] == 15.0
    assert s["movers"][0]["name"] == "Chaos Orb"  # -600 ex beats +460 ex
    assert s["days"][-1] == "Now" and len(s["history"]) == 2


def test_old_snapshots_and_other_leagues_are_ignored(tmp_path):
    p = tmp_path / "stash.json"
    pr = {"Divine Orb": 200}
    stashlog.add(_scan({"Divine Orb": 1}, pr), "L", 200, path=p, now=0.0)
    stashlog.add(_scan({"Divine Orb": 5}, pr), "Other", 200, path=p, now=8 * DAY)
    snaps = stashlog.add(_scan({"Divine Orb": 3}, pr), "L", 200, path=p, now=8 * DAY + 1)
    assert len(snaps) == 2
    s = stashlog.summary(snaps)
    assert s["since"] is None and "delta_div" not in s  # the first is older than a week
    assert s["worth_div"] == 3
