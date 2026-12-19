import unittest
from unittest.mock import Mock, patch

from evalbench.chat import Chat, unpack
from evalbench.providers import ProviderError, Reply, TransientError, retry


class Adapters(unittest.TestCase):
    @patch("time.sleep")
    def test_backoff(self, sleep):
        model = Mock(side_effect=[TransientError(), TransientError(), Reply("ok")])
        self.assertEqual(retry(model, 2)("x", "prompt", 1).text, "ok")
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.5, 1])

    def test_no_retry_on_permanent_error(self):
        model = Mock(side_effect=ProviderError("invalid"))
        with self.assertRaises(ProviderError):
            retry(model, 3)("x", "prompt", 1)
        self.assertEqual(model.call_count, 1)

    def test_invalid_payload_is_sanitized(self):
        with self.assertRaisesRegex(ProviderError, "^invalid chat response$"):
            unpack(b'{"error":"private data"}')

    def test_refuse_unsafe_urls(self):
        for url in ("http://example.com", "https://key@example.com", "https://a/?key=1"):
            with self.assertRaises(ValueError):
                Chat(url, "m")
