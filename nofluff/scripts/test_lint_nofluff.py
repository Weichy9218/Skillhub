"""Check CLI behavior and preservation of input; no judgment of prose quality."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("lint_nofluff.py")


class LintCliTests(unittest.TestCase):
    def run_lint(self, content, *options, suffix=".md"):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ("draft" + suffix)
            path.write_text(content, encoding="utf-8")
            before = path.read_bytes()
            result = subprocess.run(
                [sys.executable, str(SCRIPT), *options, str(path)],
                capture_output=True, text=True,
            )
            self.assertEqual(path.read_bytes(), before)
            return result

    def test_style_hints_do_not_fail_or_rewrite_input(self):
        for suffix, content in [
            (".md", "This groundbreaking method—under these conditions—works.\n"),
            (".tex", r"\section{Results}" + "\nThis groundbreaking method works.\n"),
            (".html", "<html><body><p>This groundbreaking method works.</p></body></html>\n"),
        ]:
            with self.subTest(suffix=suffix):
                result = self.run_lint(content, suffix=suffix)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("REVIEW", result.stdout)
                self.assertNotIn("HARD", result.stdout)

    def test_strict_is_explicit_opt_in(self):
        result = self.run_lint("This groundbreaking method works.\n", "--strict")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("REVIEW", result.stdout)

    def test_technical_terms_are_not_hype(self):
        result = self.run_lint("闭环控制用于调节温度。该步骤对采样偏差进行纠偏。\n", "--strict")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("[hype:", result.stdout)

    def test_quotes_can_be_excluded(self):
        content = 'The source says "results—under these conditions—improved".\n'
        included = self.run_lint(content, "--strict")
        excluded = self.run_lint(content, "--strict", "--no-quoted")
        self.assertEqual(included.returncode, 1, included.stderr)
        self.assertEqual(excluded.returncode, 0, excluded.stderr)

    def test_missing_input_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(Path(tmp) / "missing.md")],
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("No matching files", result.stderr)


if __name__ == "__main__":
    unittest.main()
