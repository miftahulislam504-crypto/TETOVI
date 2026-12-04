# Licenses of bundled assets

Every font, music track, sound effect and outside picture that is part of this repository is listed here, with
where it came from and under what terms. Nothing is added to the repository without a line in this file.
A test (`apps/api/tests/test_bundled_assets.py`) checks that each file listed here exists and has the SHA-256 written
here, and that no font file in `assets/fonts/` is missing from the list.

## Fonts

| File | Family | License | Licence text | Source | Retrieved | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| `fonts/HindSiliguri-Regular.ttf` | Hind Siliguri Regular 1.001, Indian Type Foundry | SIL Open Font License 1.1 | `fonts/OFL-HindSiliguri.txt` | https://github.com/google/fonts/tree/main/ofl/hindsiliguri | 2026-11-30 | `45071a7da902a74877f432722f525d00502d61aef71fca4cab3da8a23156c33d` |

Why this font: it covers every Bengali letter, conjunct and vowel sign the subtitles need, together with Latin letters,
Bengali digits, curly quotes, the em dash and the ellipsis (checked by `test_bundled_assets.py`). The renderer copies it
into every render package, so a machine with no Bengali font, such as a GitHub Actions runner, still draws Bengali
subtitles into the picture.

The SIL Open Font License allows the font to be used, embedded in a video and redistributed with this project. It does
not allow selling the font file on its own, and a modified font may not keep the name "Hind Siliguri". The copyright
notice must stay with the font file (it is in the licence text next to it).

## Music

None yet. Phase 12 adds CC0 tracks only, each with its licence page recorded in `assets/music/manifest.json`.

## Sound effects

None yet. Phase 12 adds CC0 sounds only, with the same record.

## Pictures

None from outside. The backgrounds, props and characters are drawn by this project's own code
(`apps/api/app/visual_engine/`) and need no licence.
