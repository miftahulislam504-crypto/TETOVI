"""Which ambient sounds and which music mood a scene gets.

Plain rules on the scene's composition, so the result is the same every time and the user
can see why a sound was chosen.
"""
from typing import List

# Every id here is synthesized by render_engine/synth.py.
AMBIENCE_LABELS = {
    "rain": "Rain", "water": "Flowing water", "waves": "Waves", "wind": "Wind", "wind_soft": "Light breeze",
    "city": "City murmur", "room": "Room tone", "crickets": "Crickets",
}

_BY_BACKGROUND = {
    "river": ["water"], "sea": ["waves"], "forest": ["wind_soft"], "mountain": ["wind"], "desert": ["wind"],
    "field": ["wind_soft"], "village": ["wind_soft"], "road": ["wind_soft"], "city_street": ["city"],
    "interior_room": ["room"],
}
_INDOOR = {"interior_room"}
_NO_NIGHT_INSECTS = {"interior_room", "city_street", "sea", "desert", "mountain"}

MOODS = ("neutral", "happy", "sad", "angry", "fearful", "surprised", "tense", "calm", "hopeful", "determined")


def ambience_for(composition: dict) -> List[str]:
    """Ambient sound ids for one scene, from its background, weather and time of day."""
    background = composition["background"]
    background_id = background.get("fallback_id") if background["id"] == "custom" else background["id"]
    ids = list(_BY_BACKGROUND.get(background_id, []))
    weather = composition.get("weather", "none")
    if weather == "rain":
        ids = [i for i in ids if i not in ("wind_soft", "room")] + ["rain"]
    elif weather == "fog":
        ids = [i for i in ids if i != "wind"] or ["wind_soft"]
    if composition.get("time_of_day") == "night" and background_id not in _NO_NIGHT_INSECTS and weather != "rain":
        ids.append("crickets")
    return list(dict.fromkeys(ids))


def mood_for(emotion: str) -> str:
    return emotion if emotion in MOODS else "neutral"
