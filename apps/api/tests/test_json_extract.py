import unittest

from app.story_engine.json_extract import JSONExtractError, extract_json


class ExtractJsonTests(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual(extract_json('{"a": 1}'), {"a": 1})

    def test_fenced_json(self):
        self.assertEqual(extract_json('Here it is:\n```json\n{"a": [1, 2]}\n```\nDone.'), {"a": [1, 2]})

    def test_json_inside_prose(self):
        self.assertEqual(extract_json('Sure! {"a": {"b": 2}} Hope that helps.'), {"a": {"b": 2}})

    def test_bengali_text_survives(self):
        self.assertEqual(extract_json('{"text": "রহিম"}'), {"text": "রহিম"})

    def test_empty_response(self):
        with self.assertRaises(JSONExtractError):
            extract_json("   ")

    def test_no_json(self):
        with self.assertRaises(JSONExtractError):
            extract_json("I cannot help with that.")

    def test_truncated_json(self):
        with self.assertRaises(JSONExtractError):
            extract_json('{"scenes": [{"id": "scene-001"')


if __name__ == "__main__":
    unittest.main()
