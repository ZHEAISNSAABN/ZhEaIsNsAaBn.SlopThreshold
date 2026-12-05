"""Tests for tools/http_util.py (https-only opener).

unittest style: the CI unit-test step runs unittest discover without
pytest installed.
"""
import pathlib
import sys
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import http_util


class TestOpenHttps(unittest.TestCase):
    def test_rejects_non_https(self):
        for url in ("http://example.test/x", "file:///etc/passwd",
                    "ftp://example.test/x", "//example.test/x",
                    "example.test/x", ""):
            with self.subTest(url=url), mock.patch("urllib.request.urlopen") as urlopen:
                with self.assertRaises(ValueError):
                    http_util.open_https(url)
                urlopen.assert_not_called()

    def test_accepts_https_and_builds_request(self):
        sentinel = object()
        with mock.patch("urllib.request.urlopen", return_value=sentinel) as urlopen:
            result = http_util.open_https(
                "https://example.test/x", data=b"body",
                headers={"Authorization": "Bearer token"}, timeout=7)
        self.assertIs(result, sentinel)
        req = urlopen.call_args.args[0]
        self.assertIsInstance(req, urllib.request.Request)
        self.assertEqual(req.full_url, "https://example.test/x")
        self.assertEqual(req.data, b"body")
        self.assertEqual(req.get_header("Authorization"), "Bearer token")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 7)

    def test_no_redirect_opener_refuses_redirects(self):
        opener = http_util.no_redirect_opener()
        handlers = [h for h in opener.handlers
                    if isinstance(h, urllib.request.HTTPRedirectHandler)]
        self.assertTrue(handlers)
        with self.assertRaises(http_util.RedirectRefusedError):
            handlers[0].redirect_request(None, None, 302, "Found", {}, "https://evil.test/")

    def test_open_https_uses_given_opener(self):
        sentinel = object()
        opener = mock.Mock()
        opener.open.return_value = sentinel
        result = http_util.open_https("https://example.test/x", opener=opener, timeout=3)
        self.assertIs(result, sentinel)
        opener.open.assert_called_once()

    def test_request_hook_and_opener(self):
        seen = {}

        def hook(req):
            seen["url"] = req.full_url

        opener = mock.Mock()
        opener.open.return_value = "opened"
        result = http_util.open_https(
            "https://example.test/y", opener=opener, request_hook=hook)
        self.assertEqual(result, "opened")
        self.assertEqual(seen["url"], "https://example.test/y")
        opener.open.assert_called_once()


if __name__ == "__main__":
    unittest.main()
