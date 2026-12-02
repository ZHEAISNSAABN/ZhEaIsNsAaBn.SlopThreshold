import importlib.util
import pathlib
import tempfile
import unittest

import report_pdf

HAS_REPORTLAB = importlib.util.find_spec("reportlab") is not None

MANIFEST = {
    "project": {"name": "Demo", "version": "1.0.0", "branch": "Dev",
                "commit": "abc123", "status": "pass"},
    "reports": [{"slug": "security", "title": "Security", "status": "pass",
                 "summary": "0 findings"}],
    "coverage": {"percent": 70.2, "threshold": 80},
}


@unittest.skipUnless(HAS_REPORTLAB, "reportlab not installed")
class TestRenderPdf(unittest.TestCase):
    def test_writes_pdf(self):
        out = pathlib.Path(tempfile.mkdtemp()) / "r.pdf"
        report_pdf.render_pdf(MANIFEST, "# Security\n\nNo CodeQL findings.\n", out)
        self.assertTrue(out.is_file())
        self.assertTrue(out.read_bytes().startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
