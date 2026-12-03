"""Tests for tools/http_util.py (https-only opener)."""
import pathlib
import sys
import urllib.request
from unittest import mock

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import http_util


@pytest.mark.parametrize("url", [
    "http://example.test/x",
    "file:///etc/passwd",
    "ftp://example.test/x",
    "//example.test/x",
    "example.test/x",
    "",
])
def test_rejects_non_https(url):
    with mock.patch("urllib.request.urlopen") as urlopen:
        with pytest.raises(ValueError):
            http_util.open_https(url)
        urlopen.assert_not_called()


def test_accepts_https_and_builds_request():
    sentinel = object()
    with mock.patch("urllib.request.urlopen", return_value=sentinel) as urlopen:
        result = http_util.open_https(
            "https://example.test/x", data=b"body",
            headers={"Authorization": "Bearer t"}, timeout=7)
    assert result is sentinel
    req = urlopen.call_args.args[0]
    assert isinstance(req, urllib.request.Request)
    assert req.full_url == "https://example.test/x"
    assert req.data == b"body"
    assert req.get_header("Authorization") == "Bearer t"
    assert urlopen.call_args.kwargs["timeout"] == 7


def test_request_hook_and_custom_opener():
    seen = []
    opener = mock.Mock()
    opener.open.return_value = "resp"
    result = http_util.open_https(
        "https://example.test/y", opener=opener,
        request_hook=lambda req: seen.append(req.full_url))
    assert result == "resp"
    assert seen == ["https://example.test/y"]
    opener.open.assert_called_once()
