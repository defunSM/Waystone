"""Read the PoE2 Currency stash tab from a screenshot.

PoE2 has no stash API a session can read, so this looks at the screen:

 1. Occupied slots have a navy background; empty slots are brown-grey. A
    colour mask finds the occupied ones (no grid calibration needed).
 2. The shot is scaled to 1440 px tall first: the digit templates were cut
    at 1440p, and digits keep their size whatever the slot size.
 3. The stack count (top-left) is read by matching digit templates: a chain
    of glyphs on one baseline, each with a white fill and a dark outline.
    Tesseract was measured at ~half right on these 13 px outlined digits.
 4. The icon is matched against the brain's currency icons (the unique-scan
    corpus' "tagged" rows); Exalted / Greater / Perfect share one icon, and
    the II / III mark in the bottom-right corner picks the tier.

A slot whose count can't be read is reported with count None rather than
guessed; the panel lets the user type it in.
"""

from pathlib import Path

import cv2
import numpy as np

from . import uniquescan

REF_HEIGHT = 1440    # screen height the digit templates were cut at
ICON_THRESH = 0.70   # colour match floor (real currency 0.75-0.90; unknowns ~0.55)
_DIGITS = Path(__file__).with_name("data") / "digits"
_digit_tmpl: dict[str, np.ndarray] | None = None
_corpus_cache: dict | None = None


def find_slots(img: np.ndarray) -> list[tuple[int, int, int, int]]:
    """(x, y, w, h) of every occupied stash slot, reading order (1440p scale)."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (108, 120, 12), (132, 255, 90))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _lab, st, _ = cv2.connectedComponentsWithStats(m)
    lo, hi = 50, 108  # slot sizes at 1440p (scan_image scales the shot first)
    out = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if lo <= w <= hi and lo <= h <= hi and abs(w - h) < w * 0.2 and area > 0.25 * w * h:
            out.append((x, y, w, h))
    return sorted(out, key=lambda s: (s[1] // max(1, s[3] // 2), s[0]))


def _digits() -> dict[str, np.ndarray]:
    global _digit_tmpl
    if _digit_tmpl is None:
        _digit_tmpl = {c: cv2.imread(str(_DIGITS / f"{c}.png"), cv2.IMREAD_GRAYSCALE)
                       for c in "0123456789"}
    return _digit_tmpl


def read_count(slot: np.ndarray) -> int | None:
    """Stack count from a BGR slot crop (1440p scale), or None when unreadable."""
    gray = cv2.cvtColor(slot, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    reg = gray[: int(h * 0.4), : int(w * 0.75)]
    cands = []  # (score, x, y, char, width)
    for c, t in _digits().items():
        th, tw = t.shape
        if th > reg.shape[0] or tw > reg.shape[1]:
            continue
        r = cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED)
        fill, line = t > 180, t < 70
        for yy, xx in zip(*np.where(r > 0.45)):
            p = reg[yy:yy + th, xx:xx + tw]
            # A digit is white where the glyph is and dark on its outline;
            # icon art behind the number rarely is both.
            if p[fill].mean() < 165 or p[line].mean() > 95:
                continue
            # A weak match must be bright white too: gold icon art right
            # after a "10" passed as a faint "3" (score 0.51, fill 178) and
            # read 103; real digits fill 190+ (a weak real "3" in 143: 0.57, 242).
            if r[yy, xx] < 0.6 and p[fill].mean() < 200:
                continue
            cands.append((float(r[yy, xx]), int(xx), int(yy), c, tw))
    strong = [k for k in cands if k[0] > 0.6 and k[1] < w * 0.3]
    if not strong:
        return None
    anchor = max(strong, key=lambda k: k[0])
    out = [anchor]
    while True:  # grow right along the baseline
        c = out[-1]
        nxt = [k for k in cands if c[1] + c[4] - 4 <= k[1] <= c[1] + c[4] + 3
               and abs(k[2] - anchor[2]) <= 2]
        if not nxt:
            break
        out.append(max(nxt, key=lambda k: k[0]))
    while True:  # and left
        c = out[0]
        prv = [k for k in cands if c[1] - k[4] - 3 <= k[1] <= c[1] - k[4] + 4
               and abs(k[2] - anchor[2]) <= 2]
        if not prv:
            break
        out.insert(0, max(prv, key=lambda k: k[0]))
    return int("".join(k[3] for k in out))


def tier_marks(slot: np.ndarray) -> int:
    """Number of white bars in the bottom-right mark: 0, 2 (II) or 3 (III)."""
    h, w = slot.shape[:2]
    reg = cv2.cvtColor(slot[int(h * 0.55):, int(w * 0.6):], cv2.COLOR_BGR2HSV)
    m = cv2.inRange(reg, (0, 0, 180), (180, 70, 255))
    n, _lab, st, _ = cv2.connectedComponentsWithStats(m)
    return sum(1 for i in range(1, n) if st[i][3] >= h * 0.14 and st[i][2] <= 4)


def _corpus(rows: dict) -> list[dict]:
    """Currency icon templates, one per icon file, at the unique scan's
    PXSLOT density, with every name that shares the icon."""
    global _corpus_cache
    tagged = {k: v for k, v in rows.items() if v.get("kind") == "tagged" and v.get("iconPath")}
    key = tuple(sorted(tagged))
    if _corpus_cache is not None and _corpus_cache["key"] == key:
        return _corpus_cache["tmpl"]
    by_file: dict[str, list[str]] = {}
    for name, row in tagged.items():
        by_file.setdefault(row["iconPath"], []).append(name)
    out = []
    for path, names in by_file.items():
        img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if img is None:
            continue
        if img.ndim == 3 and img.shape[2] == 4:
            a = img[:, :, 3:4].astype(np.float32) / 255.0
            img = (img[:, :, :3].astype(np.float32) * a + 12.0 * (1 - a)).astype(np.uint8)
        if abs(img.shape[1] - uniquescan.PXSLOT) > 1:
            s = uniquescan.PXSLOT / img.shape[1]
            img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        out.append({"names": names, "color": img})
    _corpus_cache = {"key": key, "tmpl": out}
    return out


def pick_name(names: list[str], marks: int) -> str:
    """Shared-icon tiers: II = Greater, III = Perfect, none = the plain one."""
    want = {2: "Greater ", 3: "Perfect "}.get(marks)
    if want:
        hit = [n for n in names if n.startswith(want)]
        if hit:
            return hit[0]
    plain = [n for n in names if not n.startswith(("Greater ", "Perfect "))]
    return (plain or sorted(names))[0]


def scan_image(img: np.ndarray, rows: dict) -> dict:
    """{"items": [{name, count, price (exalted each)}], "unknown": slots not
    recognised}. Same name in two slots is summed."""
    corpus = _corpus(rows)
    if img.shape[0] != REF_HEIGHT:
        f = REF_HEIGHT / img.shape[0]
        img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
    found: dict[str, dict] = {}
    unknown = 0
    for x, y, w, h in find_slots(img):
        slot = img[y:y + h, x:x + w]
        count = read_count(slot)
        if count is None and tier_marks(slot) == 0:
            continue  # a reserved, empty slot (dim icon, no number)
        s = uniquescan.PXSLOT / max(w, h)
        small = cv2.resize(slot, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        pad = cv2.copyMakeBorder(small, 6, 6, 6, 6, cv2.BORDER_REPLICATE)
        best, names = 0.0, None
        for t in corpus:
            c = t["color"]
            if c.shape[0] > pad.shape[0] or c.shape[1] > pad.shape[1]:
                continue
            r = float(cv2.matchTemplate(pad, c, cv2.TM_CCOEFF_NORMED).max())
            if r > best:
                best, names = r, t["names"]
        if names is None or best < ICON_THRESH:
            unknown += 1
            continue
        name = pick_name(names, tier_marks(slot))
        e = found.setdefault(name, {"name": name, "count": 0, "price": rows[name].get("price", 0)})
        if count is None:
            e["unread"] = True
        else:
            e["count"] += count
    return {"items": list(found.values()), "unknown": unknown}


def scan_screen(output: str, rows: dict) -> dict | None:
    img = uniquescan.grab_output(output)
    return None if img is None else scan_image(img, rows)
