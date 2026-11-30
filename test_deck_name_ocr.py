"""Deck-name OCR on the main menu: real captures and made-up names on the
game's dotted panel, at 1920x1080 and smaller windows."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

import RankDetector as R  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "test_fixtures")
REAL = os.path.join(FIX, "deck_name_gengar_testing.png")   # captured at 1942x1136
OTHER = os.path.join(FIX, "deck_name_other_screen.png")     # the box over a battle


def _scaled(img, window_h):
    s = window_h / 1136.0
    return img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.BICUBIC)


def _synth(name, window_h):
    """A name drawn on the real dotted panel, as the padded capture sees it."""
    s = window_h / 1136.0
    panel = Image.open(REAL).convert("RGB").crop((0, 0, 48, 24))
    w, h = round(219 * 1.7 * s), round(24 * 1.6 * s)
    img = Image.new("RGB", (w, h))
    for x in range(0, w, max(1, round(48 * s))):
        img.paste(panel.resize((max(1, round(48 * s)), h)), (x, 0))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "bahnschrift.ttf"),
                              max(8, round(19 * s)))
    draw.text(((w - draw.textlength(name, font=font)) / 2, h / 2 - 10 * s), name, fill=(98, 98, 104), font=font)
    return img.filter(ImageFilter.GaussianBlur(0.35 * s))


def test_real_capture_at_each_size():
    img = Image.open(REAL).convert("RGB")
    for window_h in (1136, 1080, 900):
        text, conf = R.read_deck_name_image(_scaled(img, window_h))
        assert text == "Gengar Testing", (window_h, text, conf)


def test_box_reaching_past_the_panel():
    """25 Nov 2026 at 1920x1080: the padded box takes in the panel's red
    edges and the rim above the name; every menu read came back empty."""
    img = Image.open(os.path.join(FIX, "deck_name_drill_3_panel_edges.png")).convert("RGB")
    text, conf = R.read_deck_name_image(img)
    assert text == "Drill 3", (text, conf)


def test_other_screen_is_not_a_deck_name():
    text, conf = R.read_deck_name_image(Image.open(OTHER).convert("RGB"))
    assert text is None, (text, conf)


def test_long_names_with_numbers_at_1080():
    for name in ("Pult Hammers NAIC 2026", "Dengo Pult ATL NEW ED", "Kellers Pult Baltimore",
                 "Miraidon 3.0", "Grimmsnarl Froslass"):
        text, conf = R.read_deck_name_image(_synth(name, 1080))
        assert text == name, (name, text, conf)


def test_snaps_to_a_known_name():
    assert R.snap_deck_name("Oragapult Ousknoir", ["Dragapult Dusknoir", "Dragapult"]) == "Dragapult Dusknoir"


def _rendered(text):
    """A deck name drawn the size the game draws it, on a light panel."""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (369, 38), (226, 228, 232))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 14)
    draw.text(((369 - draw.textlength(text, font=font)) / 2, 11), text, fill=(96, 100, 108), font=font)
    return img


def test_dropped_space_is_put_back():
    """'mind her jack' read as 'mind herjack' (29 Nov 2026): the j's tail
    curls under the r and Tesseract saw no space. Measured above the
    baseline the gap is a space's width."""
    import cv2
    import numpy as np
    from RankDetector import _deck_name_variants, _respace_agreed
    gray = cv2.cvtColor(np.array(_rendered("mind her jack")), cv2.COLOR_RGB2GRAY)
    variants = list(_deck_name_variants(gray))
    assert _respace_agreed("mind herjack", variants) == "mind her jack"
    assert _respace_agreed("mindherjack", variants) == "mind her jack"


def test_snap_keeps_the_spaced_spelling():
    assert R.snap_deck_name("mind her jack", ["mind herjack"]) == "mind her jack"
    assert R.snap_deck_name("mind herjack", ["mind her jack"]) == "mind her jack"
    assert R.snap_deck_name("Drill 3", ["Drill 3", "Drill3"]) == "Drill 3"


def test_no_space_added_inside_words():
    """Narrow letters that just sit apart ('i l', 'i n') aren't spaces."""
    import cv2
    import numpy as np
    from RankDetector import _deck_name_variants, _respace_agreed
    for name, truth in (("deck_name_drill_3.png", "Drill 3"), ("deck_name_drill_3_panel_edges.png", "Drill 3"),
                        ("deck_name_gengar_testing.png", "Gengar Testing")):
        gray = cv2.cvtColor(np.array(Image.open(os.path.join(FIX, name)).convert("RGB")), cv2.COLOR_RGB2GRAY)
        assert _respace_agreed(truth, list(_deck_name_variants(gray)), tries=6) == truth, name


if __name__ == "__main__":
    passed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            passed += 1
            print(f"PASS {name}")
    print(f"{passed} passed")
