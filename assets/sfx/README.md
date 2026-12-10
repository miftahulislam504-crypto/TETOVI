# Sound effects

CC0 / public-domain sound effects only, each with a licence record in `manifest.json`
(same rules as `assets/music/`: see `scripts/fetch_assets.py`). The audio files are not committed.
The effects named in a scene's `sfx` list are mixed into the video when "Sound effects" is switched on
(Phase 12.7). Each record says which sound the file is with `"sfx": "<id from assets/vocab/sfx.json>"`,
for example `"sfx": "door"`; `scripts/fetch_assets.py` copies that field from `assets/sources.json`.
A sound with no approved file is reported in the render warnings, never skipped quietly.
