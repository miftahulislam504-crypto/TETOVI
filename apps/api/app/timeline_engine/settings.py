"""Per-project choices for the finished video: subtitles, music, ambient sound and character movement.

Quality (resolution and frame rate) is not here. It is chosen for each render, because the
same project is rendered small to check it and large to keep.
"""
from typing import Optional

SUBTITLE_MODES = ("off", "burned", "soft", "both")
MUSIC_MODES = ("off", "generated", "file")
# full = rigged movement, blinking and a mouth that follows the voice; basic = the Phase 5 breathing only
CHARACTER_MOTION_MODES = ("full", "basic")

DEFAULT_SETTINGS = {
    "subtitles": "burned",  # burned = drawn into the picture, soft = a track a player can switch off
    "music": "generated",   # generated = a quiet pad per scene mood; file = a track from assets/music
    "music_file": None,
    "music_volume": 0.5,    # 0 to 1
    "ambience": True,       # rain, water, wind and similar, chosen from the scene
    "ambience_volume": 0.5,
    "character_motion": "full",  # how much the drawn characters move (see CHARACTER_MOTION_MODES)
}


class SettingsError(ValueError):
    """A render setting is not acceptable (HTTP 422)."""


def _volume(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SettingsError(f"{name} must be a number from 0 to 1.")
    if not 0.0 <= float(value) <= 1.0:
        raise SettingsError(f"{name} must be from 0 to 1.")
    return round(float(value), 3)


def clean_settings(raw: Optional[dict]) -> dict:
    """Defaults for anything missing; an unknown key or a bad value is an error."""
    raw = dict(raw or {})
    unknown = sorted(set(raw) - set(DEFAULT_SETTINGS))
    if unknown:
        raise SettingsError(f"Unknown setting: {', '.join(unknown)}.")
    settings = {**DEFAULT_SETTINGS, **raw}
    if settings["subtitles"] not in SUBTITLE_MODES:
        raise SettingsError(f"subtitles must be one of: {', '.join(SUBTITLE_MODES)}.")
    if settings["music"] not in MUSIC_MODES:
        raise SettingsError(f"music must be one of: {', '.join(MUSIC_MODES)}.")
    if settings["character_motion"] not in CHARACTER_MOTION_MODES:
        raise SettingsError(f"character_motion must be one of: {', '.join(CHARACTER_MOTION_MODES)}.")
    music_file = settings["music_file"]
    if music_file is not None and (not isinstance(music_file, str) or not music_file.strip()
                                   or "/" in music_file or "\\" in music_file or music_file.startswith(".")):
        raise SettingsError("music_file must be the name of a file in assets/music.")
    settings["music_file"] = music_file.strip() if isinstance(music_file, str) else None
    if settings["music"] == "file" and not settings["music_file"]:
        raise SettingsError("Choose a music file, or set music to 'generated' or 'off'.")
    if not isinstance(settings["ambience"], bool):
        raise SettingsError("ambience must be true or false.")
    settings["music_volume"] = _volume(settings["music_volume"], "music_volume")
    settings["ambience_volume"] = _volume(settings["ambience_volume"], "ambience_volume")
    return settings


# Synthesized sounds are levelled to -24 dBFS (pads) and -30 dBFS (ambient) before these gains;
# spoken narration averages about -20 dBFS. At the default volume of 0.5 the music sits about
# 17 dB under the voice and is pulled down a further ~8 dB while someone speaks.
def music_gain_db(volume: float) -> float:
    return -22.0 + 18.0 * volume


def ambience_gain_db(volume: float) -> float:
    return -24.0 + 18.0 * volume
