import json
import unittest
from unittest.mock import MagicMock, patch

from adapters import Adapter

class AdapterTest(unittest.TestCase):
    def test_wire_parameters_and_normalized_reported_usage(self):
        model, action = "model-test", '{"choice":0}'
        samples = {
            "openai": ("max_output_tokens", {
                "model": model, "status": "completed",
                "usage": {"input_tokens": 2, "output_tokens": 24064},
                "output": [{"type": "message", "content": [{"type": "output_text", "text": action}]}]}),
            "anthropic": ("max_tokens", {
                "model": model, "stop_reason": "end_turn",
                "usage": {"input_tokens": 2, "output_tokens": 24064},
                "content": [{"type": "text", "text": action}]}),
            "gemini": ("generationConfig", {
                "modelVersion": model,
                "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 64, "thoughtsTokenCount": 24000},
                "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": action}]}}]}),
            "ollama": ("options", {
                "model": model, "done": True, "done_reason": "stop",
                "prompt_eval_count": 2, "eval_count": 24064, "message": {"content": action}}),
        }
        chat = {"model": model, "usage": {"prompt_tokens": 2, "completion_tokens": 24064},
                "choices": [{"finish_reason": "stop", "message": {"content": action}}]}
        samples.update(qwen=("max_tokens", chat), openrouter=("max_tokens", chat))
        for provider, (field, response) in samples.items():
            with self.subTest(provider=provider):
                adapter = Adapter(dict(provider=provider, model=model, key_env="TEST_KEY"),
                                  {"TEST_KEY": "fixture-secret"})
                request = adapter.prepare("fixture", 64)
                value = request["body"][field]
                if type(value) is dict:
                    value = value["num_predict" if provider == "ollama" else "maxOutputTokens"]
                self.assertEqual(value, 64)
                mock = MagicMock()
                mock.open.return_value.__enter__.return_value.read.return_value = json.dumps(response).encode()
                with patch("urllib.request.build_opener", return_value=mock):
                    result = adapter.send(request, 5)
                self.assertEqual(result["output_tokens"], 24064)
                self.assertEqual(result["choice"], 0)
                self.assertNotIn("fixture-secret", json.dumps(result))
                mock.open.assert_called_once()

    def test_unknown_gemini_usage_cannot_appear_as_zero(self):
        adapter = Adapter(dict(provider="gemini", model="model-test", key_env="TEST_KEY"),
                          {"TEST_KEY": "fixture-secret"})
        self.assertIsNone(adapter.parse({"usageMetadata": {}})["output_tokens"])

if __name__ == "__main__":
    unittest.main()
