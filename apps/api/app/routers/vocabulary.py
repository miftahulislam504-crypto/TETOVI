"""The closed vocabulary the story engine tags scenes with, for the pickers in the editor."""
from typing import Dict, List

from fastapi import APIRouter, HTTPException

from app.story_engine.vocab import KINDS, VocabularyError, load_vocabulary
from app.visual_engine.registry import art_level

router = APIRouter(tags=["vocabulary"])


@router.get("/vocabulary")
def vocabulary() -> Dict[str, List[dict]]:
    """For every kind (locations, props, poses, ...): the allowed ids with an English label, and whether
    each has its own picture (`art`: exact), a close one (close) or none (none)."""
    try:
        vocab = load_vocabulary()
    except VocabularyError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return {kind: [{"id": e.id, "label": e.label_en, "art": art_level(kind, e.id)} for e in vocab.entries(kind)] for kind in KINDS}
