"""Focused tests for the optional Ollama synthesis integration."""
import io
import json
import os
import unittest
from unittest.mock import patch

import app
from receipts import route


class RoutingTests(unittest.TestCase):
    def test_total_lookup_and_reconciliation_are_distinct(self):
        examples = {
            "Whats the total?": "final_total",
            "What's the total?": "final_total",
            "What is the printed final total?": "final_total",
            "Which totals are inconsistent?": "totals",
            "Does the total add up?": "totals",
            "Is the total correct?": "totals",
        }
        for question, expected in examples.items():
            with self.subTest(question=question):
                self.assertEqual(route({"question": question}), expected)


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class ExplainTests(unittest.TestCase):
    @patch("app.urlopen")
    def test_candidate_rows_do_not_trigger_synthesis(self, mocked_urlopen):
        result = self.result()
        result["refs"][0]["ocr_candidate"] = True
        app.explain("What is the printed final total?", result)
        mocked_urlopen.assert_not_called()
        self.assertIn("synthesis_note", result)

    def result(self):
        return {
            "items": ["receipt.png: Matches."],
            "refs": [{"id": "r1:2", "text": "Total 12.49"}],
        }

    @patch("app.urlopen")
    def test_native_ollama_response_is_accepted(self, mocked_urlopen):
        content = json.dumps({"answer": "The total is 12.49.", "source_ids": ["r1:2"]})
        mocked_urlopen.return_value = Response(json.dumps({
            "message": {"role": "assistant", "content": content}, "done": True,
        }).encode())
        result = self.result()

        app.explain("What is the total?", result)

        self.assertEqual(result["synthesis"]["sources"], ["r1:2"])
        request = mocked_urlopen.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(payload["model"], "gemma4")
        self.assertFalse(payload["stream"])
        self.assertFalse(payload["think"])

    @patch("app.urlopen")
    def test_unknown_citation_is_rejected(self, mocked_urlopen):
        content = json.dumps({"answer": "Unsupported answer", "source_ids": ["unknown"]})
        mocked_urlopen.return_value = Response(json.dumps({
            "message": {"role": "assistant", "content": content}, "done": True,
        }).encode())
        result = self.result()

        app.explain("What is the total?", result)

        self.assertNotIn("synthesis", result)
        self.assertIn("invalid citations", result["synthesis_error"])

    def test_legacy_base_url_is_normalized(self):
        with patch.dict(os.environ, {"AI_BASE_URL": "http://localhost:11434/v1"}, clear=True):
            self.assertEqual(app.ollama_url(), "http://localhost:11434/api/chat")


if __name__ == "__main__":
    unittest.main()
