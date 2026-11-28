import unittest

from app.story_engine.llm_schema import require_all_properties


class RequireAllPropertiesTests(unittest.TestCase):
    def test_marks_every_property_required_including_nested_defs(self):
        schema = {
            "type": "object",
            "properties": {"a": {"type": "string"}, "b": {"$ref": "#/$defs/Item"}},
            "required": ["a"],
            "$defs": {"Item": {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "array", "items": {"$ref": "#/$defs/Item"}}}}},
        }
        result = require_all_properties(schema)
        self.assertEqual(result["required"], ["a", "b"])
        self.assertEqual(result["$defs"]["Item"]["required"], ["x", "y"])

    def test_does_not_modify_the_input(self):
        schema = {"type": "object", "properties": {"a": {"type": "string"}}}
        require_all_properties(schema)
        self.assertNotIn("required", schema)

    def test_leaves_schemas_without_properties_alone(self):
        schema = {"type": "array", "items": {"type": "string"}}
        self.assertEqual(require_all_properties(schema), schema)


if __name__ == "__main__":
    unittest.main()
