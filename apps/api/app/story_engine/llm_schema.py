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


def without_properties(schema: dict, *names: str) -> dict:
    """A copy of `schema` in which the properties called `names` are removed everywhere, including from `required`.
    The one-call analyzer uses it to keep the story engine v2's `direction` out of what it asks the model for."""
    result = copy.deepcopy(schema)

    def walk(node) -> None:
        if isinstance(node, dict):
            properties = node.get("properties")
            if isinstance(properties, dict):
                for name in names:
                    properties.pop(name, None)
                if isinstance(node.get("required"), list):
                    node["required"] = [r for r in node["required"] if r not in names]
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(result)
    return result
