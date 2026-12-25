"""看得到登入的是誰、擋下重複登入、單獨登出（#1）。不開 Chrome、不連網路。"""
import contextlib
import json
import time
from unittest import mock

from kit_test_env import Base

import accounts
import app
import chrome_login
import i18n
import runner
import services
from locks import file_lock
from services import muse

MUSE, GEMINI = services.get("muse"), services.get("gemini")


class SameAccountTest(Base):
    def setUp(self):
        super().setUp()
        self.make_accounts(1, 2, 3)
        for n, vm in ((1, "vm-a"), (2, "vm-b"), (3, "vm-b")):
            accounts.save_identity("muse", n, vm)

    def test_later_one_is_the_duplicate_and_not_used(self):
        self.assertEqual([accounts.same_as("muse", n) for n in (1, 2, 3)], [None, None, 2])
        self.assertEqual(accounts.twins("muse", 2), [3])
        self.assertEqual(self.order(), [1, 2])
        self.assertEqual(self.order("gemini"), [1, 2, 3])  # 只有 Muse 重複，Gemini 照用

    def test_only_a_code_is_stored(self):
        self.assertNotIn("vm-b", json.dumps(accounts.load_state()))

    def test_comes_back_when_the_first_is_signed_out_or_disabled(self):
        accounts.record_login("muse", 2, False)
        self.assertIsNone(accounts.same_as("muse", 3))
        self.assertIn(3, self.order())
        accounts.record_login("muse", 2, True)
        self.assertEqual(accounts.same_as("muse", 3), 2)
        accounts.set_disabled(2, True)
        self.assertEqual(self.order(), [1, 3])

    def test_notebooklm_follows_the_google_login(self):
        for n in (1, 2):
            accounts.save_identity("gemini", n, "user@example.com")
        self.assertEqual(accounts.account_groups("notebooklm", None, "gemini")[0], [1, 3])

    def test_check_says_so(self):
        said = []
        with mock.patch.object(type(MUSE), "check", return_value=services.Check("ok")):
            runner.check(MUSE, said.append)
        self.assertEqual(len([s for s in said if "重複登入" in s]), 1)


class WhoTest(Base):
    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.opened = []

    def reader(self, vm, pages):
        def read(js, url=None, wait=0):
            if url is None:
                return vm
            self.opened.append(url)
            return pages.get(url, "")
        return read

    def test_email_read_once_until_the_account_changes(self):
        second = {muse.META_PAGES[1]: "a@example.com"}
        muse.remember_identity(self.reader("vm-a", second), 1)
        self.assertEqual(services.logins(1), [("Muse", "a@example.com")])
        self.assertEqual(len(self.opened), 2)
        muse.remember_identity(self.reader("vm-a", second), 1)
        self.assertEqual(len(self.opened), 2)  # 知道了就不再開 Meta 的網頁
        muse.remember_identity(self.reader("vm-b", {muse.META_PAGES[0]: "b@example.com"}), 1)
        self.assertEqual(services.logins(1), [("Muse", "b@example.com")])

    def test_not_found_is_tried_once_a_day(self):
        for _ in range(3):
            muse.remember_identity(self.reader("vm-a", {}), 1)
        self.assertEqual(len(self.opened), 2)

    def test_muse_not_answering_keeps_what_we_know(self):
        accounts.save_identity("muse", 1, "vm-a")
        accounts.save_who("muse", 1, "a@example.com")
        muse.remember_identity(self.reader(None, {}), 1)
        self.assertEqual(accounts.who_of("muse", 1), "a@example.com")


class SignOutTest(Base):
    def setUp(self):
        super().setUp()
        self.make_accounts(1, 2)
        for svc in ("muse", "gemini"):
            accounts.save_identity(svc, 2, svc)
            accounts.save_who(svc, 2, f"{svc}@example.com")
            accounts.record_login(svc, 2, True)

    def test_only_that_service(self):
        with mock.patch.object(chrome_login, "sign_out") as clear:
            self.assertIsNone(runner.sign_out(MUSE, 2))
        self.assertEqual(clear.call_args.args[0], 2)
        self.assertEqual(services.logins(2), [("Google", "gemini@example.com")])
        self.assertTrue(accounts.known_no_login("muse", 2))
        self.assertFalse(accounts.known_no_login("gemini", 2))

    def test_problems_change_nothing(self):
        for error, code in ((chrome_login.WindowOpen("x"), "open"), (chrome_login.LoginError("x"), "failed")):
            with mock.patch.object(chrome_login, "sign_out", side_effect=error):
                self.assertEqual(runner.sign_out(MUSE, 2), code)
        self.assertEqual(accounts.who_of("muse", 2), "muse@example.com")

    def test_busy_drawing_is_left_alone(self):
        with file_lock(runner._account_lock(MUSE, 2)), mock.patch.object(chrome_login, "sign_out") as clear:
            self.assertEqual(runner.sign_out(MUSE, 2), "busy")
        clear.assert_not_called()

    def test_clears_only_matching_sites(self):
        jar = [{"name": n, "domain": d, "path": "/"} for n, d in (
            ("hatch_sess", ".muse.ai"), ("one", "muse.ai"), ("m", ".auth.meta.com"), ("SID", ".google.com"),
            ("tw", ".google.com.tw"), ("x", "notmuse.ai"), ("y", "google.evil.example"))]

        class Session:
            def __init__(self, url): pass
            def close(self): pass

            def call(self, method, params=None, **kw):
                if method == "Network.deleteCookies":
                    jar[:] = [c for c in jar if (c["name"], c["domain"]) != (params["name"], params["domain"])]
                return {"cookies": list(jar)} if method == "Storage.getCookies" else {}

        page = json.dumps([{"type": "page", "webSocketDebuggerUrl": "ws://x"}]).encode()
        with mock.patch.object(chrome_login, "_debug_chrome", lambda *a: contextlib.nullcontext("1")), \
                mock.patch.object(chrome_login, "_Session", Session), \
                mock.patch.object(chrome_login.urllib.request, "urlopen",
                                  lambda *a, **k: contextlib.closing(__import__("io").BytesIO(page))):
            chrome_login.sign_out(2, MUSE.login_sites, MUSE.login_origins)
            self.assertEqual([c["name"] for c in jar], ["SID", "tw", "x", "y"])
            chrome_login.sign_out(2, GEMINI.login_sites, GEMINI.login_origins)
            self.assertEqual([c["name"] for c in jar], ["x", "y"])


class FlowTest(Base):
    """登入視窗關掉之後：跟別的帳號是同一個就停在「已經登入過了」"""

    def setUp(self):
        super().setUp()
        i18n._current = "zh-TW"
        self.make_accounts(1, 2)
        accounts.save_identity("muse", 1, "vm-a")
        self.app = app.App(0, "t")
        self.flow = self.app.flow = app.Flow(2, True)

    def finish_login(self, vm, gemini="no_login"):
        def read(n):
            accounts.save_identity("muse", n, vm)
            return {"muse": {"status": "ok"}, "gemini": {"status": gemini}}
        self.flow.opened = time.time() - 20
        with mock.patch.object(self.app, "read_account", read), mock.patch.object(app, "in_use", return_value=False):
            self.app._watch(self.flow, self.flow.gen)

    def test_another_account_is_fine(self):
        self.finish_login("vm-b")
        self.assertEqual(self.flow.phase, "ok")

    def test_same_account_is_stopped_and_can_be_dropped(self):
        self.finish_login("vm-a")
        self.assertEqual(self.flow.phase, "dup")
        self.assertIn("帳號 1", self.app.flow_view(accounts.load_state())["message"])
        with mock.patch.object(runner, "sign_out", return_value=None) as out, \
                mock.patch.object(app, "remove_account", return_value=None) as gone:
            self.assertTrue(self.app.login_action("drop", {})["ok"])
        out.assert_called_once()
        gone.assert_called_once_with(2)  # 新帳號什麼都沒剩：整個拿掉
        self.assertIsNone(self.app.flow)

    def test_dropping_keeps_the_other_login(self):
        self.finish_login("vm-a", gemini="ok")
        with mock.patch.object(runner, "sign_out", return_value=None), mock.patch.object(app, "remove_account") as gone:
            self.app.login_action("drop", {})
        gone.assert_not_called()
        self.assertEqual(self.flow.phase, "ok")

    def test_other_account_reopens_the_window(self):
        self.finish_login("vm-a")
        with mock.patch.object(runner, "sign_out", return_value=None), mock.patch.object(self.app, "_open_login") as opened:
            self.app.login_action("other", {})
        opened.assert_called_once()
        self.assertEqual(self.flow.phase, "waiting")

    def test_failed_sign_out_stays(self):
        self.finish_login("vm-a")
        with mock.patch.object(runner, "sign_out", return_value="open"):
            self.assertFalse(self.app.login_action("other", {})["ok"])
        self.assertEqual(self.flow.phase, "dup")
