import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from submate.core import apply_matches, build_report, decode_subtitle, shooter_filehash

ZH = "1\n00:00:01,000 --> 00:00:03,000\n这是一句中文字幕测试内容啊\n"


class SubmateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.media = root / "media"; self.pool = root / "pool"
        (self.media / "某剧 (2026)" / "Season 01").mkdir(parents=True)
        self.pool.mkdir()
        season = self.media / "某剧 (2026)" / "Season 01"
        (season / "Some Show S01E01 1080p WEB-DL.strm").write_text("http://example.invalid/1")
        (season / "Some Show S01E02 1080p WEB-DL.strm").write_text("http://example.invalid/2")
        (season / "Some Show S01E02 1080p WEB-DL.chs.srt").write_text(ZH, encoding="utf-8")
        (self.media / "Movie 2025 2160p.mkv").write_bytes(b"\0" * 40000)
        # pool: GBK-encoded subtitle for E01, and one for the movie
        (self.pool / "Some.Show.S01E01.chs.srt").write_bytes(ZH.encode("gbk"))
        (self.pool / "Movie.2025.chs.ass").write_text(ZH, encoding="utf-8")
        (self.pool / "Unrelated S09E09.srt").write_text(ZH, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_report_and_apply(self):
        report = build_report(self.media, self.pool)
        self.assertEqual(report["total_media"], 3)
        self.assertEqual(report["with_zh_sub"], 1)
        self.assertEqual(len(report["missing_zh_sub"]), 2)
        self.assertEqual(len(report["planned_matches"]), 2)

        from submate.core import list_pool, plan_matches, scan_library
        results = apply_matches(plan_matches(scan_library(self.media), list_pool(self.pool)))
        self.assertEqual([r["status"] for r in results], ["written", "written"])
        written = list(self.media.rglob("*.chs.srt"))
        self.assertEqual(len(written), 2)  # pre-existing E02 + newly written E01
        e01 = [p for p in written if "S01E01" in p.name][0]
        self.assertIn("中文字幕", e01.read_text(encoding="utf-8"))  # GBK converted to UTF-8
        # second run: nothing missing, nothing overwritten
        report2 = build_report(self.media, self.pool)
        self.assertEqual(len(report2["missing_zh_sub"]), 0)

    def test_decode_and_hash(self):
        self.assertIn("中文", decode_subtitle(ZH.encode("gbk")))
        h = shooter_filehash(self.media / "Movie 2025 2160p.mkv")
        self.assertEqual(len(h.split(";")), 4)


if __name__ == "__main__":
    unittest.main()
