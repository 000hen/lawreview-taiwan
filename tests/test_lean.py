import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tw_law_lean.lean_gen import generate  # noqa: E402

LEAN = shutil.which("lean") or str(Path.home() / ".elan" / "bin" / "lean")
OWN = {
    "name": "測試法",
    "pcode": "Z0000001",
    "articles": [[1, 0], [2, 0], [101, 1]],
    "paragraphs": {"1-0": [0], "2-0": [0, 3]},
}
CIVIL = {"name": "民法", "pcode": "Z0000002", "articles": [[184, 0]], "paragraphs": {}}


def lean_accepts(source: str) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Check.lean"
        path.write_text(source, encoding="utf-8")
        return subprocess.run([LEAN, str(path)], capture_output=True).returncode == 0


@unittest.skipUnless(Path(LEAN).exists() or shutil.which(LEAN), "lean is not installed")
class LeanTest(unittest.TestCase):
    def test_existing_references_are_proved(self):
        refs = [((1, 0), ((101, 1), 0, 0)), ((2, 0), ((2, 0), 2, 3)), ((2, 0), ((1, 0), 1, 0))]
        source = generate(OWN, refs, [(CIVIL, [((1, 0), ((184, 0), 0, 0))])], {})
        self.assertNotIn("sorry", source)
        self.assertNotIn("axiom", source)
        self.assertTrue(lean_accepts(source))

    def test_missing_article_fails(self):
        self.assertFalse(lean_accepts(generate(OWN, [((1, 0), ((9, 0), 0, 0))], [], {})))

    def test_missing_item_fails(self):
        self.assertFalse(lean_accepts(generate(OWN, [((1, 0), ((2, 0), 2, 4))], [], {})))

    def test_unresolved_relative_reference_fails(self):
        self.assertFalse(lean_accepts(generate(OWN, [((1, 0), None)], [], {})))

    def test_missing_external_article_fails(self):
        self.assertFalse(lean_accepts(generate(OWN, [], [(CIVIL, [((1, 0), ((185, 0), 0, 0))])], {})))


if __name__ == "__main__":
    unittest.main()
