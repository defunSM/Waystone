from pathlib import Path

import cv2

from poed import stashscan

FIX = Path(__file__).parent / "fixtures" / "stash_rows.png"


def test_reads_counts_and_tier_marks_from_a_real_tab():
    # Top two rows of a 1440p Currency tab: (count, II/III bars) per occupied
    # slot in reading order. The first slot is reserved: dim icon, no count.
    img = cv2.imread(str(FIX))
    slots = stashscan.find_slots(img)
    got = [(stashscan.read_count(img[y:y + h, x:x + w]), stashscan.tier_marks(img[y:y + h, x:x + w]))
           for x, y, w, h in slots]
    assert got == [(None, 0), (8, 2), (19, 0), (7, 0), (18, 0), (1, 0),
                   (33, 0), (12, 2), (1, 0), (5, 0)]


def test_pick_name_uses_tier_marks():
    names = ["Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb"]
    assert stashscan.pick_name(names, 0) == "Exalted Orb"
    assert stashscan.pick_name(names, 2) == "Greater Exalted Orb"
    assert stashscan.pick_name(names, 3) == "Perfect Exalted Orb"
