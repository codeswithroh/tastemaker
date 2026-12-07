"""Tests for skills/tastemaker/scripts/taste_score.py and the scanner changes it relies on."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "tastemaker" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import anti_slop_scan  # noqa: E402
import audit_motion  # noqa: E402
import taste_score  # noqa: E402

SLOP = """<style>
.btn { background: linear-gradient(135deg, #6366f1, #a855f7); transition: all .3s; }
</style>
<h1>Unlock seamless productivity — in seconds</h1>
"""

CLEAN = """<style>
.btn { background: #0b5; transition: transform 150ms ease-out; }
@media (prefers-reduced-motion: reduce) { *, *::before { transition-duration: 0.01ms !important; } }
</style>
<!-- a note for developers — comments are not shipped copy -->
<h1>Coffee from three farms, roasted Tuesday, at your door Friday.</h1>
"""

LOCK = """## Palette
- Background: #ffffff
- Text primary: #111111
- Primary: #fefefe

- Text-safe (>=4.5): bg/text (18.8), bg/primary (1.0)
"""


class TasteScoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_slop_scores_lower_than_clean(self):
        slop = self.write("slop/index.html", SLOP)
        clean = self.write("clean/index.html", CLEAN)
        s = taste_score.score_project([slop.parent], None)
        c = taste_score.score_project([clean.parent], None)
        self.assertLess(s["score"], 70)
        self.assertEqual(c["score"], 100)
        self.assertIsNone(c["categories"]["contrast"]["points"])

    def test_contrast_gate_uses_lock(self):
        self.write("app/index.html", CLEAN)
        self.write("app/.tastemaker/style-lock.md", LOCK)
        rep = taste_score.score_project([self.root / "app"], taste_score.find_lock([self.root / "app"], None))
        con = rep["categories"]["contrast"]
        self.assertEqual(con["findings"], {"pairs": 2, "failing": 1})
        self.assertEqual(con["points"], 10)
        self.assertEqual(rep["score"], 90)

    def test_min_gate_and_badge(self):
        self.write("slop/index.html", SLOP)
        badge = self.root / "out" / "badge.svg"
        with contextlib.redirect_stdout(io.StringIO()):
            code = taste_score.main([str(self.root / "slop"), "--min", "90", "--badge", str(badge), "--json"])
        self.assertEqual(code, 1)
        svg = badge.read_text(encoding="utf-8")
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn("tastemaker", svg)

    def test_comments_are_not_copy(self):
        p = self.write("c.tsx", "// layout note — internal\n/* also — internal */\nconst a = 1\n{/* jsx — comment */}\n<a href=\"https://x.test\">ok</a>\n")
        rules = [f.rule for f in anti_slop_scan.audit_file(p)]
        self.assertNotIn("em-dash", rules)
        p2 = self.write("d.tsx", "<p>shipped — copy</p>\n")
        self.assertIn("em-dash", [f.rule for f in anti_slop_scan.audit_file(p2)])

    def test_global_reduced_motion_reset(self):
        comp = self.write("m/Card.tsx", '<div className="transition-transform hover:-translate-y-1" style={{transition: "transform 150ms"}} />\n')
        no_reset = [f.rule for f in audit_motion.audit_paths([comp])]
        self.assertIn("missing-reduced-motion", no_reset)
        css = self.write("m/index.css", "@media (prefers-reduced-motion: reduce) { *, *::after { animation-duration: .01ms !important; transition-duration: .01ms !important; } }\n")
        with_reset = [f.rule for f in audit_motion.audit_paths([comp, css])]
        self.assertNotIn("missing-reduced-motion", with_reset)


if __name__ == "__main__":
    unittest.main()
