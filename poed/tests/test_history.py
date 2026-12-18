from poed import history


def _price(name, rarity, base, amount, cur="exalted"):
    return {"kind": "price", "item": {"name": name, "rarity": rarity, "baseType": base},
            "listings": [{"priceAmount": amount, "priceCurrency": cur}], "total": 3}


def test_record_gear_unique_currency():
    g = history.record(_price("Storm Bite", "Rare", "Siege Crossbow", 18), "txt1", "L")
    assert (g["kind"], g["name"], g["sub"], g["price"], g["price_ex"]) == \
        ("gear", "Storm Bite", "Rare · Siege Crossbow", "18 ex", 18.0)
    u = history.record(_price("Heatshiver", "Unique", "Antlered Circlet", 2, "divine"), "t", "L")
    assert (u["kind"], u["price"], u["price_ex"]) == ("unique", "2 div", None)
    c = history.record({"kind": "currency", "name": "Divine Orb", "stack": 4,
                        "rates": [{"have": "exalted", "rawUnit": 230.2}]}, "t", "L")
    assert (c["kind"], c["sub"], c["price"], c["price_ex"]) == ("currency", "Stack of 4", "230.2 ex", 230.2)
    assert history.record({"kind": "price", "item": None}, "t", "L") is None


def test_add_lookup_dedups_and_caps(tmp_path):
    p = tmp_path / "lookups.json"
    for i in range(history.KEEP + 5):
        history.add_lookup({"name": f"i{i}", "clipboard": f"c{i}", "league": "L"}, p, now=i)
    data = history.add_lookup({"name": "again", "clipboard": "c60", "league": "L"}, p, now=100)
    assert len(data) == history.KEEP
    assert data[0]["name"] == "again" and [e["clipboard"] for e in data].count("c60") == 1
    assert history.load_lookups("other", p) == []


def test_now_price_direction():
    rows = {"Divine Orb": {"price": 257.0}, "Heatshiver": {"price": 12.0}}
    assert history.now_price({"kind": "currency", "name": "Divine Orb", "price_ex": 230.0}, rows) == ("257 ex", 1)
    assert history.now_price({"kind": "unique", "name": "Heatshiver", "price_ex": 12.1}, rows) == ("12 ex", 0)
    assert history.now_price({"kind": "gear", "name": "Storm Bite", "price_ex": 18}, rows) == ("—", 0)
    assert history.now_price({"kind": "unique", "name": "Missing"}, rows) == ("—", 0)


def test_notes_add_pin_delete(tmp_path):
    p = tmp_path / "notes.json"
    history.add_note("first", p, now=1)
    history.add_note("  ", p, now=2)  # blank: ignored
    notes = history.add_note("second", p, now=3)
    assert [n["text"] for n in notes] == ["second", "first"]
    notes = history.toggle_pin(1, p)
    assert [n["text"] for n in notes] == ["first", "second"] and notes[0]["pinned"]
    assert [n["text"] for n in history.delete_note(3, p)] == ["first"]


def test_ago():
    assert [history.ago(100 - d, 100) for d in (5, 120, 7200, 172800)] == ["now", "2m", "2h", "2d"]
