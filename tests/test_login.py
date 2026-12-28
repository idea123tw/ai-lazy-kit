"""登入不要一直掉：身分一致（chrome_login.browser_identity、muse_identity.py）、Muse 換發的登入存回專用 Chrome（muse_session）、
不要每次都在背景開 Muse 網頁（VISIT_EVERY）、登入的事記在 login.log。不開 Chrome、不連網路。"""
import json
import shutil
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import kit_test_env  # noqa: F401  先換掉帳號資料夾

import accounts  # noqa: E402
import chrome_login  # noqa: E402
import login_pending  # noqa: E402
import muse_identity  # noqa: E402
from services import NotLoggedIn  # noqa: E402
from services import muse  # noqa: E402

HERE = Path(__file__).resolve().parent
URL = "https://muse.ai/api/auth/check"


class IdentityTest(unittest.TestCase):
    def test_sec_ch_ua_matches_real_chrome_159(self):
        """2026-12 實測 Chrome 159（Windows）送的"""
        self.assertEqual(chrome_login.sec_ch_ua(159), '"Google Chrome";v="159", "Not/A)Brand";v="8", "Chromium";v="159"')

    def test_identity_is_windows_chrome_of_this_version(self):
        chrome_login.browser_identity.cache_clear()
        try:
            with mock.patch.object(chrome_login, "find_chrome", return_value="chrome.exe"), \
                    mock.patch.object(chrome_login, "chrome_version", return_value=160):
                ident = chrome_login.browser_identity()
        finally:
            chrome_login.browser_identity.cache_clear()
        self.assertIn("Windows NT 10.0; Win64; x64", ident["ua"])
        self.assertIn("Chrome/160.0.0.0", ident["ua"])
        self.assertNotIn("Headless", ident["ua"])
        self.assertEqual(ident["headers"]["sec-ch-ua-platform"], '"Windows"')
        self.assertIn('"Google Chrome";v="160"', ident["headers"]["sec-ch-ua"])

    def test_no_chrome_no_identity(self):
        chrome_login.browser_identity.cache_clear()
        try:
            with mock.patch.object(chrome_login, "find_chrome", side_effect=chrome_login.LoginError("找不到 Chrome")):
                self.assertIsNone(chrome_login.browser_identity())
        finally:
            chrome_login.browser_identity.cache_clear()


class ParseSetCookieTest(unittest.TestCase):
    NOW = 1_800_000_000.0

    def parse(self, line, url=URL):
        return chrome_login.parse_set_cookie(line, url, now=self.NOW)

    def test_domain_cookie_with_max_age(self):
        c = self.parse("hatch_sess=NEW; Domain=.muse.ai; Path=/; Max-Age=2592000; Secure; HttpOnly; SameSite=Lax")
        self.assertEqual(c, {"name": "hatch_sess", "value": "NEW", "url": URL, "path": "/", "domain": ".muse.ai",
                             "expires": self.NOW + 2592000, "secure": True, "httpOnly": True, "sameSite": "Lax"})

    def test_host_only_cookie_and_default_path(self):
        """沒寫 Domain：只給這個網站（不加 domain）；沒寫 Path：網址的資料夾"""
        c = self.parse("x=1; Secure")
        self.assertNotIn("domain", c)
        self.assertEqual(c["path"], "/api/auth")
        self.assertNotIn("expires", c)  # 工作階段 cookie

    def test_expires_date_and_max_age_wins(self):
        c = self.parse("a=1; Expires=Tue, 19 Jan 2027 07:54:00 GMT")
        self.assertEqual(time.strftime("%Y-%m-%d %H:%M", time.gmtime(c["expires"])), "2027-01-19 07:54")
        c = self.parse("a=1; Expires=Tue, 19-Jan-2027 07:54:00 GMT; Max-Age=60")
        self.assertEqual(c["expires"], self.NOW + 60)

    def test_deleting_is_expired(self):
        self.assertLess(self.parse("hatch_sess=; Max-Age=0; Path=/")["expires"], self.NOW)
        self.assertLess(self.parse("hatch_sess=deleted; Expires=Thu, 01 Jan 1970 00:00:01 GMT")["expires"], self.NOW)

    def test_other_site_domain_is_refused(self):
        self.assertIsNone(self.parse("a=1; Domain=facebook.com"))
        self.assertIsNotNone(self.parse("a=1; Domain=muse.ai", "https://api.muse.ai/x"))

    def test_garbage(self):
        self.assertIsNone(self.parse("no-equals-sign"))
        self.assertIsNone(self.parse("=value"))

    def test_default_path(self):
        for url, path in (("https://muse.ai/", "/"), ("https://muse.ai/api", "/"), ("https://muse.ai/api/auth/check", "/api/auth"),
                          ("https://muse.ai", "/")):
            self.assertEqual(chrome_login.default_path(url), path, url)


class FakeResponse:
    def __init__(self, url, cookies):
        self.url, self.history = url, []
        self.headers = types.SimpleNamespace(get_list=lambda key: list(cookies) if key == "set-cookie" else [])


class MuseIdentityTest(unittest.TestCase):
    """muse_identity.install() 在 curl_cffi 這一層換身分、記 Set-Cookie（用假的 curl_cffi）"""

    def setUp(self):
        self.sent = []
        sent = self.sent

        class Session:
            def request(self, method, url, **kwargs):
                sent.append(("http", url, kwargs.get("headers")))
                return FakeResponse(url, ["hatch_sess=NEW; Path=/; Max-Age=60"] if "auth" in url else [])

        class WebSocket:
            def connect(self, url, **kwargs):
                sent.append(("ws", url, kwargs.get("headers")))

        requests_mod = types.ModuleType("curl_cffi.requests")
        requests_mod.Session, requests_mod.WebSocket = Session, WebSocket
        self.modules = mock.patch.dict(sys.modules, {"curl_cffi": types.ModuleType("curl_cffi"),
                                                     "curl_cffi.requests": requests_mod})
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.Session, self.WebSocket = Session, WebSocket
        self.sink = kit_test_env.HOME / f"sink-{id(self)}.jsonl"
        self.addCleanup(self.sink.unlink, missing_ok=True)

    def env(self, **values):
        return mock.patch.dict("os.environ", values)

    def test_headers_replaced_and_cookies_recorded(self):
        headers = {"sec-ch-ua-platform": '"Windows"', "sec-ch-ua": '"Google Chrome";v="159"'}
        with self.env(AI_KIT_MUSE_UA="UA-WIN", AI_KIT_MUSE_HEADERS=json.dumps(headers), AI_KIT_COOKIE_SINK=str(self.sink)):
            self.assertEqual(muse_identity.install(), ["identity", "cookies"])
        mac = {"User-Agent": "Mac Chrome 153", "Sec-CH-UA-Platform": '"macOS"', "Cookie": "hatch_sess=OLD"}
        self.Session().request("POST", URL, headers=mac)
        self.Session().request("GET", "https://muse.ai/api/session")
        self.WebSocket().connect("wss://hatch.metaaivm.com/v1/noise")
        for kind, url, sent in self.sent:
            self.assertEqual(sent["User-Agent"], "UA-WIN", url)
            self.assertEqual(sent["sec-ch-ua-platform"], '"Windows"', url)
            self.assertNotIn("Sec-CH-UA-Platform", sent)  # 不分大小寫換掉，不會兩個都送
        self.assertEqual(self.sent[0][2]["Cookie"], "hatch_sess=OLD")  # 其他標頭照舊
        lines = [json.loads(x) for x in self.sink.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(lines, [{"url": URL, "set_cookie": ["hatch_sess=NEW; Path=/; Max-Age=60"]}])

    def test_nothing_set_nothing_installed(self):
        with self.env(AI_KIT_MUSE_UA="", AI_KIT_MUSE_HEADERS="", AI_KIT_COOKIE_SINK=""):
            self.assertEqual(muse_identity.install(), [])
        self.Session().request("GET", URL, headers={"User-Agent": "Mac"})
        self.assertEqual(self.sent[0][2], {"User-Agent": "Mac"})

    def test_no_curl_cffi_still_runs(self):
        with mock.patch.dict(sys.modules, {"curl_cffi.requests": None}), self.env(AI_KIT_MUSE_UA="UA"):
            self.assertEqual(muse_identity.install(), [])


# 假的 muse-cli：印出它讀到的 cookies.txt 和身分；參數 renew 的話，照 muse_identity 的格式記一筆 Muse 換發的 hatch_sess
FAKE_CLI = """
import json, os, sys
from pathlib import Path
home = Path(os.environ["HOME"])
print("cookies=" + (home / ".config" / "muse-cli" / "cookies.txt").read_text(encoding="utf-8").strip())
print("ua=" + os.environ.get("AI_KIT_MUSE_UA", ""))
if "renew" in sys.argv:
    with open(os.environ["AI_KIT_COOKIE_SINK"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"url": "https://muse.ai/api/auth/check", "set_cookie": [
            "hatch_sess=NEW; Domain=.muse.ai; Path=/; Max-Age=2592000; Secure; HttpOnly",
            "evil=1; Domain=facebook.com"]}) + "\\n")
SWAP = ["hatch_sess=; Path=/; Max-Age=0", "hatch_sess=SWAPPED; Domain=.muse.ai; Path=/; Max-Age=2592000"]
for mode, lines in (("swap", SWAP), ("swap_reverse", SWAP[::-1])):
    if mode in sys.argv:
        with open(os.environ["AI_KIT_COOKIE_SINK"], "a", encoding="utf-8") as f:
            f.write(json.dumps({"url": "https://muse.ai/api/session", "set_cookie": lines}) + "\\n")
if "logout" in sys.argv:
    with open(os.environ["AI_KIT_COOKIE_SINK"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"url": "https://muse.ai/api/session", "set_cookie": ["hatch_sess=; Domain=.muse.ai; Path=/; Max-Age=0"]}) + "\\n")
"""


class MuseSessionTest(kit_test_env.Base):
    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.fake = kit_test_env.HOME / "fake_cli_login.py"
        self.fake.write_text(FAKE_CLI, encoding="utf-8")
        accounts.LOGIN_LOG.unlink(missing_ok=True)
        self.saved = []
        self.reads = []
        patches = [
            mock.patch.object(muse, "read_cookies", side_effect=self.read_cookies),
            mock.patch.object(muse, "save_cookies", side_effect=lambda n, cookies: self.saved.append((n, cookies))),
            mock.patch.object(muse, "browser_identity", return_value={"ua": "UA-WIN", "headers": {"sec-ch-ua-platform": '"Windows"'}}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.jar = {"hatch_sess": "OLD", "datr": "D"}

    def read_cookies(self, url, keep, account, visit=True):
        self.reads.append(visit)
        return dict(self.jar)

    def run_cli(self, *argsets):
        outs = []
        with muse.use_command([sys.executable, str(self.fake)], 30):
            with muse.muse_session(1) as run:
                for args in argsets:
                    outs.append(run(list(args), capture=True, echo=False)[1])
        return outs

    def log(self) -> str:
        return accounts.LOGIN_LOG.read_text(encoding="utf-8") if accounts.LOGIN_LOG.exists() else ""

    def test_renewed_login_used_next_and_saved_to_chrome(self):
        first, second = self.run_cli(["renew"], ["status"])
        self.assertIn("cookies=hatch_sess=OLD; datr=D", first)
        self.assertIn("ua=UA-WIN", first)
        self.assertIn("cookies=hatch_sess=NEW; datr=D", second)  # 同一段的下一個指令就用新的
        [(account, cookies)] = self.saved
        self.assertEqual(account, 1)
        self.assertEqual([(c["name"], c["value"], c["domain"]) for c in cookies], [("hatch_sess", "NEW", ".muse.ai")])
        self.assertIn("Muse 換發了 hatch_sess", self.log())
        self.assertNotIn("NEW", self.log())  # 紀錄裡沒有 cookie 的內容

    def test_nothing_renewed_nothing_saved(self):
        self.run_cli(["status"])
        self.assertEqual(self.saved, [])
        self.assertEqual(self.log(), "")

    def test_muse_logging_out_is_mirrored(self):
        """Muse 叫我們刪掉登入：專用 Chrome 也刪掉（跟瀏覽器一樣），記下來"""
        _, second = self.run_cli(["logout"], ["status"])
        self.assertNotIn("hatch_sess", second)
        [(_, [cookie])] = self.saved
        self.assertLess(cookie["expires"], time.time())
        self.assertIn("Muse 刪掉了 hatch_sess", self.log())

    def test_delete_one_copy_and_renew_another_in_either_order(self):
        """2026-12 實測 Muse 的做法：刪掉「只給 muse.ai」的那份、換發「給整個 .muse.ai」的那份，同名。
        先刪後換、先換後刪都一樣：還有一份有效的就是換發，不是登出"""
        for mode in ("swap", "swap_reverse"):
            with self.subTest(mode):
                self.saved.clear()
                accounts.LOGIN_LOG.unlink(missing_ok=True)
                _, second = self.run_cli([mode], ["status"])
                self.assertIn("cookies=hatch_sess=SWAPPED; datr=D", second)
                [(_, cookies)] = self.saved
                self.assertEqual(sorted((c["name"], c.get("domain", "muse.ai"), c["value"]) for c in cookies),
                                 [("hatch_sess", ".muse.ai", "SWAPPED"), ("hatch_sess", "muse.ai", "")])
                self.assertIn("Muse 換發了 hatch_sess（", self.log())
                self.assertNotIn("刪掉", self.log())

    def test_save_failure_is_logged_not_raised(self):
        muse.save_cookies.side_effect = chrome_login.WindowOpen("專用的 Chrome 視窗還開著")
        self.run_cli(["renew"])
        self.assertIn("沒能存回專用 Chrome：專用的 Chrome 視窗還開著", self.log())
        self.assertEqual(login_pending.load(1), [])  # 使用者正在登入：之後不能拿舊的蓋掉新的

    @unittest.skipUnless(sys.platform == "win32", "Windows 的加密")
    def test_failed_save_is_kept_encrypted_and_saved_next_time(self):
        """Chrome 開不起來（#9）：新的登入先加密收好，下次用這個帳號之前存回去，不會丟掉"""
        muse.save_cookies.side_effect = chrome_login.LoginError("Chrome 開不起來")
        self.run_cli(["renew"])
        self.assertIn("沒能存回專用 Chrome（先收好，下次再存）", self.log())
        names = [c["name"] for c in login_pending.load(1)]
        self.assertIn("hatch_sess", names)
        raw = login_pending._file(1).read_bytes()
        for c in login_pending.load(1):
            self.assertNotIn(c["name"].encode(), raw)
        done = []
        muse.save_cookies.side_effect = lambda n, cookies: done.append((n, [c["name"] for c in cookies]))
        muse.save_pending(1)
        self.assertEqual(done, [(1, names)])
        self.assertEqual(login_pending.load(1), [])

    @unittest.skipUnless(sys.platform == "win32", "Windows 的加密")
    def test_pending_login_is_dropped_when_refused_or_too_old(self):
        login_pending.keep(1, [{"name": "a", "value": "b"}])
        muse.save_cookies.side_effect = chrome_login.Refused("不接受")
        muse.save_pending(1)
        self.assertEqual(login_pending.load(1), [])
        login_pending.keep(1, [{"name": "a", "value": "b"}])
        with mock.patch("login_pending.time.time", return_value=time.time() + login_pending.MAX_AGE + 60):
            self.assertEqual(login_pending.load(1), [])

    def test_opens_muse_page_at_most_every_6_hours(self):
        self.run_cli(["status"])
        self.run_cli(["status"])
        self.assertEqual(self.reads, [True, False])

    def test_missing_login_tries_opening_the_page_then_says_not_logged_in(self):
        accounts.mark_visit("muse", 1)
        self.jar = {"datr": "D"}
        with self.assertRaises(NotLoggedIn):
            self.run_cli(["status"])
        self.assertEqual(self.reads, [False, True])


class LoginLogTest(kit_test_env.Base):
    def setUp(self):
        super().setUp()
        accounts.LOGIN_LOG.unlink(missing_ok=True)

    def test_only_changes_are_logged(self):
        accounts.record_login("muse", 1, True)
        accounts.record_login("muse", 1, True)
        self.assertFalse(accounts.LOGIN_LOG.exists())
        accounts.record_login("muse", 1, False)
        accounts.record_login("muse", 1, True)
        lines = accounts.LOGIN_LOG.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("muse 帳號 1：檢查：沒有登入（上次檢查", lines[0])
        self.assertIn("檢查：有登入了", lines[1])

    def test_big_log_keeps_the_newer_half(self):
        with mock.patch.object(accounts, "LOGIN_LOG_MAX", 2000):
            for i in range(100):
                accounts.note_login("muse", 1, f"第 {i} 件事")
        text = accounts.LOGIN_LOG.read_text(encoding="utf-8")
        self.assertIn("第 99 件事", text)
        self.assertNotIn("第 0 件事", text)


class FakeProc:
    def __init__(self, exits: bool):
        self.exits, self.killed = exits, False

    def poll(self):
        return 0 if self.exits or self.killed else None

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        if self.poll() is None:
            raise chrome_login.subprocess.TimeoutExpired("chrome", timeout)
        return 0


class StartChromeTest(unittest.TestCase):
    """背景的 Chrome 開不起來（#9）：再試一次；真的是視窗開著才說視窗開著"""

    def setUp(self):
        self.folder = accounts.profile(7)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        for name, value in (("START_WAIT", 0.5), ("browser_identity", lambda: None)):
            p = mock.patch.object(chrome_login, name, value)
            p.start()
            self.addCleanup(p.stop)

    def start(self, *runs, in_use=False):
        """runs：每次開 Chrome 會怎樣（"ok" 寫好 port、"slow" 一直沒好、"exit" 馬上結束）"""
        runs, procs = list(runs), []

        def popen(cmd, **kw):
            run = runs.pop(0)
            if run == "ok":
                (self.folder / "DevToolsActivePort").write_text("4567\n/devtools/browser/x")
            procs.append(FakeProc(run == "exit"))
            return procs[-1]
        with mock.patch.object(chrome_login.subprocess, "Popen", popen), \
                mock.patch.object(chrome_login, "folder_in_use", return_value=in_use):
            try:
                return chrome_login._start_chrome("chrome.exe", self.folder, 7, "about:blank")[1], procs
            except chrome_login.LoginError as e:
                return e, procs

    def test_slow_start_is_retried(self):
        port, procs = self.start("slow", "ok")
        self.assertEqual(port, "4567")
        self.assertTrue(procs[0].killed)

    def test_gives_up_after_two(self):
        error, procs = self.start("slow", "exit")
        self.assertIsInstance(error, chrome_login.LoginError)
        self.assertNotIsInstance(error, chrome_login.WindowOpen)
        self.assertEqual(len(procs), 2)

    def test_window_open_only_when_profile_is_locked(self):
        with mock.patch.object(chrome_login, "_browsers_using", return_value=[{"pid": 1, "headless": False, "ports": []}]):
            error, procs = self.start("exit", in_use=True)
        self.assertIsInstance(error, chrome_login.WindowOpen)
        self.assertEqual(len(procs), 1)

    def test_leftover_is_closed_then_started(self):
        """看不到的背景 Chrome 留著：關掉再開，不說視窗還開著"""
        with mock.patch.object(chrome_login, "close_leftover", return_value=True) as close:
            port, _ = self.start("exit", "ok", in_use=True)
        self.assertEqual(port, "4567")
        close.assert_called_with(self.folder)

    def leftover(self, browsers, frees_after):
        """browsers：查到誰在用；frees_after：第幾次看的時候已經放開了"""
        looks, closed, killed = [], [], []

        def in_use(_):
            looks.append(1)
            return not killed and len(looks) <= frees_after
        with mock.patch.object(chrome_login, "folder_in_use", in_use), \
                mock.patch.object(chrome_login, "_browsers_using", return_value=browsers), \
                mock.patch.object(chrome_login, "_close_browser", closed.append), \
                mock.patch.object(chrome_login, "LEFTOVER_WAIT", 0.3), \
                mock.patch.object(chrome_login, "note_login"), \
                mock.patch.object(chrome_login.subprocess, "run", lambda cmd, **kw: killed.append(cmd[-1])):
            return chrome_login.close_leftover(self.folder), closed, killed

    def test_leftover_closes_itself_when_asked(self):
        self.assertEqual(self.leftover([{"pid": 5, "headless": True, "ports": ["99"]}], 2), (True, ["99"], []))

    def test_leftover_is_killed_when_it_does_not_close(self):
        self.assertEqual(self.leftover([{"pid": 5, "headless": True, "ports": []}], 999), (True, [], ["5"]))

    def test_visible_window_is_never_closed(self):
        both = [{"pid": 5, "headless": True, "ports": ["99"]}, {"pid": 6, "headless": False, "ports": []}]
        self.assertEqual(self.leftover(both, 999), (False, [], []))
        self.assertEqual(self.leftover(None, 999), (False, [], []))  # 查不到是誰：不要亂關

    def test_only_this_folder_matches(self):
        """.ai-chrome 和 .ai-chrome-4 不能搞混；路徑有空格也認得"""
        base = self.folder.parent / "a b"
        rows = [{"pid": 1, "cmd": f'"chrome.exe" --headless=new "--user-data-dir={base}"', "ports": [7]},
                {"pid": 2, "cmd": f'"chrome.exe" --headless=new --user-data-dir="{base}-4" --restart', "ports": []},
                {"pid": 3, "cmd": f'"chrome.exe" --user-data-dir="{base}"', "ports": []}]
        done = mock.Mock(stdout=json.dumps(rows).encode(), returncode=0)
        with mock.patch.object(chrome_login.subprocess, "run", return_value=done):
            self.assertEqual(chrome_login._browsers_using(base), [{"pid": 1, "headless": True, "ports": ["7"]},
                                                                  {"pid": 3, "headless": False, "ports": []}])

    def test_chrome_not_answering_is_not_a_crash(self):
        """Chrome 開好了但沒回應：LoginError（換下一個帳號），不是整個停掉"""
        for error in (chrome_login.websocket.WebSocketTimeoutException("Connection timed out"), ConnectionResetError()):
            with mock.patch.object(chrome_login, "find_chrome", return_value="chrome.exe"), \
                    mock.patch.object(chrome_login, "chrome_policy_block", return_value=None), \
                    mock.patch.object(chrome_login, "_start_chrome", return_value=(FakeProc(True), "1")), \
                    mock.patch.object(chrome_login, "_close_browser"):
                with self.assertRaises(chrome_login.LoginError) as got:
                    with chrome_login._debug_chrome(7, "about:blank"):
                        raise error
            self.assertNotIsInstance(got.exception, chrome_login.WindowOpen)

    def test_half_written_port_is_not_read(self):
        f = self.folder / "DevToolsActivePort"
        self.assertEqual(chrome_login._read_port(f), "")
        f.write_text("")
        self.assertEqual(chrome_login._read_port(f), "")


if __name__ == "__main__":
    unittest.main()
