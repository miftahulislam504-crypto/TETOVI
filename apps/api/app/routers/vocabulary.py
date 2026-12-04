"""The closed vocabulary the story engine tags scenes with, for the pickers in the editor."""
from typing import Dict, List

from fastapi import APIRouter, HTTPException

from app.story_engine.vocab import KINDS, VocabularyError, load_vocabulary

router = APIRouter(tags=["vocabulary"])


@router.get("/vocabulary")
def vocabulary() -> Dict[str, List[dict]]:
    """For every kind (locations, props, poses, ...): the allowed ids with an English label."""
    try:
        vocab = load_vocabulary()
    except VocabularyError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return {kind: [{"id": e.id, "label": e.label_en} for e in vocab.entries(kind)] for kind in KINDS}
