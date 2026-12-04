# apps/video: the Remotion spike (Phase 9.8)

This folder is a **test**, not part of the app. It answers one question before Phases 11 to 13 are built: can Remotion
(React and SVG, drawn by Chrome) render our videos well and fast enough? The app still renders with FFmpeg
(`apps/api/app/render_engine/`, `.github/workflows/render-video.yml`). Nothing here is imported by the app.

## What the test video contains

A 1080x1920, 30 fps video of two scenes that alternate (day, night), each 5 seconds, joined by a fade or a slide:

- Bengali captions in Hind Siliguri (the font bundled in `assets/fonts/`): conjuncts, vowel signs, a Bengali digit, English words;
- SVG backgrounds (gradient sky, sun disc, house, night skyline) and a character made of SVG shapes that walks in, sways,
  blinks, swings its arms and moves its mouth while the narrator "speaks";
- narration and music: the music is ducked while the narrator speaks;
- a white flash at 2.000 s and a beep in the narration at 2.000 s, so the sound/picture sync can be **measured**;
- `--props='{"seconds":60}'` makes a one-minute version for the speed test.

The narration is a test tone, not a voice; the character is a few shapes, not the real asset kit (Phase 11).

## Run it

```bash
cd apps/video
npm ci
npm run prepare-assets          # copies the font, makes the test narration and music with FFmpeg
npm run studio                  # look at it in the browser (needs a desktop browser)
python3 scripts/run_measured.py out/render10.json -- npx remotion render src/index.ts Spike out/spike10.mp4
python3 scripts/measure_spike.py out/spike10.mp4 --seconds 10 --sync --render-report out/render10.json
```

On GitHub: Actions, **Remotion spike**, Run workflow. It does all of the above, plus the one-minute test and four still
images, and keeps everything as an artifact.

## Results

`results/sandbox/` holds the numbers measured while Phase 9 was built (see `Progress.md` for how to read them and what
they do not prove). Pictures: `docs/images/remotion-spike-*.png`.

## Licence

Remotion's free licence covers individuals and for-profit companies of up to three people, commercial use and automation
included. A larger team needs a company licence, and the licence is said to change a little in Remotion 5.0: read it
before upgrading (https://www.remotion.dev/docs/license).
