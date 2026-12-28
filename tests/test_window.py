"""視窗（tools/app.py）：這次沒讀到剩多少時留著上次的數字、什麼時候再讀一次（#9）、標題的版本號（#8）、
移除帳號（#6）、「關於」的連結（#11）。不開視窗、不連網路。"""
import io
import time
import unittest
from unittest import mock

from kit_test_env import Base, usage

import accounts
import app
import i18n
from services import SERVICES, NotLoggedIn, NotReady

MUSE = SERVICES[0]


class FrontTest(unittest.TestCase):
    def test_new_window_is_brought_to_front_when_it_appears(self):
        """點圖示：視窗過一下才出來，出來就帶到前面（不然只在工作列閃）"""
        with mock.patch.object(app, "find_app_window", side_effect=[None, None, 7]), \
                mock.patch.object(app, "bring_to_front", return_value=True) as front:
            self.assertTrue(app.front_app_window(5))
        front.assert_called_once_with(7)

    def test_gives_up_when_no_window(self):
        with mock.patch.object(app, "find_app_window", return_value=None), \
                mock.patch.object(app, "bring_to_front") as front:
            self.assertFalse(app.front_app_window(0.2))
        front.assert_not_called()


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

    def test_extra_tokens(self):
        """Muse 的額外符元（#7）：每週還有剩時多寫一句；每週用完就換成顯示額外的"""
        extra = {"left": 99, "tokens": 24_990_000_000}
        week = lambda left: {"status": "ok", "extra": extra,  # noqa: E731
                             "windows": [{"label": "每週", "remaining": left, "resets_at": self.now + 9e5}]}
        shown = app.describe(week(60), True, 0, self.now)
        self.assertEqual(shown["bar"], 60)
        self.assertIn("額外符元 249 億", shown["foot"])
        shown = app.describe(week(0), True, 0, self.now)
        self.assertEqual((shown["word"], shown["bar"], shown["spent"]), ("用額外符元", 99, False))
        self.assertIn("每週 0%", shown["foot"])
        self.assertIn("休息", app.describe(week(0), True, self.now + 900, self.now)["foot"])
        for lang, want in (("en", "24.9B"), ("de", "24,9 Mrd."), ("ja", "249億"), ("vi", "24,9 tỷ")):
            i18n._current = lang
            self.assertEqual(app.big_number(extra["tokens"]), want)

    def test_reading_extra_tokens(self):
        from services import muse
        body = ('{"usage":{"state":"METERED","percentUsed":100,"resetsAt":1798351776},"topupBalance":999654805,"topupTotal":1000000000,'
                '"topupRowValueLabel":"%s","topupEligible":%s}')
        label = "已使用 0%（剩餘 249 億個符元）".encode().decode("latin-1")
        self.assertEqual(muse.parse_usage(body % (label, "true"), "")["extra"], {"left": 100, "tokens": 24_900_000_000})
        self.assertEqual(muse.parse_extra(body % ("?", "true"))["tokens"], 999654805 * 25)
        self.assertIsNone(muse.parse_extra(body % (label, "false")))
        self.assertNotIn("extra", muse.parse_usage('{"percentUsed":37,"topupBalance":0,"topupTotal":0}', ""))

    def test_real_number_wins_over_a_limit_message(self):
        """被說額度用完、但讀到的還有剩：照實顯示，另外寫休息到什麼時候（#3）"""
        shown = app.describe(self.info(), True, self.now + 1800, self.now)
        self.assertEqual((shown["bar"], shown["spent"]), (60, False))
        self.assertIn("每週 60%", shown["foot"])
        self.assertIn("先休息到", shown["foot"])
        accounts.mark_spent("muse", 1)
        accounts.mark_spent("muse", 2)
        self.assertNotIn("muse", self.app.outlook(accounts.load_state(), self.now)["draw"])  # 不是「每個帳號都用完了」
        out = {"status": "ok", "windows": [{"label": "每週", "remaining": 2, "resets_at": self.now + 9999}]}
        self.assertTrue(app.describe(out, True, self.now + 9999, self.now)["spent"])  # 真的快沒了：照舊寫用完了

    def test_coming_back_reads_only_old_numbers(self):
        asked = []
        self.app._work = lambda: (asked.extend(self.app.queue), self.app.queue.clear())
        def look():
            self.app.handle("/api/refresh", {"old": True})
            self.app.worker and self.app.worker.join()
        self.state(60)
        look()
        self.assertEqual(asked, [])
        self.state(app.REFRESH_AFTER + 60)
        look()
        self.assertEqual(asked, [1, 2])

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


class UpdatedTest(Base):
    """懶人包更新了，正在跑的是舊版（#2）"""

    def setUp(self):
        super().setUp()
        i18n._current = "zh-TW"
        self.app = app.App(0, "t")
        self.app.server = mock.Mock()

    def look(self, stamp):
        with mock.patch.object(app, "code_stamp", return_value=stamp):
            self.app.look_for_new_code()
        return self.app.snapshot()["stale"]

    def test_said_only_when_the_files_stopped_changing(self):
        self.assertEqual(self.look(app.CODE), "")
        self.assertEqual(self.look("half"), "")
        self.assertEqual(self.look("new"), "")
        self.assertEqual(self.look("new"), "ready")
        self.app.flow = mock.Mock(results={}, phase="waiting", account=1, started=0, message="", new=True)
        self.assertEqual(self.look("new"), "busy")
        self.app.flow = None
        self.assertEqual(self.look(app.CODE), "")  # 試用不過，換回來了

    def test_check_for_updates(self):
        """「檢查更新」（#4）：結果寫在關於裡；換好了馬上可以按「換成新版」"""
        def check(out, stamp=app.CODE):
            with mock.patch.object(app, "run_kit", return_value=(0, out, "")) as kit, \
                    mock.patch.object(app, "code_stamp", return_value=stamp), \
                    mock.patch.object(app.threading, "Thread", side_effect=lambda target, daemon: mock.Mock(start=target)):
                self.app.handle("/api/update", {})
                kit.assert_called_once()
            snap = self.app.snapshot()
            return snap["update"]["state"], snap["stale"]
        self.assertEqual(check('{"state": "latest", "version": "1.0.0"}\n'), ("latest", ""))
        self.assertEqual(check('{"state": "git", "version": "9.0.0"}'), ("git", ""))
        self.assertEqual(check("壞掉了"), ("later", ""))
        self.assertEqual(check('{"state": "updated", "version": "9.0.0"}', "new"), ("updated", "ready"))
        self.app.update = {"state": "checking", "version": ""}
        with mock.patch.object(app, "run_kit") as kit:  # 按兩次只檢查一次
            self.app.handle("/api/update", {})
            kit.assert_not_called()

    def test_restart_hands_over_or_stays(self):
        with mock.patch.object(app, "new_app_works", return_value=False), mock.patch.object(app, "start_next") as start:
            self.assertFalse(self.app.handle("/api/restart", {})["ok"])
            start.assert_not_called()
        self.app.picking = True
        self.assertEqual(self.app.handle("/api/restart", {})["code"], "busy")
        self.assertEqual(self.app.handle("/api/quit", {})["code"], "busy")
        self.app.picking = False
        with mock.patch.object(app, "new_app_works", return_value=True), mock.patch.object(app, "start_next", return_value=True) as start, \
                mock.patch.object(app.threading, "Timer") as timer:
            self.assertTrue(self.app.handle("/api/restart", {})["ok"])
            start.assert_called_once_with(0, "t")
            timer.assert_called_once()

    def test_retire_only_an_older_program(self):
        app.HOME.mkdir(parents=True, exist_ok=True)
        self.addCleanup(app.APP_INFO.unlink, missing_ok=True)
        app.APP_INFO.write_text(app.json.dumps({"port": 1, "token": "x", "code": app.CODE}))
        with mock.patch.object(app.urllib.request, "build_opener") as opener:
            self.assertFalse(app.retire_old())
            opener.assert_not_called()

        def replies(*bodies):
            opened = mock.MagicMock()
            opened.return_value.open.return_value.__enter__.side_effect = [io.BytesIO(b) for b in bodies]
            return opened
        app.APP_INFO.write_text(app.json.dumps({"port": 1, "token": "x"}))  # 1.9.0 以前
        for state, want in (({"jobs": {"draw": None}}, True), ({"jobs": {"draw": {"phase": "running"}}}, False),
                            ({"jobs": {}, "flow": {"phase": "waiting"}}, False)):
            with self.subTest(state), mock.patch.object(app.urllib.request, "build_opener",
                                                        replies(app.json.dumps(state).encode(), b'{"ok": true}')):
                self.assertEqual(app.retire_old(), want)


class ClosedTest(Base):
    """什麼時候當作視窗關了、程式自己結束（#6）"""
    def closed(self, quiet, there, bye=None, chrome=None):
        a, now = app.App(0, "t"), time.time()
        a.last_seen = now - quiet
        a.bye_at = now - bye if bye is not None else 0.0
        a.chrome = mock.Mock(poll=lambda: chrome)
        with mock.patch.object(app, "find_app_window", return_value=1 if there else None):
            return a.closed(now, chrome is not None)

    def test_frozen_window_in_the_background_is_not_closed(self):
        self.assertFalse(self.closed(app.IDLE_EXIT * 100, True))
        self.assertFalse(self.closed(30, True, bye=20))

    def test_closed_window_ends_the_program(self):
        self.assertTrue(self.closed(app.IDLE_EXIT + 1, False))
        self.assertTrue(self.closed(20, False, bye=10))
        self.assertTrue(self.closed(6, True, chrome=0))  # 我們開的 Chrome 結束了

    def test_short_silence_is_nothing(self):
        self.assertFalse(self.closed(60, False))
        self.assertFalse(self.closed(2, False, bye=2))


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
