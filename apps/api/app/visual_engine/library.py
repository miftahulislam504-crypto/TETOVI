"""The built-in asset catalog and the rules that choose assets for a scene.

Every asset is drawn by code (see backgrounds.py, props.py, characters.py), so the
library needs no image files and works offline.
"""
import re
from typing import Dict, List, Optional, Tuple

from app.visual_engine.poses import POSES  # the poses a character can be drawn in (poses.py)

BACKGROUNDS: Dict[str, str] = {
    "field": "Open field",
    "village": "Village",
    "forest": "Forest",
    "river": "River bank",
    "sea": "Sea shore",
    "mountain": "Mountains",
    "city_street": "City street",
    "interior_room": "Room",
    "desert": "Desert",
    "road": "Country road",
    # Phase 11 (places.py)
    "bedroom": "Bedroom", "bedroom_window": "Bedroom, by the window", "study_room": "Study room",
    "living_room": "Living room", "classroom": "Classroom", "library": "Library", "office": "Office",
    "stage": "Stage", "tea_stall": "Tea stall", "rooftop": "Rooftop", "campus_gate": "Campus gate",
    "university_campus": "University campus", "city_skyline_night": "City skyline", "park": "Park",
}
DEFAULT_BACKGROUND = "field"
PLACEHOLDER_BACKGROUND = "unresolved"  # drawn when the story's place has no picture yet (not in the picker)

PROPS: Dict[str, str] = {
    "tree": "Tree",
    "hut": "Hut",
    "lantern": "Lantern",
    "lamp_post": "Lamp post",
    "boat": "Boat",
    "rock": "Rock",
    "fence": "Fence",
    "table": "Table",
    "campfire": "Campfire",
    "flowers": "Flowers",
    # Phase 11 (props_more.py)
    "desk": "Desk", "chair": "Chair", "laptop": "Laptop", "book": "Book", "notebook": "Notebook", "pen": "Pen",
    "phone": "Phone", "tea_cup": "Tea cup", "bench": "Bench", "backpack": "Backpack", "suitcase": "Suitcase",
    "sofa": "Sofa", "certificate": "Certificate", "bus": "Bus", "rickshaw": "Rickshaw", "cng": "CNG auto",
    "signboard": "Signboard", "mirror": "Mirror", "wall_clock": "Wall clock", "lamp": "Lamp", "bed": "Bed",
    "window_frame": "Window", "bookshelf": "Bookshelf", "chalkboard": "Chalkboard", "curtain": "Curtain", "door": "Door",
}
MAX_AUTO_PROPS = 3  # for a storyboard with no director tags (the keyword path below)
MAX_PROPS = 5  # in one picture, whoever chose them

# The ten names of the Emotion enum, then the five faces the vocabulary adds (Phase 11). The scene's
# emotion stays one of the ten; a face may be any of the fifteen.
EXPRESSIONS = ("neutral", "happy", "sad", "angry", "fearful", "surprised", "tense", "calm",
               "hopeful", "determined", "pensive", "tired", "worried", "proud", "smile")
FACINGS = ("front", "left", "right")
WEATHER = ("none", "rain", "fog")

# Checked in this order. The location is matched first and the visual description only
# when the location says nothing, so "river bank" is a river even if the description
# mentions a village.
_BACKGROUND_WORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("interior_room", ("room", "kitchen", "bedroom", "hall", "classroom", "school", "inside",
                       "indoor", "interior", "office", "hospital", "cabin", "attic", "ঘরের ভিতর",
                       "ঘর", "রান্নাঘর", "ক্লাস", "স্কুল")),
    ("river", ("river", "lake", "pond", "canal", "stream", "bank", "flood", "ferry", "waterfall",
               "নদী", "নদীর", "পুকুর", "খাল", "হ্রদ", "ঘাট")),
    ("sea", ("sea", "beach", "ocean", "shore", "harbor", "harbour", "coast", "সমুদ্র", "সৈকত",
             "সাগর", "উপকূল")),
    ("mountain", ("mountain", "hill", "cliff", "valley", "peak", "পাহাড়", "পর্বত", "উপত্যকা")),
    ("forest", ("forest", "jungle", "wood", "grove", "orchard", "বন", "জঙ্গল", "অরণ্য", "বাগান")),
    ("desert", ("desert", "dune", "sand", "oasis", "মরুভূমি", "বালি")),
    ("city_street", ("city", "street", "market", "bazaar", "town", "alley", "square", "station",
                     "শহর", "বাজার", "গলি", "স্টেশন", "রাস্তা")),
    ("village", ("village", "courtyard", "hut", "yard", "farmhouse", "homestead", "গ্রাম", "উঠান",
                 "কুঁড়েঘর", "বাড়ি", "গ্রামের")),
    ("road", ("road", "path", "highway", "lane", "bridge", "trail", "পথ", "সড়ক", "সেতু")),
    ("field", ("field", "meadow", "farm", "paddy", "plain", "grass", "মাঠ", "ক্ষেত", "খেত",
               "ধানক্ষেত", "প্রান্তর")),
]

_PROP_WORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("boat", ("boat", "canoe", "ferry", "raft", "নৌকা", "ডিঙি")),
    ("campfire", ("campfire", "bonfire", "fire", "আগুন")),
    ("lantern", ("lantern", "torch", "candle", "হারিকেন", "লণ্ঠন", "মোমবাতি")),
    ("lamp_post", ("lamp post", "lamppost", "street lamp", "streetlight", "street light")),
    ("table", ("table", "desk", "টেবিল")),
    ("fence", ("fence", "gate", "বেড়া")),
    ("hut", ("hut", "cottage", "কুঁড়েঘর")),
    ("flowers", ("flower", "blossom", "ফুল")),
    ("rock", ("rock", "boulder", "stone", "পাথর")),
    ("tree", ("tree", "গাছ", "বটগাছ")),
]

# Words matched as whole words only, so that "sand" does not match "thousand".
_LATIN_WORD = re.compile(r"^[a-z ]+$")


def _contains(text: str, word: str) -> bool:
    if _LATIN_WORD.match(word):
        return re.search(rf"\b{re.escape(word)}s?\b", text) is not None
    # Bengali has no word boundaries in the regex sense. Require that the word starts a
    # word, so that "বন" (forest) is not found inside "জীবন" (life).
    return re.search(rf"(?<![\u0980-\u09FF]){re.escape(word)}", text) is not None


def match_background(location: str, visual_description: str = "") -> Optional[str]:
    """The background the words point to, or None when they point to none (no default is made up)."""
    for text in ((location or "").lower(), (visual_description or "").lower()):
        if not text:
            continue
        for background_id, words in _BACKGROUND_WORDS:
            if any(_contains(text, word) for word in words):
                return background_id
    return None


def classify_background(location: str, visual_description: str = "") -> str:
    return match_background(location, visual_description) or DEFAULT_BACKGROUND


def detect_props(location: str, visual_description: str, background_id: str) -> List[str]:
    """Props the scene text mentions, in the order they appear, at most MAX_AUTO_PROPS.

    A prop that the background already draws (a hut in a village) is skipped.
    """
    text = f"{location or ''} {visual_description or ''}".lower()
    found: List[Tuple[int, str]] = []
    for prop_id, words in _PROP_WORDS:
        positions = [text.find(w) for w in words if _contains(text, w) and text.find(w) >= 0]
        if positions:
            found.append((min(positions), prop_id))
    redundant = {"village": {"hut"}, "forest": {"tree"}, "city_street": {"lamp_post"}}.get(background_id, set())
    ordered = [prop_id for _, prop_id in sorted(found) if prop_id not in redundant]
    return ordered[:MAX_AUTO_PROPS]


_RAIN_WORDS = ("rain", "storm", "downpour", "monsoon", "বৃষ্টি", "ঝড়", "বর্ষা")
_FOG_WORDS = ("fog", "mist", "haze", "কুয়াশা")


def detect_weather(location: str, visual_description: str, mood: str = "") -> str:
    text = f"{location or ''} {visual_description or ''} {mood or ''}".lower()
    if any(_contains(text, w) for w in _RAIN_WORDS):
        return "rain"
    if any(_contains(text, w) for w in _FOG_WORDS):
        return "fog"
    return "none"


def catalog() -> dict:
    """What the user can pick from, for the editor."""
    options = lambda table: [{"id": key, "label": label} for key, label in table.items()]
    return {
        "backgrounds": options(BACKGROUNDS),
        "props": options(PROPS),
        "expressions": list(EXPRESSIONS),
        "poses": list(POSES),
        "facings": list(FACINGS),
        "weather": list(WEATHER),
    }
