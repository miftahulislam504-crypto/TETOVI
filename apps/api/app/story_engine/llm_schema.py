"""Schema shown to the LLM.

Validation stays lenient (fields with defaults are optional), but the schema sent to the
model marks every property as required so constrained decoding cannot skip fields such as
camera, characters_present or the Character Bible details.
"""
import copy


def require_all_properties(schema: dict) -> dict:
    result = copy.deepcopy(schema)

    def walk(node) -> None:
        if isinstance(node, dict):
            properties = node.get("properties")
            if isinstance(properties, dict):
                node["required"] = list(properties)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(result)
    return result
