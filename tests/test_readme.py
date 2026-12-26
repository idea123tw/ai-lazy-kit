"""README 的 14 種語言（#12）：都在、都是最新的、中文改了別的語言有跟上、連結和圖片都打得開。"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

import kit_test_env  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "design"))
import build_readme  # noqa: E402


class ReadmeTest(unittest.TestCase):
    def test_everything_is_up_to_date(self):
        self.assertEqual(build_readme.problems(), [])

    def test_same_sections_and_all_languages_linked(self):
        shapes = set()
        for code in build_readme.CODES:
            text = (ROOT / build_readme.readme(code)).read_text(encoding="utf-8")
            shapes.add(tuple(line.split(" ")[0] for line in text.splitlines() if line.startswith("#")))
            for other, name in build_readme.LANGS:
                self.assertIn(f"<b>{name}</b>" if other == code else f">{name}</a>", text)
            self.assertIn("/releases/latest/download/ai-lazy-kit.zip", text)          # AI 助手用的
            self.assertIn("/releases/latest/download/ai-lazy-kit-windows.zip", text)  # 免安裝版（#5）
            self.assertNotRegex(text, r"\{\w+\}")
        self.assertEqual(len(shapes), 1)

    def test_changed_chinese_is_noticed(self):
        real = build_readme.load

        def changed(code):
            data = real(code)
            return {**data, "help": "改過了"} if code == "zh-TW" else data
        with mock.patch.object(build_readme, "load", changed):
            found = "\n".join(build_readme.problems())
        self.assertIn("en：「help」的中文改過了", found)

    def test_button_names_match_the_window(self):
        for code in build_readme.CODES:
            ui = json.loads((ROOT / "tools" / "ui" / "i18n" / f"{code}.json").read_text(encoding="utf-8"))
            text = build_readme.load(code)
            self.assertIn(ui["acct.add"], text["q3"], code)
            self.assertIn(ui["app.title"], text["q_after"], code)


if __name__ == "__main__":
    unittest.main()
