# Render contract

The render package is the only thing a renderer needs. Its shape is defined in code, not here, so there is one source of truth:

- `apps/api/app/timeline_engine/timeline.py` builds `timeline.json`.
- `apps/api/app/render_engine/package.py` writes and validates the whole folder (`validate_package`).
- `apps/web/src/types/render.ts` mirrors the timeline for the UI. Change them together.

Layout and rules: `docs/render-engine.md`. To check a package by hand:

```bash
cd apps/api
python -m app.render_engine.cli PACKAGE_DIR OUT_DIR --validate-only
```
