"""視窗（tools/app.py）：這次沒讀到剩多少時留著上次的數字、什麼時候再讀一次（#9）、標題的版本號（#8）、
移除帳號（#6）、「關於」的連結（#11）。不開視窗、不連網路。"""
import time
import unittest
from unittest import mock

from kit_test_env import Base, usage

import accounts
import app
import i18n
from services import SERVICES, NotLoggedIn, NotReady

MUSE = SERVICES[0]


class UsageTest(Base):
    def setUp(self):
        super().setUp()
        i18n._current = "zh-TW"
        self.make_accounts(1, 2)
        self.now = time.time()
        self.app = app.App(0, "t")
        self.state(3600)

    def state(self, age: float, **more):
        old = usage(60, self.now - age)
        old["windows"][0]["label"] = "每週"
        self.set_state(usage={s.key: {"1": old, "2": old} for s in SERVICES}, **more)

    def info(self, live=None):
        if live:
            self.app.live[(1, "muse")] = (live, self.now)
        return self.app.info_for(1, MUSE, accounts.load_state())

    def test_failed_read_keeps_the_last_number(self):
        for status in ("error", "not_ready"):
            with self.subTest(status):
                info = self.info({"status": status, "detail": "Chrome 開不起來"})
                self.assertEqual((info["status"], info["stale"]), ("ok", True))
                shown = app.describe(info, True, 0, self.now)
                self.assertEqual(shown["bar"], 60)
                self.assertIn("這次沒讀到", shown["foot"])
                self.assertFalse(shown["relogin"])

    def test_really_logged_out_is_said(self):
        accounts.record_login("muse", 1, False)
        info = self.info({"status": "no_login"})
        self.assertEqual(info["status"], "no_login")
        self.assertTrue(app.describe(info, True, 0, self.now)["relogin"])

    def test_failed_read_does_not_count_as_updated(self):
        state = accounts.load_state()
        before = self.app.freshness(1, state)
        self.app.live[(1, "muse")] = ({"status": "error"}, self.now)
        self.assertEqual(self.app.freshness(1, state), before)

    def test_when_to_read_again(self):
        due = lambda now=self.now: self.app.due(accounts.load_state(), now)  # noqa: E731
        self.assertEqual(due(), [1, 2])                       # 一小時沒讀了
        self.state(15 * 60)
        self.assertEqual(due(), [])
        self.state(15 * 60, used={"muse": {"2": self.now - 60}})
        self.assertEqual(due(), [2])                          # 讀過之後別的專案又用了它
        self.state(5 * 60, used={"muse": {"2": self.now - 60}})
        self.assertEqual(due(), [])                           # 剛讀過：不要一直讀
        self.app.live[(1, "gemini")] = ({"status": "error"}, self.now)
        self.assertEqual(due(), [])
        self.assertEqual(due(self.now + 11 * 60), [1, 2])     # 上次沒讀到：10 分鐘後再試


class StatusTest(Base):
    """讀不到、逾時、真的沒登入要分得開"""

    def read(self, error):
        import status
        svc = mock.Mock(key="muse")
        svc.usage.side_effect = error
        return status.read_one(svc, 1)["status"]

    def test_only_not_logged_in_is_no_login(self):
        self.make_accounts(1)
        accounts.record_login("muse", 1, True)
        self.assertEqual(self.read(NotReady("Chrome 開不起來")), "not_ready")
        self.assertEqual(self.read(TimeoutError("太久")), "error")
        self.assertFalse(accounts.known_no_login("muse", 1))
        self.assertEqual(self.read(NotLoggedIn("還沒登入")), "no_login")
        self.assertTrue(accounts.known_no_login("muse", 1))


class RemoveTest(Base):
    def test_blocked_folder_is_removed_from_the_window(self):
        self.make_accounts(1, 2)
        a = app.App(0, "t")
        with mock.patch.object(accounts, "to_recycle_bin", return_value=False), \
                mock.patch.object(accounts, "_clear_login", return_value=True):
            self.assertEqual(a.handle("/api/accounts/2/remove", {}), {"ok": True, "code": "kept"})
        self.assertEqual([r["account"] for r in a.snapshot()["accounts"]], [1])
        with mock.patch.object(app, "remove_account", return_value="open"):
            self.assertEqual(a.handle("/api/accounts/1/remove", {}), {"ok": False, "code": "open"})


class TitleTest(unittest.TestCase):
    def test_title_has_the_version_and_is_recognised(self):
        self.assertRegex(app._version(), r"^\d+\.\d+\.\d+$")
        for code in i18n.CODES:
            title = i18n.title(code, app._version())
            self.assertTrue(title.endswith(" " + app._version()))
            self.assertTrue(i18n.is_title(title))
            self.assertTrue(i18n.is_title(i18n.title(code)))  # 舊版開著的視窗沒有版本號
        self.assertFalse(i18n.is_title("AI 懶人包 - Google 搜尋"))

    def test_about_links_open_only_known_pages(self):
        a = app.App(0, "t")
        with mock.patch.object(app.webbrowser, "open", return_value=True) as opened:
            self.assertEqual(a.handle("/api/link", {"name": "issues"}), {"ok": True})
            self.assertEqual(a.handle("/api/link", {"name": "https://example.com"}), {"ok": False})
        opened.assert_called_once_with(app.LINKS["issues"])
        for url in app.LINKS.values():
            self.assertTrue(url.startswith("https://"))


if __name__ == "__main__":
    unittest.main()
