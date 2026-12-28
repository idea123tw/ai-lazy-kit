"""更新歷程（#9）：每一版都有寫、CHANGELOG 是最新的；更新後第一次打開才跳出來。"""
import sys
import unittest
from pathlib import Path
from unittest import mock

from kit_test_env import Base

import app
import changelog
import i18n

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "design"))
import build_changelog  # noqa: E402
import release_check  # noqa: E402

LOG = [{"version": v, "date": "2026-01-01", "text": {"zh-TW": [f"中 {v}"], "en": [f"en {v}"]}} for v in ("1.10.0", "1.9.0", "1.8.0")]


class ChangelogTest(unittest.TestCase):
    def test_everything_is_up_to_date(self):
        self.assertEqual(build_changelog.problems(), [])

    def test_missing_version_is_noticed(self):
        with mock.patch.object(changelog, "load", return_value=LOG):
            self.assertIn("先寫這一版改了什麼", "\n".join(build_changelog.problems()))

    def test_untranslated_shows_english_or_chinese(self):
        self.assertEqual(changelog.entries("ja", LOG)[0]["items"], ["en 1.10.0"])
        self.assertEqual(changelog.entries("zh-CN", LOG)[0]["items"], ["中 1.10.0"])

    def test_newer_compares_numbers_not_text(self):
        def seen(v, now="1.10.0"):
            return [e["version"] for e in changelog.newer("en", v, now, LOG)]
        self.assertEqual(seen("1.8.0"), ["1.10.0", "1.9.0"])
        self.assertEqual(seen("1.9.0"), ["1.10.0"])
        self.assertEqual(seen("1.10.0"), [])
        self.assertEqual(seen(""), ["1.10.0"])  # 以前沒有記：只說現在這一版
        self.assertEqual(seen("1.8.0", "1.9.0"), ["1.9.0"])  # 還沒換過去的新版不算

    def test_changed_screen_is_noticed(self):
        now = {k: release_check.fingerprint() for k in release_check.NEED}
        with mock.patch.object(release_check, "recorded", return_value=now):
            self.assertEqual(release_check.stale(), [])
            with mock.patch.object(release_check, "fingerprint", return_value="new"):
                self.assertEqual(len(release_check.stale()), 3)


class DialogTest(unittest.TestCase):
    def test_long_dialogs_stay_inside_the_window(self):
        """對話框的高度要用 vh 限制：用 % 的話，外面那一格會跟著內容變高，「關閉」跑到畫面外（1.11.0）"""
        css = (ROOT / "tools" / "ui" / "app.css").read_text(encoding="utf-8")
        for name in ("about", "news"):
            self.assertRegex(css, rf"(?m)^\.{name} \{{[^}}]*max-height: calc\(100vh - ")


class PopupTest(Base):
    def setUp(self):
        super().setUp()
        i18n.SETTINGS.unlink(missing_ok=True)
        self.addCleanup(i18n.SETTINGS.unlink, missing_ok=True)
        for name, value in (("LOG", LOG), ("_version", lambda: "1.10.0")):
            p = mock.patch.object(app, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_first_use_is_not_an_update(self):
        self.assertIsNone(app.App(0, "t").news)
        self.make_accounts(1)
        self.assertIsNone(app.App(0, "t").news)  # 之後加了帳號也不會跳

    def test_shown_once_after_an_update(self):
        self.make_accounts(1)
        i18n.save_setting("news_seen", "1.8.0")
        i18n.save_setting("lang", "en")
        a = app.App(0, "t")
        self.assertEqual(a.news, "1.8.0")
        a.news = None
        a.save_seen()
        self.assertIsNone(app.App(0, "t").news)
        self.assertEqual(i18n.load_settings()["lang"], "en")  # 別的設定留著


if __name__ == "__main__":
    unittest.main()
