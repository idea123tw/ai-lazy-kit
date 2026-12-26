"""介紹網站（#8）：14 種語言都在、跟得上中文、頁面裡的檔案和連結都有。"""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import kit_test_env  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "design"))
import build_site  # noqa: E402


class SiteTest(unittest.TestCase):
    def test_everything_is_up_to_date(self):
        self.assertEqual(build_site.check(), [])

    def test_pages_and_their_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            build_site.build(out)
            for code in build_site.CODES:
                page = out / build_site.path(code) / "index.html"
                text = page.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"\{\{|\{\w+\}")
                self.assertIn(f'<html lang="{code}">', text)
                self.assertIn("/releases/latest/download/ai-lazy-kit-windows.zip", text)
                self.assertIn("utm_source=ai-lazy-kit", text)   # 頁尾連到公司官網
                for target in re.findall(r'(?:src|href|poster)="([^"#][^"]*)"', text):
                    if not target.startswith("http"):
                        file = page.parent / target.split("?")[0]
                        self.assertTrue((file / "index.html" if target.endswith("/") else file).is_file(), f"{code}：{target}")
                for anchor in re.findall(r'href="#(\w+)"', text):
                    self.assertIn(f'id="{anchor}"', text)

    def test_changed_chinese_is_noticed(self):
        real = build_site.load
        with mock.patch.object(build_site, "load", lambda c: {**real(c), "lead": "改過了"} if c == "zh-TW" else real(c)):
            self.assertIn("「lead」改了", "\n".join(build_site.check()))


if __name__ == "__main__":
    unittest.main()
