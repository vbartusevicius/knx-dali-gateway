"""Unit tests for the embedded Web UI packer and static asset guardrails."""

from __future__ import annotations

import gzip
import re
import sys
import unittest
from pathlib import Path

GATEWAY_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = GATEWAY_ROOT / "data"
sys.path.insert(0, str(GATEWAY_ROOT / "scripts"))

import pack_webui


class TestWebUiAssets(unittest.TestCase):
    def test_gzip_pack_roundtrips_every_asset_deterministically(self) -> None:
        hdr1 = pack_webui.build_cpp_header()
        hdr2 = pack_webui.build_cpp_header()
        self.assertEqual(hdr1, hdr2)

        total_gz = 0
        for route, _, path in pack_webui.FILES:
            ident = route.strip("/").replace(".", "_")
            m = re.search(rf"{ident}_data\[\]\s*=\s*\{{([^}}]+)\}};", hdr1)
            self.assertIsNotNone(m, f"missing array for {ident}")
            raw_bytes = bytes(int(tok, 16) for tok in re.findall(r"0x[0-9a-fA-F]{2}", m.group(1)))
            total_gz += len(raw_bytes)
            self.assertEqual(gzip.decompress(raw_bytes), path.read_bytes())

        self.assertLess(total_gz, 48 * 1024, f"Web UI gzip payload too large: {total_gz} B")

    def test_assets_are_offline_and_free_of_em_dashes(self) -> None:
        for name in ("index.html", "app.css", "app.js"):
            text = (DATA_DIR / name).read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"em dash found in {name}")
        for name in ("index.html", "app.css"):
            text = (DATA_DIR / name).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"https?://(?!www\.w3\.org/2000/svg)", f"external URL in {name}")

    def test_css_defines_dark_slate_and_light_paper_themes(self) -> None:
        css = (DATA_DIR / "app.css").read_text(encoding="utf-8")
        self.assertIn('html[data-theme="dark"]', css)
        self.assertIn('html[data-theme="light"]', css)
        self.assertIn("color-scheme: dark;", css)
        self.assertIn("color-scheme: light;", css)
        self.assertIn("max-width: 1280px;", css)


if __name__ == "__main__":
    unittest.main()
