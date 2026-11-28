# services

The story engine lives in `apps/api/app/story_engine/` instead of `services/story-engine/`.
Python cannot import a package whose directory name contains a hyphen, and the engine must be
imported by the API. Move it here only if the API is restructured to load these as packages.

The voice engine (Phase 3) follows the same rule and lives in `apps/api/app/voice_engine/`, with its TTS
adapters in `apps/api/app/tts/` (next to `app/llm/`). `services/voice-engine/` stays an empty placeholder.

The visual engine (Phase 4) follows the same rule and lives in `apps/api/app/visual_engine/`. `services/visual-engine/` stays an empty placeholder.

The timeline engine and the renderer (Phase 5) follow the same rule: `apps/api/app/timeline_engine/` and `apps/api/app/render_engine/`.
`services/timeline-engine/` stays an empty placeholder. The renderer runs without the web app:
`python -m app.render_engine.cli PACKAGE_DIR OUT_DIR`. `render/ffmpeg/` and `render/remotion/` stay empty: the FFmpeg renderer
is code in `render_engine/` (see `docs/render-engine.md` for why Remotion was not used in Phase 5).
