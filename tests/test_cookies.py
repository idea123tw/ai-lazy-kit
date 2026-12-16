"""讀登入狀態：Google 每個網站各有一個同名的 cookie，要拿對網站的那個；Gemini 沒登入也連得上，不能說成登入成功。

不連網路、不開 Chrome。
"""
import asyncio
import sys
import types
import unittest
from unittest import mock

import kit_test_env  # noqa: F401  先設好暫存的資料夾

from chrome_login import pick_cookies
from services import gemini
from services.base import NotLoggedIn


def cookie(name: str, value: str, domain: str) -> dict:
    return {"name": name, "value": value, "domain": domain}


class PickCookiesTest(unittest.TestCase):
    GOOGLE = [cookie("SID", "shared", ".google.com"), cookie("OSID", "gem", "gemini.google.com"),
              cookie("OSID", "nblm", "notebooklm.google.com"), cookie("OSID", "nb", "notebook.google.com")]

    def test_the_sites_own_cookie_wins_in_any_order(self):
        for cookies in (self.GOOGLE, self.GOOGLE[::-1]):
            self.assertEqual(pick_cookies(cookies, "gemini.google.com"), {"SID": "shared", "OSID": "gem"})
            self.assertEqual(pick_cookies(cookies, "notebooklm.google.com"), {"SID": "shared", "OSID": "nblm"})

    def test_a_longer_name_is_not_the_same_site(self):
        cookies = [cookie("A", "right", ".muse.ai"), cookie("A", "wrong", ".notmuse.ai")]
        self.assertEqual(pick_cookies(cookies, "muse.ai"), {"A": "right"})


class GeminiSignedOutTest(unittest.TestCase):
    def open(self, status: str):
        closed = []

        class Client:
            account_status = types.SimpleNamespace(name=status)

            def __init__(self, *a):
                pass

            async def init(self, **k):
                pass

            async def close(self):
                closed.append(1)

        lib = types.ModuleType("gemini_webapi")
        lib.GeminiClient, lib.set_log_level = Client, lambda level: None
        errors = types.ModuleType("gemini_webapi.exceptions")
        errors.AuthError = type("AuthError", (Exception,), {})
        with mock.patch.dict(sys.modules, {"gemini_webapi": lib, "gemini_webapi.exceptions": errors}), \
                mock.patch.object(gemini, "read_cookies", return_value={"__Secure-1PSID": "x"}):
            return asyncio.run(gemini.open_client(1)), closed

    def test_guest_connection_is_not_a_login(self):
        with self.assertRaises(NotLoggedIn):
            self.open("UNAUTHENTICATED")

    def test_signed_in(self):
        client, closed = self.open("AVAILABLE")
        self.assertEqual(client.account_status.name, "AVAILABLE")
        self.assertFalse(closed)


if __name__ == "__main__":
    unittest.main()
