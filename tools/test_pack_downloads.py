"""Tests for the pinned-download verification in packs/pack-self-test/run_local.py.

Unittest style: the CI unit-test step runs unittest discover without
pytest installed.
"""
import hashlib
import importlib.util
import pathlib
import re
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


run_local = load_module("run_local", ROOT / "packs" / "pack-self-test" / "run_local.py")


class TestVerifyDigest(unittest.TestCase):
    def _file(self, data):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d) / "artifact.bin"
        p.write_bytes(data)
        return p

    def test_accepts_matching_sha256(self):
        data = b"pinned tool bytes"
        run_local.verify_digest(self._file(data), hashlib.sha256(data).hexdigest())

    def test_rejects_mismatched_sha256(self):
        path = self._file(b"tampered")
        expected = hashlib.sha256(b"original").hexdigest()
        with self.assertRaises(RuntimeError):
            run_local.verify_digest(path, expected)

    def test_accepts_matching_sha512(self):
        data = b"sdk tarball bytes"
        run_local.verify_digest(
            self._file(data), hashlib.sha512(data).hexdigest(), algorithm="sha512")

    def test_rejects_mismatched_sha512(self):
        path = self._file(b"tampered")
        expected = hashlib.sha512(b"original").hexdigest()
        with self.assertRaises(RuntimeError):
            run_local.verify_digest(path, expected, algorithm="sha512")


class TestPinnedDownloads(unittest.TestCase):
    def test_tool_digests_are_sha256_hex(self):
        for digest in (run_local.GITLEAKS_SHA256, run_local.ACTIONLINT_SHA256,
                       run_local.HADOLINT_SHA256):
            self.assertIsNotNone(re.fullmatch(r"[0-9a-f]{64}", digest), digest)

    def test_sdk_digest_is_sha512_hex(self):
        self.assertIsNotNone(re.fullmatch(r"[0-9a-f]{128}", run_local.DOTNET_TARBALL_SHA512))

    def test_sdk_url_is_version_pinned(self):
        self.assertIn(run_local.DOTNET_SDK_VERSION, run_local.DOTNET_TARBALL_URL)
        self.assertNotIn("aka.ms", run_local.DOTNET_TARBALL_URL)

    def test_tool_urls_carry_their_versions(self):
        self.assertIn(run_local.GITLEAKS_VERSION, run_local.GITLEAKS_URL)
        self.assertIn(run_local.ACTIONLINT_VERSION, run_local.ACTIONLINT_URL)
        self.assertIn(run_local.HADOLINT_VERSION, run_local.HADOLINT_URL)


if __name__ == "__main__":
    unittest.main()
