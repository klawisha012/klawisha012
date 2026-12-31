"""Unit tests for scripts/generate_cards.py."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate_cards as gc  # noqa: E402


class GenerateCardsTests(unittest.TestCase):
    def test_aggregate_languages_empty_and_zero(self) -> None:
        self.assertEqual(gc.aggregate_languages({}), [])
        self.assertEqual(
            gc.aggregate_languages({"Rust": (0, "#dea584"), "Go": (-10, "#00ADD8")}),
            [],
        )

    def test_aggregate_languages_top_n_and_other(self) -> None:
        result = gc.aggregate_languages(
            {
                "Rust": (500, "#dea584"),
                "Go": (200, "invalid-color"),
                "Python": (100, "#3572A5"),
                "TypeScript": (100, "#3178c6"),
                "Shell": (50, "#89e051"),
                "C++": (50, "#f34b7d"),
            },
            top_n=5,
        )
        self.assertEqual(len(result), 5)
        self.assertEqual([item.name for item in result], ["Rust", "Go", "Python", "TypeScript", "Other"])
        self.assertEqual(result[1].color, gc.FALLBACK_LANG_COLOR)
        self.assertEqual(result[-1].color, gc.OTHER_COLOR)
        self.assertEqual(result[-1].bytes_size, 100)
        self.assertAlmostEqual(sum(item.percentage for item in result), 100.0, places=4)

    def test_render_svgs_are_valid_xml_both_themes(self) -> None:
        stats = gc.sample_stats("klawisha012")
        with tempfile.TemporaryDirectory() as tmp:
            paths = gc.generate_all(stats, Path(tmp))
            self.assertEqual(len(paths), 4)
            contents = {p.name: p.read_text(encoding="utf-8") for p in paths}

        for name, svg in contents.items():
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"), msg=name)
            self.assertEqual(root.attrib["width"], "840")
            if name.startswith("hero-"):
                self.assertEqual(root.attrib["height"], "270")
                self.assertEqual(root.attrib["viewBox"], "0 0 840 270")
            else:
                self.assertEqual(root.attrib["height"], "240")
                self.assertEqual(root.attrib["viewBox"], "0 0 840 240")
                self.assertIn("824", svg)
                self.assertIn("Rust", svg)
                self.assertIn("Go", svg)

        self.assertIn("#161b22", contents["hero-dark.svg"])
        self.assertIn("#f6f8fa", contents["hero-light.svg"])
        self.assertIn("#161b22", contents["stats-dark.svg"])
        self.assertIn("#f6f8fa", contents["stats-light.svg"])

    def test_render_stats_empty_languages_and_xml_escaping(self) -> None:
        stats = gc.ProfileStats(
            username='a<b>&"c',
            total_contributions=0,
            commits=0,
            issues=0,
            prs=0,
            public_repos=0,
            total_stars=0,
            languages=[],
            updated_date="2026-12-31",
        )
        svg = gc.render_stats_svg(stats, "dark")
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("No public language data yet", svg)
        self.assertIn("a&lt;b&gt;&amp;&quot;c", svg)

    def test_fetch_github_stats_raises_on_graphql_errors(self) -> None:
        fake_resp = io.BytesIO(
            json.dumps({"errors": [{"message": "bad token"}]}).encode("utf-8")
        )
        fake_ctx = mock.MagicMock()
        fake_ctx.__enter__.return_value = fake_resp
        fake_ctx.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen", return_value=fake_ctx):
            with self.assertRaises(RuntimeError) as ctx:
                gc.fetch_github_stats("klawisha012", "fake-token")
        self.assertIn("bad token", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
