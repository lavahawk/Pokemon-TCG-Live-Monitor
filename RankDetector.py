"""
Rank Detector Module - OCR-based screen scanning for Pokemon TCG Live
Detects rank numbers from the main menu using region-based OCR
Works at any resolution using WINDOW-RELATIVE positioning
Automatically finds the game window regardless of position
"""

import cv2
import numpy as np
import mss
import pytesseract
import json
import os
from PIL import Image

# Get the script's directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REGIONS_CONFIG = os.path.join(BASE_DIR, "screen_regions.json")
RANK_PAD_Y = 0.35  # see extract_rank()


def _find_tesseract():
    """Locate the Tesseract OCR executable.

    Checks (in order):
      1. A portable Tesseract bundled in the app folder (e.g. ``tesseract/``
         or ``.tesseract/``) — used by the portable/no-admin build.
      2. The standard system install path.
      3. Any ``tesseract.exe`` on PATH.
    Returns the path string, or the default system path as a last resort.
    """
    candidates = [
        os.path.join(BASE_DIR, "tesseract", "tesseract.exe"),
        os.path.join(BASE_DIR, ".tesseract", "tesseract.exe"),
        os.path.join(BASE_DIR, "Tesseract-OCR", "tesseract.exe"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    # Fall back to PATH lookup.
    import shutil
    on_path = shutil.which("tesseract")
    if on_path:
        return on_path
    return r"C:\Program Files\Tesseract-OCR\tesseract.exe"


# Configure Tesseract path (portable-first, then system).
pytesseract.pytesseract.tesseract_cmd = _find_tesseract()


class RankDetector:
    """Handles OCR-based rank detection from screen regions"""
    
    def __init__(self):
        self.regions = self.load_regions()
        # No long-lived mss instance: mss holds GDI handles until close()
        # and is thread-bound (BUG-010). Captures open a short-lived one.
        self.game_window = None
        self.screen_validators = {}  # Cache for screen validation templates
    
    def load_regions(self):
        """Load saved screen regions from config file"""
        if os.path.exists(REGIONS_CONFIG):
            with open(REGIONS_CONFIG, 'r') as f:
                return json.load(f)
        return {}
    
    def find_game_window(self):
        """
        Find the Pokemon TCG Live game window (exact title match).

        Returns:
            dict {'hwnd','title','left','top','width','height'} or None
        """
        from game_window import game_rect
        self.game_window = game_rect()
        return self.game_window

    def get_absolute_region(self, region_name):
        """
        Get absolute screen coordinates for a region
        Automatically adjusts for window position AND scales with window size
        
        Args:
            region_name: Name of the region
            
        Returns:
            dict with absolute coordinates or None
        """
        if region_name not in self.regions:
            print(f"Region '{region_name}' not found in config.")
            return None
        
        region = self.regions[region_name]
        
        # Check if region uses relative coordinates (has 'relative' flag)
        if region.get('relative', False):
            # Find game window
            window = self.find_game_window()
            if not window:
                return None
            
            # Check if region uses percentage-based positioning (NEW in v2.0)
            if 'percent_x' in region and 'percent_y' in region:
                # Scale position and size based on window dimensions
                offset_x = int(window['width'] * region['percent_x'])
                offset_y = int(window['height'] * region['percent_y'])
                width = int(window['width'] * region['percent_width'])
                height = int(window['height'] * region['percent_height'])
                
                return {
                    'left': window['left'] + offset_x,
                    'top': window['top'] + offset_y,
                    'width': width,
                    'height': height
                }
            else:
                # Old pixel-based offsets (backwards compatible but won't scale)
                return {
                    'left': window['left'] + region['offset_x'],
                    'top': window['top'] + region['offset_y'],
                    'width': region['width'],
                    'height': region['height']
                }
        else:
            # Old format: absolute coordinates (backwards compatible)
            return {
                'left': region['left'],
                'top': region['top'],
                'width': region['width'],
                'height': region['height']
            }
    
    def capture_region(self, region_name, pad_y=0.0, pad_x=0.0):
        """
        Capture a specific screen region
        Automatically finds game window and adjusts coordinates

        Args:
            region_name: Name of the region defined in config
            pad_y: extra height above AND below, as a fraction of the region's
                   own height (so it scales with the window like the region)
            pad_x: the same, left AND right, as a fraction of its width

        Returns:
            PIL Image of the captured region or None if region not found
        """
        # Get absolute coordinates (handles both relative and absolute regions)
        abs_region = self.get_absolute_region(region_name)
        if not abs_region:
            return None
        if pad_y:
            extra = int(round(abs_region["height"] * pad_y))
            abs_region = dict(abs_region, top=abs_region["top"] - extra,
                              height=abs_region["height"] + 2 * extra)
        if pad_x:
            extra = int(round(abs_region["width"] * pad_x))
            abs_region = dict(abs_region, left=abs_region["left"] - extra,
                              width=abs_region["width"] + 2 * extra)
        
        # Validate region bounds
        if abs_region["width"] <= 0 or abs_region["height"] <= 0:
            return None
        
        # Negative coordinates are valid on multi-monitor setups (a monitor
        # left of / above the primary one), so they are NOT rejected.
        
        # Capture the screen region
        monitor = {
            "top": abs_region["top"],
            "left": abs_region["left"],
            "width": abs_region["width"],
            "height": abs_region["height"]
        }
        
        try:
            import ocr_debug
            ocr_debug.report(region_name, monitor)
        except Exception:
            pass
        # The game window's own pixels first: they're right even when another
        # window covers the game (25 Nov 2026: Explorer over the menu after a
        # battle lost its rank). The screen is the fallback.
        window = self.game_window
        if window and window.get("hwnd"):
            try:
                from game_window import capture_window
                shot, rect = capture_window(window["hwnd"])
                if shot is not None:
                    x = monitor["left"] - rect["left"]
                    y = monitor["top"] - rect["top"]
                    if x >= 0 and y >= 0 and x + monitor["width"] <= shot.width \
                            and y + monitor["height"] <= shot.height:
                        return shot.crop((x, y, x + monitor["width"], y + monitor["height"]))
            except Exception:
                pass
        try:
            with mss.mss() as sct:
                screenshot = sct.grab(monitor)
            img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
            return img
        except Exception:
            return None
    
    def validate_screen_by_text(self, region_name, expected_texts, partial_match=True):
        """
        Check if specific text appears in a region
        Used to confirm you're on the right screen
        
        Args:
            region_name: Region to check
            expected_texts: List of text strings to look for (e.g., ["PLAY", "SHOP"])
            partial_match: If True, checks if any expected text is in captured text
        
        Returns:
            Boolean - True if expected text found
        """
        img = self.capture_region(region_name)
        if not img:
            return False
        
        # Preprocess for OCR
        processed_img = self.preprocess_for_ocr(img, for_numbers=False)
        
        # Perform OCR
        text = pytesseract.image_to_string(processed_img).upper()
        
        # Check for expected text
        for expected in expected_texts:
            expected_upper = expected.upper()
            if partial_match:
                if expected_upper in text:
                    return True
            else:
                if expected_upper == text.strip():
                    return True
        
        return False
    
    def is_on_main_menu(self, validation_method="auto", debug=False):
        """
        Detect if the game is on the main menu screen
        Requires rank, deck name, AND menu text to all be present (v2.0)
        
        Args:
            validation_method: "auto", "strict", "text", "pixel", or "any"
                - "auto"/"strict": Requires all three elements (rank + deck + menu text)
                - "text": Look for menu text only
                - "pixel": Check pixel colors only
                - "any": Accept any validation (less strict)
            debug: Save debug images
        
        Returns:
            Boolean - True if on main menu
        """
        validations = []
        # Kept for the monitor's timeout log: what each check read this poll.
        # A check skipped after an earlier one failed is left out.
        self.last_menu_checks = checks = {}
        # Strict mode needs all three, so stop OCR-ing once one fails: the
        # menu waits poll for minutes and each check is a Tesseract run.
        short_circuit = validation_method in ("auto", "strict") and not debug

        # Method 1: Check for menu text (if menu_text region defined)
        menu_found = False
        if "menu_text" in self.regions:
            menu_found = self.validate_screen_by_text(
                "menu_text",
                ["PLAY", "SHOP", "CARDS", "BATTLE PASS", "DECK", "RANKED"]
            )
            checks["menu_text"] = menu_found
            if menu_found:
                # The nav words are on every menu screen: HOME must be the lit tab.
                home = home_tab_active(self.capture_region("menu_text"))
                checks["home_tab"] = home
                if home is False:
                    menu_found = False
            validations.append(("menu_text", menu_found))
            if debug:
                print(f"  Menu text validation: {menu_found} (home tab: {checks.get('home_tab')})")
        if short_circuit and not menu_found:
            return False

        # Method 2: Check if rank is visible and valid
        rank = self.extract_rank(debug=debug)
        rank_valid = rank is not None and 0 < rank < 99999
        validations.append(("rank", rank_valid))
        checks["rank"] = rank
        if debug:
            print(f"  Rank validation: {rank_valid} (rank={rank})")
        if short_circuit and not rank_valid:
            return False

        # Method 3: Check if deck name is visible (NEW in v2.0)
        deck_found = False
        if "my_deck_name" in self.regions:
            # Use silent mode to avoid spam during waiting periods
            deck_text = self.read_deck_name(debug=debug)
            # Deck name should have at least 3 characters
            deck_found = deck_text is not None and len(deck_text.strip()) >= 3
            validations.append(("deck_name", deck_found))
            checks["deck_name"] = deck_text
            if debug:
                print(f"  Deck name validation: {deck_found} (deck={deck_text})")

        # Decide based on validation method
        if validation_method == "any":
            return any(result for _, result in validations)
        elif validation_method == "auto" or validation_method == "strict":
            # Home confirmed by its lit tab: the rank is enough (the deck
            # name is read when it can be; a miss used to drop the post-battle
            # rank, 24 Nov 2026). Without that confirmation, all three.
            if checks.get("home_tab") is True:
                return rank_valid and menu_found
            return rank_valid and menu_found and deck_found
        else:
            # Check specific method
            for method, result in validations:
                if method == validation_method:
                    return result
            return False
    
    def preprocess_for_ocr(self, image, for_numbers=True):
        """
        Preprocess image for better OCR accuracy
        
        Args:
            image: PIL Image
            for_numbers: If True, optimize for number recognition
            
        Returns:
            Preprocessed PIL Image
        """
        try:
            # Convert to OpenCV format
            img_array = np.array(image)
            if img_array.size == 0:
                return image
            
            img_cv = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
            
            # Convert to grayscale
            gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
        except Exception:
            # If preprocessing fails, return original image
            return image
        
        # Apply thresholding to get black text on white background
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        # Denoise
        denoised = cv2.fastNlMeansDenoising(thresh)
        
        # Resize for better OCR (make text larger)
        scale_factor = 2
        resized = cv2.resize(denoised, None, fx=scale_factor, fy=scale_factor, 
                            interpolation=cv2.INTER_CUBIC)
        
        # Convert back to PIL
        return Image.fromarray(resized)
    
    @staticmethod
    def preprocess_rank(image):
        """Isolate the rank digits (white on the dark rank banner).

        Keeps bright pixels only, then keeps connected shapes at least half
        as tall as the tallest one (the digits share one height), which drops
        specks, the banner's edge highlights and the league badge rim that
        Otsu thresholding let through ("1446" read as "61446"). The digits
        are cropped and scaled to a fixed ~48 px height, so the result is the
        same at any window size.
        """
        gray = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
        mask = (gray >= 170).astype(np.uint8)
        count, _labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        if count <= 1:
            return None
        heights = stats[1:, cv2.CC_STAT_HEIGHT]
        tallest = heights.max()
        if tallest < 6:
            return None
        keep = np.zeros_like(mask)
        for i in range(1, count):
            x, y, w, h, area = stats[i]
            if h >= 0.5 * tallest and w <= 1.5 * tallest and area >= 4:
                keep[_labels == i] = 1
        ys, xs = np.nonzero(keep)
        if len(xs) == 0:
            return None
        # Upscale the GRAYSCALE digits (not the binary mask) so small windows
        # keep the digit shapes, then threshold. Non-digit pixels are blanked.
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        digits = np.where(cv2.dilate(keep, np.ones((3, 3), np.uint8))[y0:y1, x0:x1] > 0,
                          gray[y0:y1, x0:x1], 0).astype(np.uint8)
        scale = 48.0 / digits.shape[0]
        digits = cv2.resize(digits, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        crop = np.where(digits >= 150, 0, 255).astype(np.uint8)   # black digits on white
        crop = cv2.copyMakeBorder(crop, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255)
        return Image.fromarray(crop)

    def extract_rank(self, region_name="rank", debug=False):
        """
        Extract rank number from screen
        
        Args:
            region_name: Name of the region to scan
            debug: If True, save debug images
            
        Returns:
            Integer rank number or None if not detected
        """
        # Capture the region. Padded vertically by 35% of its height each
        # side: in Master league the points number sits higher than the Elo
        # number of the lower leagues, and the calibrated box clipped the
        # digit tops. Relative to the region, so resolution-independent.
        img = self.capture_region(region_name, pad_y=RANK_PAD_Y)
        if img is None:
            return None

        # Preprocess for OCR (digit isolation; generic fallback)
        processed_img = self.preprocess_rank(img) or self.preprocess_for_ocr(img, for_numbers=True)

        # Save debug image if requested
        if debug:
            debug_path = os.path.join(BASE_DIR, f"debug_{region_name}.png")
            processed_img.save(debug_path)
            print(f"Debug image saved to: {debug_path}")

        # Configure Tesseract for number-only recognition
        custom_config = r'--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789'
        
        # Perform OCR
        text = pytesseract.image_to_string(processed_img, config=custom_config)
        
        # Clean and parse the result
        rank_str = ''.join(filter(str.isdigit, text.strip()))
        
        if rank_str:
            try:
                rank = int(rank_str)
                if debug:
                    print(f"Detected Rank: {rank}")
                return rank
            except ValueError:
                if debug:
                    print(f"Could not parse rank from: {text}")
                return None
        else:
            if debug:
                print(f"No rank detected. OCR output: '{text}'")
            return None
    
    def extract_rank_safe(self, validate_screen=True, debug=False):
        """
        Extract rank with screen validation to prevent false positives
        Only returns rank if we're confirmed to be on main menu
        
        Args:
            validate_screen: If True, validates we're on main menu first
            debug: Save debug images
        
        Returns:
            Integer rank or None
        """
        if validate_screen:
            if not self.is_on_main_menu(validation_method="auto", debug=debug):
                if debug:
                    print("Not on main menu - skipping rank detection")
                return None
        
        return self.extract_rank(debug=debug)
    
    def read_deck_name(self, debug=False):
        """The deck name on the main menu, or None (see read_deck_name_image)."""
        img = self.capture_region("my_deck_name", pad_y=DECK_PAD_Y, pad_x=DECK_PAD_X)
        if img is None:
            return None
        if debug:
            img.save(os.path.join(BASE_DIR, "debug_my_deck_name.png"))
        text, conf = read_deck_name_image(img)
        self.last_deck_conf = conf
        try:
            import ocr_debug
            box = self.get_absolute_region("my_deck_name")
            if box:
                ocr_debug.report("my_deck_name", box, hit=bool(text),
                                 text=f"{text} ({conf:.0f})" if text else f"(nothing read, {conf:.0f})")
        except Exception:
            pass
        return text

    def extract_text(self, region_name, debug=False, silent=False):
        """
        Extract any text from a screen region
        
        Args:
            region_name: Name of the region to scan
            debug: If True, save debug images
            silent: If True, suppress "No text detected" messages
            
        Returns:
            String of detected text or None
        """
        # Capture the region
        img = self.capture_region(region_name)
        if img is None:
            return None
        
        # Preprocess for OCR
        processed_img = self.preprocess_for_ocr(img, for_numbers=False)
        
        # Save debug image if requested
        if debug:
            debug_path = os.path.join(BASE_DIR, f"debug_{region_name}.png")
            processed_img.save(debug_path)
            print(f"Debug image saved to: {debug_path}")
        
        # Perform OCR
        text = pytesseract.image_to_string(processed_img)
        
        # Clean the result
        text = text.strip()
        try:
            import ocr_debug
            box = self.get_absolute_region(region_name)
            if box:
                ocr_debug.report(region_name, box, hit=bool(text), text=text or "(nothing read)")
        except Exception:
            pass
        
        if text:
            if not silent:
                print(f"Detected Text: {text}")
            return text
        else:
            if not silent:
                print("No text detected")
            return None


# ── deck name (main menu) ────────────────────────────────────────────────
# The deck name is ~14 px grey text on a light dotted panel at 1920x1080.
# Read a box wider and taller than the calibrated one (long names ran past
# it, descenders were cut), scaled so the text is the same size at any
# window size, the dot pattern blurred away, as ONE line of text (psm 7);
# a few image variants are read and the most confident one wins.
DECK_PAD_X = 0.35   # each side, as a share of the region's width
DECK_PAD_Y = 0.30   # above and below, as a share of its height
DECK_TEXT_PX = 34   # text height Tesseract reads best
# Real names read at 90+; other screens caught in the box (a card, the
# battle board) come back as two-letter junk at 25-45.
DECK_MIN_CONF = 60


def _side_blobs(binary):
    """Mask of the dark (0) shapes in a black-on-white image that touch its
    left or right edge, grown a little to take their anti-aliased rims."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats((binary == 0).astype(np.uint8), connectivity=8)
    w = binary.shape[1]
    mask = np.zeros(binary.shape, dtype=bool)
    for i in range(1, count):
        x, _, bw, _, _ = stats[i]
        if x == 0 or x + bw >= w:
            mask |= labels == i
    if mask.any():
        mask = cv2.dilate(mask.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    return mask


def _deck_name_variants(gray):
    h = gray.shape[0]
    # First guess: the text is about 55 % of the padded box's height. Then
    # measure it (the box's share of the panel differs by layout: on 25 Nov
    # 2026 the name was ~35 %, read too small to be trusted) and scale again.
    scale = max(1.5, min(10.0, DECK_TEXT_PX / max(1.0, 0.55 * h)))
    measured = _text_rows(gray, scale)
    if measured:
        better = max(1.5, min(10.0, DECK_TEXT_PX / max(1.0, measured / scale)))
        if abs(better - scale) / scale > 0.15:
            scale = better
    yield from _variants_at(gray, scale)
    # Thin text often reads better a little larger: a second set of votes.
    yield from _variants_at(gray, min(10.0, scale * 1.3))


def _text_rows(gray, scale):
    """Height (scaled px) of the dark text in the middle of the box, or None."""
    fixed = list(_variants_at(gray, scale))[1][14:-14, 14:-14]   # the fixed-margin variant, border off
    w = fixed.shape[1]
    centre = fixed[:, w // 3: w - w // 3]     # the name is centred; the panel's rim isn't there
    count, labels, stats, _ = cv2.connectedComponentsWithStats((centre == 0).astype(np.uint8), connectivity=8)
    keep = np.zeros(centre.shape, dtype=bool)
    for i in range(1, count):   # glyph-sized shapes only: not specks, not bars spanning the box
        _, _, bw, bh, area = stats[i]
        if area >= 6 and bh < 0.9 * centre.shape[0] and bw < 0.6 * centre.shape[1]:
            keep |= labels == i
    dark = keep.sum(axis=1)
    rows = np.nonzero(dark >= 2)[0]
    if len(rows) < 4:
        return None
    # The name is one band of rows; the panel's rim above it is another,
    # split from it by empty rows. Take the band with the most ink.
    bands, start = [], rows[0]
    for a, b in zip(rows, rows[1:]):
        if b - a > 2:
            bands.append((start, a))
            start = b
    bands.append((start, rows[-1]))
    top, bottom = max(bands, key=lambda band: dark[band[0]:band[1] + 1].sum())
    height = int(bottom - top + 1)
    return height if height >= 4 else None


def _variants_at(gray, scale):
    big = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    if np.median(big) < 128:          # light text on a dark panel: flip it
        big = 255 - big
    soft = cv2.GaussianBlur(big, (0, 0), max(0.8, scale * 0.45))   # melts the dots
    otsu = cv2.threshold(soft, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    # Text darker than the panel by a margin: the dots never are.
    panel = float(np.percentile(soft, 75))
    fixed = np.where(soft < panel - 45, 0, 255).astype(np.uint8)
    # The padded box reaches past the panel: its red edges and the dark
    # background beside it turn into big black blocks at the sides, and
    # Tesseract then reads the line as junk (25 Nov 2026: "Drill 3" missed on
    # every menu). Dark shapes touching the left or right side are never the
    # centred name: paint them out.
    edges = _side_blobs(otsu) | _side_blobs(fixed)
    otsu, fixed, soft = (np.where(edges, 255, img).astype(np.uint8) for img in (otsu, fixed, soft))
    for img in (otsu, fixed, soft):
        yield cv2.copyMakeBorder(img, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)


def _read_line(img):
    """(text, mean confidence) of one text line, specks dropped."""
    data = pytesseract.image_to_data(img, config="--oem 1 --psm 7", output_type=pytesseract.Output.DICT)
    words = []
    for text, conf, left, width, height in zip(data["text"], data["conf"], data["left"],
                                               data["width"], data["height"]):
        text = (text or "").strip()
        try:
            conf = float(conf)
        except (TypeError, ValueError):
            conf = -1.0
        if text and conf >= 0:
            words.append((text, conf, height, left, left + width))
    if not words:
        return "", -1.0
    tallest = max(w[2] for w in words)
    words = [w for w in words if w[2] >= 0.45 * tallest and (w[1] >= 30 or len(w[0]) > 1)]
    if not words:
        return "", -1.0
    # The name is centred in the box; the wider capture can catch other text
    # on the same row. Keep the run of words around the centre (a gap wider
    # than ~2.5 letter heights starts another piece of text).
    words.sort(key=lambda w: w[3])
    centre = img.shape[1] / 2.0
    groups, current = [], [words[0]]
    for w in words[1:]:
        if w[3] - current[-1][4] > 2.5 * tallest:
            groups.append(current)
            current = [w]
        else:
            current.append(w)
    groups.append(current)
    words = min(groups, key=lambda g: 0 if g[0][3] <= centre <= g[-1][4]
                else min(abs(g[0][3] - centre), abs(g[-1][4] - centre)))
    text = " ".join(w[0] for w in words)
    text = text.strip(" .,:;'\"|_-~`!*")
    return text, sum(w[1] for w in words) / len(words)


SPACE_GAP_OF_KNOWN = 0.85   # a missed space is at least this share of the narrowest space read


def _respace(img, text):
    """Put back spaces Tesseract dropped. It judges spaces over the letters'
    full height, where a descender curling left fills the gap: "mind her
    jack" came back "mind herjack" (29 Nov 2026), the j's tail under the r.
    Measured between the x-height line and the baseline instead (no tails,
    no dots), a space is plain to see. Only adds spaces, never removes."""
    if len(np.unique(img)) > 2:   # the soft grey variant: black and white first
        img = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    try:
        boxes = pytesseract.image_to_boxes(img, config="--oem 1 --psm 7")
    except Exception:
        return text
    h = img.shape[0]
    chars = []
    for line in boxes.splitlines():
        parts = line.split(" ")
        if len(parts) >= 5 and parts[0]:
            x1, y1, x2, y2 = (int(v) for v in parts[1:5])
            chars.append((parts[0], x1, h - y2, x2, h - y1))   # char, left, top, right, bottom
    # The line reader may have dropped specks or other text on the row: find
    # the name as one run of the boxes.
    start = "".join(c[0] for c in chars).find(text.replace(" ", ""))
    if start < 0 or len(text.replace(" ", "")) < 3:
        return text   # the boxes don't line up with the text: leave it
    chars = chars[start:start + len(text.replace(" ", ""))]
    # (Tesseract's LSTM boxes are loose - they overlap their neighbours - so
    # they only say roughly where each letter is; the gaps come from the
    # image's own blank columns.)
    descenders = set("gjpqy,;")
    baseline = int(np.median([c[4] for c in chars if c[0] not in descenders] or [c[4] for c in chars]))
    top = int(min(c[2] for c in chars))
    if baseline - top < 6:
        return text
    # Down to just above the baseline: no tails (the j), while the arches of
    # n, m, h still close their counters, so only real gaps show up blank.
    ink = (img[top:max(top + 1, baseline - 1)] < 128).any(axis=0)
    cols = np.nonzero(ink)[0]
    if not len(cols):
        return text
    runs, x = [], int(cols[0])   # blank runs between the first and last ink: (start, end)
    while x <= cols[-1]:
        if not ink[x]:
            end = x
            while end + 1 <= cols[-1] and not ink[end + 1]:
                end += 1
            runs.append((x, end))
            x = end + 1
        else:
            x += 1
    centres = [(c[1] + c[3]) / 2.0 for c in chars]

    def gap(i):   # widest blank run between letters i and i+1
        widths = [e - s + 1 for s, e in runs if centres[i] < (s + e) / 2.0 < centres[i + 1]]
        return max(widths) if widths else 0

    pairs, spaced, n = [], set(), 0   # spaced: pairs that already have a space in the text
    for ch in text:
        if ch == " ":
            spaced.add(n - 1)
        else:
            n += 1
    pairs = [gap(i) for i in range(len(chars) - 1)]
    inner = [g for i, g in enumerate(pairs) if i not in spaced]
    known = [g for i, g in enumerate(pairs) if i in spaced]
    if not inner:
        return text
    usual = float(np.median(inner))
    # As wide as the spaces already found (a missed one measured the same,
    # 13 px to 13; letters that merely sit apart, like "i l", ~0.65 of one),
    # else three letter gaps.
    if known:
        need = max(SPACE_GAP_OF_KNOWN * min(known), 2.0 * usual, 3.0)
    else:
        need = max(3.0 * usual, 6.0)
    out, at = [], 0
    for ch in text:
        if ch != " ":
            if out and out[-1] != " " and at > 0 and (at - 1) not in spaced and pairs[at - 1] >= need:
                out.append(" ")
            at += 1
        out.append(ch)
    return "".join(out)


def _looks_like_name(text):
    """At least 3 letters/digits, and mostly letters/digits (junk is symbols)."""
    alnum = sum(ch.isalnum() for ch in text)
    return alnum >= 3 and alnum >= 0.7 * len(text.replace(" ", ""))


def home_tab_active(image):
    """Is HOME the highlighted tab in the menu_text crop (the nav bar's
    left end)? True / False, or None when the crop has no highlight at all.

    The nav bar (HOME, DECKS, PROFILE, SHOP, BATTLE PASS…) is on every menu
    screen, so its words alone don't say which one is up: on 24 Nov 2026 the
    Decks screen passed as the main menu and a card's text was read as rank 1.
    The current tab is yellow and underlined; HOME is the first tab, so on
    Home the yellow sits in the crop's left part, on Decks to its right."""
    try:
        a = np.asarray(image.convert("RGB")).astype(np.int16)
    except Exception:
        return None
    if a.ndim != 3 or a.shape[0] < 4 or a.shape[1] < 20:
        return None
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    yellow = (r > 170) & (g > 160) & (b < 120) & ((r - b) > 80)
    yellow[yellow.mean(axis=1) > 0.6] = False   # the gold line under the nav bar runs the full width
    if yellow.mean() < 0.004:
        return None
    xs = np.nonzero(yellow)[1]
    return bool(xs.mean() / a.shape[1] < HOME_TAB_MAX_X)


HOME_TAB_MAX_X = 0.55   # Home: yellow centred ~0.36 across the crop; Decks: ~0.77


def read_deck_name_image(image):
    """(deck name, confidence 0-100) from a capture of the deck-name box."""
    try:
        gray = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    except Exception:
        return None, -1.0
    # Every pass votes for what it read, weighted by its confidence: thin
    # text can give one confident misread ("Dritt" 78) next to several
    # agreeing right reads ("Drill 3" 65, 86, 88), and the agreement wins.
    votes, best_conf, best_img = {}, {}, {}
    variants = list(_deck_name_variants(gray))   # cheap; the reads are the slow part
    for variant in variants:
        try:
            text, conf = _read_line(variant)
        except Exception:
            continue
        if not _looks_like_name(text):
            continue
        if conf >= 88 and not votes:   # the first pass is sure: the others won't do better
            return _respace_agreed(text, [variant] + [v for v in variants if v is not variant]), conf
        votes[text] = votes.get(text, 0.0) + max(conf, 0.0)
        if conf > best_conf.get(text, -1.0):
            best_conf[text], best_img[text] = conf, variant
    if not votes:
        return None, -1.0
    text = max(votes, key=votes.get)
    conf = best_conf[text]
    if conf < DECK_MIN_CONF:
        return None, conf
    return _respace_agreed(text, [best_img[text]] + [v for v in variants if v is not best_img[text]]), conf


def _respace_agreed(text, images, tries=4):
    """_respace, trusted once two of the image variants put the same space back."""
    seen = []
    for img in images[:tries]:
        fixed = _respace(img, text)
        if fixed != text:
            if fixed in seen:
                return fixed
            seen.append(fixed)
    return text


def read_rank_confirmed(detector, last_accepted=None, reads=2, delay=1.0, big_jump=100, debug=False):
    """Read the rank several times and only accept a stable, plausible value.

    OCR occasionally drops or adds a digit (e.g. 151 -> 3, 260 -> 2600). A
    value is accepted when `reads` consecutive reads agree; a jump of more
    than `big_jump` from the last accepted rank needs one extra agreeing read.
    Returns the rank or None.
    """
    import time as _time
    values = []
    needed = reads
    for _ in range(reads + 2):
        value = detector.extract_rank(debug=debug)
        if value is not None and 0 < value < 5000:
            values.append(value)
        if last_accepted is not None and values and abs(values[-1] - last_accepted) > big_jump:
            needed = reads + 1
        if len(values) >= needed and len(set(values[-needed:])) == 1:
            return values[-1]
        _time.sleep(delay)
    return None


def snap_deck_name(raw_name, known_names, cutoff=0.82):
    """Map an OCR'd deck name onto an already-known deck name when close.

    OCR turns "Dragapult" into "Oragaputt" now and then, which used to create
    a brand-new deck in the stats. Returns the best known name with a
    similarity >= cutoff, otherwise the cleaned raw name.
    """
    import difflib
    cleaned = " ".join((raw_name or "").split())
    if not cleaned:
        return None
    known = [k for k in (known_names or []) if k]
    if cleaned in known:
        return cleaned
    # Only the spaces differ: OCR drops spaces, it doesn't invent them, so
    # the spelling with more of them is the real one ("mind herjack" was
    # saved before the space fix; "mind her jack" read now is right).
    bare = cleaned.replace(" ", "").casefold()
    same = [k for k in known if k.replace(" ", "").casefold() == bare]
    if same:
        return max(same + [cleaned], key=lambda k: k.count(" "))
    lower_map = {k.casefold(): k for k in known}
    matches = difflib.get_close_matches(cleaned.casefold(), list(lower_map.keys()), n=1, cutoff=cutoff)
    return lower_map[matches[0]] if matches else cleaned


def test_rank_detection():
    """Test function to verify rank detection is working"""
    print("Testing Rank Detection...")
    print("=" * 50)
    
    detector = RankDetector()
    
    # Check if regions are configured
    if not detector.regions:
        print("ERROR: No regions configured!")
        print("Please run SetupRegions.py first to define screen regions.")
        return
    
    print(f"Loaded regions: {list(detector.regions.keys())}")
    print()
    
    # Try to detect rank
    print("Attempting to detect rank (with debug images)...")
    rank = detector.extract_rank(debug=True)
    
    if rank:
        print(f"\n✓ SUCCESS: Detected rank = {rank}")
    else:
        print("\n✗ FAILED: Could not detect rank")
        print("Check debug_rank.png to see what was captured")
    
    print("=" * 50)


if __name__ == "__main__":
    test_rank_detection()
