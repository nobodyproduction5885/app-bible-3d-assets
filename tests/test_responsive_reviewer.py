"""Dependency-free source/prebuilt reviewer layout guards.

The live Edge qualifier separately measures the intermediate viewport.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ResponsiveReviewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / 'ui/style.css').read_text(encoding='utf-8')
        cls.prebuilt = (ROOT / 'ui/dist/style.css').read_text(encoding='utf-8')

    def test_distributed_css_matches_source_exactly(self):
        self.assertEqual(self.source, self.prebuilt)

    def test_medium_feedback_tracks_viewer_column(self):
        self.assertEqual(self.source.count('@media(max-width:930px){'), 1)
        rule = self.source.split('@media(max-width:930px){', 1)[1].split('@media(max-width:640px){', 1)[0]
        self.assertIn('.left-panel{grid-column:1;grid-row:1/3;min-height:0}', rule)
        self.assertIn('.center-panel{grid-column:2;grid-row:1}', rule)
        self.assertIn('.right-panel{grid-column:2;grid-row:2;display:block;', rule)
        self.assertNotIn('.right-panel{grid-column:1/-1;', rule)


if __name__ == '__main__':
    unittest.main()
