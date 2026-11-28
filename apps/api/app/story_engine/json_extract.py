"""Pull a JSON value out of raw LLM text (plain JSON, fenced JSON, or JSON inside prose)."""
import json
import re

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_MAX_SCAN_ATTEMPTS = 50


class JSONExtractError(ValueError):
    pass


def extract_json(text):
    if not isinstance(text, str) or not text.strip():
        raise JSONExtractError("The model returned an empty response.")

    candidates = [text.strip()] + [m.group(1).strip() for m in _FENCE.finditer(text)]
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue

    decoder = json.JSONDecoder()
    attempts = 0
    for index, char in enumerate(text):
        if char != "{":
            continue
        attempts += 1
        if attempts > _MAX_SCAN_ATTEMPTS:
            break
        try:
            value, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        return value
    raise JSONExtractError("No valid JSON object was found in the model response.")
