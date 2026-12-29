"""ACIG slice C: format diagnostics noise in diff mode.
Unittest style (CI runs unittest)."""

import contextlib
import io
import pathlib
import sys
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import zh  # noqa: E402


def _out(mine, rest):
    lines = [f"src/A.cs({n},1): error WHITESPACE: fix" for n in mine]
    lines += [f"src/A.cs({1000 + n},1): error WHITESPACE: old"
              for n in range(rest)]
    return "\n".join(lines)


class FormatNoiseTests(unittest.TestCase):
    def test_diff_mode_lists_changed_counts_rest(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            zh._print_format_diagnostics(
                _out([5, 6], 248), "dotnet-format",
                {"src/A.cs": {5, 6}})
        text = buf.getvalue()
        self.assertIn("src/A.cs(5,1)", text)
        self.assertIn("248 pre-existing diagnostic(s)", text)
        self.assertNotIn("src/A.cs(1000,1)", text)

    def test_whole_repo_still_lists_capped(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            zh._print_format_diagnostics(_out([5], 60), "dotnet-format")
        self.assertIn("and 11 more diagnostic(s)", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
