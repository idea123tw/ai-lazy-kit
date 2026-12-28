"""挑帳號的規則（accounts.account_order、runner.refresh_stale）的單元測試。

執行（在懶人包資料夾）：
  uv run --with websocket-client python -m unittest discover -s tests -v

只用暫存資料夾，不會碰到真的專用 Chrome 身分、也不會開 Chrome。
"""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from kit_test_env import DAY, Base, usage

import accounts
import runner
from services import NotLoggedIn, NotReady, get


class OrderTest(Base):
    def test_not_used_yet_goes_by_remaining(self):
        self.make_accounts(1, 2)
        self.set_state(usage={"muse": {"1": usage(51), "2": usage(94)}})
        self.assertEqual(self.order(), [2, 1])

    def test_accounts_with_some_left_take_turns(self):
        """剩 94% 和 51% 都算有剩：最久沒用的先用，畫一張換一個"""
        self.make_accounts(1, 2)
        now = time.time()
        self.set_state(usage={"muse": {"1": usage(51), "2": usage(94)}})
        with mock.patch("accounts.time.time", return_value=now):
            accounts.mark_used("muse", 2)
        self.assertEqual(self.order(), [1, 2])
        with mock.patch("accounts.time.time", return_value=now + 60):
            accounts.mark_used("muse", 1)
        self.assertEqual(self.order(), [2, 1])

    def test_almost_out_waits_for_the_others(self):
        """剩不到 20% 的帳號：就算很久沒用，也排在有剩的後面"""
        self.make_accounts(1, 2, 3)
        now = time.time()
        self.set_state(usage={"muse": {"1": usage(10), "2": usage(60), "3": usage(15)}},
                       used={"muse": {"2": now, "3": now - 60}})
        self.assertEqual(self.order(), [2, 3, 1])

    def test_spent_after_almost_out_soonest_back_first(self):
        self.make_accounts(1, 2, 3, 4)
        now = time.time()
        self.set_state(usage={"muse": {"1": usage(10), "4": usage(0)}},
                       spent={"muse": {"2": now + 5 * DAY, "3": now + DAY}})
        # 1 快用完、還沒用完：在用完的前面；用完的照恢復時間（4 記下的用量是 0、沒有恢復時間的紀錄，排用完的第一個）
        self.assertEqual(self.order(), [1, 4, 3, 2])

    def test_unknown_remaining_counts_as_some_left(self):
        """不知道剩多少（沒查過、服務看不到用量）：當作有剩，跟其他有剩的輪流"""
        self.make_accounts(1, 2)
        self.set_state(usage={"muse": {"1": usage(80)}}, used={"muse": {"1": time.time()}})
        self.assertEqual(self.order(), [2, 1])

    def test_known_not_logged_in_goes_last(self):
        """沒登入的帳號（沒有用量紀錄、不知道剩多少）：以前排第一個，現在排最後"""
        self.make_accounts(1, 2, 3)
        now = time.time()
        self.set_state(usage={"muse": {"1": usage(51), "2": usage(94)}},
                       login={"muse": {"3": {"ok": False, "at": now}}},
                       spent={"muse": {"1": now + DAY}})
        self.assertEqual(self.order(), [2, 1, 3])

    def test_logged_in_again_comes_back(self):
        self.make_accounts(1, 3)
        self.set_state(usage={"muse": {"1": usage(51)}},
                       login={"muse": {"3": {"ok": False, "at": time.time() - 60}}})
        self.assertEqual(self.order(), [1, 3])
        accounts.record_login("muse", 3, True)
        self.assertEqual(self.order(), [3, 1])

    def test_usage_read_after_failed_login_means_logged_in(self):
        """登入失敗的紀錄比讀到的用量舊：之後讀得到用量，就是有登入了"""
        self.make_accounts(1)
        now = time.time()
        self.set_state(usage={"muse": {"1": usage(70, checked_at=now)}},
                       login={"muse": {"1": {"ok": False, "at": now - 60}}})
        self.assertFalse(accounts.known_no_login("muse", 1))

    def test_not_logged_in_is_per_service(self):
        self.make_accounts(1, 2)
        self.set_state(login={"gemini": {"1": {"ok": False, "at": time.time()}}})
        self.assertEqual(self.order("gemini"), [2, 1])
        self.assertEqual(self.order("muse"), [1, 2])

    def test_video_spent_is_separate(self):
        """影片次數用完只影響做影片，畫圖照常；輪流和登入看同一個服務"""
        self.make_accounts(1, 2)
        accounts.mark_spent("gemini:video", 1, until=time.time() + DAY)
        self.assertEqual(self.order("gemini"), [1, 2])
        self.assertEqual(self.order("gemini", "gemini:video"), [2, 1])
        accounts.mark_used("gemini", 1, "gemini:video")
        self.assertEqual(self.order("gemini", "gemini:video"), [2, 1])  # 用過了：輪到 2
        self.assertEqual(accounts.spent_until("gemini:video", 1), 0)  # 做成功就拿掉用完的紀錄

    def test_disabled_accounts_are_left_out(self):
        self.make_accounts(1, 2)
        accounts.set_disabled(1, True)
        self.assertEqual(self.order(), [2])

    def test_mark_used_records_login_and_clears_spent(self):
        self.make_accounts(1)
        accounts.mark_spent("muse", 1, until=time.time() + DAY)
        accounts.record_login("muse", 1, False)
        accounts.mark_used("muse", 1)
        state = accounts.load_state()
        self.assertEqual(accounts.spent_until("muse", 1, state), 0)
        self.assertTrue(accounts.last_login("muse", 1, state)["ok"])
        self.assertIn("1", state["used"]["muse"])

    # ----- 還有剩卻顯示「用完了」（#3） -----

    def test_limit_with_plenty_left_only_rests(self):
        self.make_accounts(1, 2)
        for service in ("muse", "gemini"):
            with self.subTest(service):
                self.set_state(usage={service: {"1": usage(98), "2": usage(50)}})
                for key in (service, "muse:video") if service == "muse" else (service,):
                    accounts.mark_spent(key, 1)
                    self.assertAlmostEqual(accounts.spent_until(key, 1), time.time() + accounts.REST, delta=5)
                self.assertEqual(self.order(service), [2, 1])  # 休息時還是先用別的

    def test_limit_when_really_out_waits_for_the_reset(self):
        self.make_accounts(1)
        out = usage(2)
        self.set_state(usage={"muse": {"1": out}})
        accounts.mark_spent("muse", 1)
        self.assertEqual(accounts.spent_until("muse", 1), out["windows"][0]["resets_at"])

    def test_limit_without_visible_usage_waits_until_tomorrow(self):
        self.make_accounts(1)
        self.set_state(usage={"gemini": {"1": usage(98)}})
        for key in ("gemini:video", "notebooklm"):  # 次數另外算、或看不到用量
            accounts.mark_spent(key, 1)
            self.assertEqual(accounts.spent_until(key, 1), accounts._tomorrow())

    def test_old_guess_of_midnight_is_dropped_when_there_is_plenty_left(self):
        self.make_accounts(1, 2)
        self.set_state(usage={"gemini": {"1": usage(98), "2": usage(0)}},
                       spent={"gemini": {"1": accounts._tomorrow(), "2": accounts._tomorrow()}})
        self.assertEqual(accounts.spent_until("gemini", 1), 0)
        self.assertEqual(accounts.spent_until("gemini", 2), accounts._tomorrow())

    def test_extra_tokens_are_used_after_the_weekly_ones(self):
        """每週用完、還有額外符元：照樣能用，排在每週還有剩的後面、真的用完的前面（#7）"""
        self.make_accounts(1, 2, 3, 4)
        extra = {"left": 99, "tokens": 24_900_000_000}
        self.set_state(usage={"muse": {"1": {**usage(0), "extra": extra}, "2": usage(60), "3": usage(10), "4": usage(0)}})
        self.assertEqual(accounts.account_groups("muse"), ([2, 3, 1], [4]))
        self.assertEqual(accounts.remaining(accounts.cached_usage("muse", 1)), 99)
        # 每週還有剩的：剩多少照每週的算
        self.assertEqual(accounts.remaining({**usage(60), "extra": extra}), 60)

    def test_old_spent_record_does_not_block_extra_tokens(self):
        self.make_accounts(1)
        full = {**usage(0), "extra": {"left": 99, "tokens": 10 ** 10}}
        reset = time.time() + 2 * 86400
        self.set_state(usage={"muse": {"1": full}}, spent={"muse": {"1": reset}})
        self.assertEqual(accounts.spent_until("muse", 1), 0)
        accounts.mark_spent("muse", 1)  # 還有額外的卻被說用完：只休息一下
        self.assertLess(accounts.spent_until("muse", 1), time.time() + accounts.REST + 5)
        self.assertGreater(accounts.spent_until("muse", 1), time.time())
        self.set_state(usage={"muse": {"1": usage(0)}}, spent={"muse": {"1": reset}})  # 沒有額外的：等每週恢復
        self.assertEqual(accounts.spent_until("muse", 1), reset)

    def test_record_is_kept_while_someone_is_reading_the_file(self):
        self.make_accounts(1)
        self.set_state(used={})
        reader = accounts.STATE.open(encoding="utf-8")
        threading.Timer(0.15, reader.close).start()
        accounts.record_login("muse", 1, False)
        self.assertTrue(accounts.known_no_login("muse", 1))

    def test_only_a_clear_statement_counts_as_limit(self):
        for text in ("您今天的圖片生成次數已達上限，請明天再試", "你的額度已經用完了", "已達到今日的使用上限", "今天無法再為你生成更多圖片",
                     "You've reached your daily limit for image generation.", "Usage limit reached", "quota exceeded",
                     "error: insufficient credits", "You have run out of credits", "rate_limit_exceeded", "今日额度不足",
                     "You've hit your weekly usage limit"):
            with self.subTest(text):
                self.assertTrue(accounts.looks_like_limit(text))
        for text in ("", "這張照片光線不足，我沒辦法畫", "檔案大小上限是 100 MB", "invalid token", "There is no limit to creativity!",
                     "I can't create images of real people.", '{"token": "x", "credit": "photo"}', "Photo credit: someone",
                     "我無法生成真實人物的圖片", "Limited edition poster"):
            with self.subTest(text):
                self.assertFalse(accounts.looks_like_limit(text))

    def test_what_was_said_is_logged(self):
        self.make_accounts(1)
        self.set_state(usage={"gemini": {"1": usage(98)}})
        accounts.note_limit("gemini", 1, accounts.limit_said("嗨。你今天的額度已經用完了。"))
        line = accounts.LIMIT_LOG.read_text(encoding="utf-8").splitlines()[-1]
        self.assertIn("gemini 帳號 1：被說額度用完（用量剩 98%）", line)
        self.assertIn("額度已經用完了", line)

    def test_legacy_spent_record_cleared(self):
        self.make_accounts(1)
        self.set_state(muse={"1": "2099-01-01"})
        self.assertGreater(accounts.spent_until("muse", 1), time.time())
        accounts.mark_used("muse", 1)
        self.assertEqual(accounts.spent_until("muse", 1), 0)

    def test_forget_clears_turns(self):
        self.make_accounts(1)
        accounts.mark_used("muse", 1)
        accounts.note_usage_failed("muse", 1)
        accounts.update_state(lambda s: accounts._forget(s, 1))
        state = accounts.load_state()
        self.assertNotIn("1", state["used"]["muse"])
        self.assertNotIn("1", state["usage_tried"]["muse"])

    def test_who_is_shown_and_forgotten(self):
        """登入的 Google 信箱：記下後 logins、kit status 都列得出來；移除帳號一起清掉；Muse 沒有"""
        import services
        import status
        self.make_accounts(1, 2)
        accounts.save_who("gemini", 2, "user@example.com")
        accounts.save_who("gemini", 1, "")  # 讀不到不記
        self.assertEqual(services.logins(2), [("Google", "user@example.com")])
        self.assertEqual(services.logins(1), [])
        rows = [{"account": 2, "name": "", "disabled": False, "services": {},
                 "logins": [{"label": "Google", "who": "user@example.com"}]}]
        self.assertIn("帳號 2　Google：user@example.com", status.render(rows))
        accounts.update_state(lambda s: accounts._forget(s, 2))
        self.assertEqual(services.logins(2), [])


class FakeService:
    """假的服務：記下讀了哪些帳號的用量；raises 指定某個帳號讀用量時丟什麼"""
    key, name = "muse", "Muse"

    def __init__(self, raises: dict | None = None):
        self.raises = raises or {}
        self.reads: list[int] = []

    def usage(self, account: int) -> dict:
        self.reads.append(account)
        if account in self.raises:
            raise self.raises[account]
        return {"windows": [{"used": 30, "resets_at": time.time() + DAY}]}


class RefreshTest(Base):
    def test_not_logged_in_is_read_once_a_day(self):
        self.make_accounts(1, 2, 3)
        svc = FakeService({3: NotLoggedIn("還沒登入")})
        runner.refresh_stale(svc, say=lambda *_: None)
        self.assertEqual(svc.reads, [1, 2, 3])
        self.assertTrue(accounts.known_no_login("muse", 3))
        self.assertEqual(self.order(), [1, 2, 3])

        svc.reads.clear()
        runner.refresh_stale(svc, say=lambda *_: None)
        self.assertEqual(svc.reads, [])  # 第二張圖：不用再等

        with mock.patch("runner.time.time", return_value=time.time() + DAY + 60):
            runner.refresh_stale(svc, say=lambda *_: None)
        self.assertEqual(svc.reads, [1, 2, 3])  # 過了一天才再看一次

    def test_other_read_failures_wait_a_day_too(self):
        self.make_accounts(1, 2)
        svc = FakeService({2: NotReady("專用的 Chrome 視窗還開著"), 1: RuntimeError("網站改版")})
        runner.refresh_stale(svc, say=lambda *_: None)
        self.assertEqual(svc.reads, [1, 2])
        self.assertFalse(accounts.known_no_login("muse", 2))  # 視窗開著不算沒登入
        svc.reads.clear()
        runner.refresh_stale(svc, say=lambda *_: None)
        self.assertEqual(svc.reads, [])

    def test_logged_in_again_is_read_next_time(self):
        self.make_accounts(1, 2)
        svc = FakeService({2: NotLoggedIn("還沒登入")})
        runner.refresh_stale(svc, say=lambda *_: None)
        accounts.record_login("muse", 2, True)  # kit check：重新登入成功
        svc = FakeService()
        runner.refresh_stale(svc, say=lambda *_: None)
        self.assertEqual(svc.reads, [2])

    def test_one_account_is_never_read(self):
        self.make_accounts(1)
        svc = FakeService()
        runner.refresh_stale(svc, say=lambda *_: None)
        self.assertEqual(svc.reads, [])


class RemoveTest(Base):
    """移除帳號（#6）：資料夾被擋住刪不掉，帳號也要從清單消失"""

    def setUp(self):
        super().setUp()
        self.make_accounts(1, 2, 3)
        accounts.set_name(3, "公司的")

    def remove(self, deletes: bool, clears: bool = True):
        def bin_(path):
            if deletes:
                path.rmdir()
            return deletes
        with mock.patch.object(accounts, "to_recycle_bin", bin_), \
                mock.patch.object(accounts, "_clear_login", return_value=clears) as clear:
            return accounts.remove_account(3), clear.called

    def test_folder_deleted(self):
        self.assertEqual(self.remove(True), (None, False))
        self.assertEqual(accounts.accounts(), [1, 2])
        self.assertEqual(accounts.removed(), {})
        self.assertEqual(accounts.next_free(), 3)

    def test_blocked_folder_still_removes_the_account(self):
        self.assertEqual(self.remove(False), ("kept", True))
        self.assertTrue(accounts.folder_path(3).is_dir())
        self.assertEqual(accounts.accounts(), [1, 2])
        self.assertEqual(self.order(), [1, 2])
        self.assertEqual(accounts.name_of(3), "")
        self.assertEqual(accounts.next_free(), 3)  # 編號馬上空出來

    def test_login_not_cleared_is_said_and_retried(self):
        self.assertEqual(self.remove(False, clears=False), ("kept_login", True))
        self.assertEqual(accounts.accounts(), [1, 2])
        with mock.patch.object(accounts, "to_recycle_bin", return_value=False), \
                mock.patch.object(accounts, "_clear_login", return_value=True) as clear:
            self.assertEqual(accounts.sweep_removed(), [])  # 一天最多試一次
            self.assertFalse(clear.called)
            self.assertEqual(accounts.sweep_removed(every=0), [])
        self.assertTrue(accounts.removed()[3]["cleared"])

    def test_sweep_deletes_later(self):
        self.remove(False)
        with mock.patch.object(accounts, "to_recycle_bin", side_effect=lambda p: p.rmdir() or True):
            self.assertEqual(accounts.sweep_removed(every=0), [3])
        self.assertEqual(accounts.removed(), {})
        self.assertEqual(accounts.next_free(), 3)

    def open_login(self, n: int):
        """打開登入視窗：chrome_login.open_window 先 claim，Chrome 再建立資料夾"""
        accounts.claim(n)
        accounts.profile(n).mkdir(exist_ok=True)

    def test_leftover_folder_does_not_hold_the_number(self):
        self.remove(False)
        self.open_login(3)
        self.assertNotEqual(accounts.profile(3), accounts.folder_path(3))  # 新帳號不會用到舊的資料夾
        self.assertEqual(accounts.accounts(), [1, 2, 3])
        self.assertEqual(list(accounts.removed()), [3])
        self.open_login(3)  # 重新登入：還是同一個資料夾
        self.assertEqual(accounts.load_state()["folders"], {"3": accounts.MAX_ACCOUNTS + 1})
        with mock.patch.object(accounts, "to_recycle_bin", side_effect=lambda p: p.rmdir() or True):
            self.assertEqual(accounts.sweep_removed(every=0), [3])  # 只刪舊的，新的帳號還在
        self.assertEqual(accounts.accounts(), [1, 2, 3])
        self.assertEqual(self.remove(False), ("kept", True))  # 新的這個也移除：記的是它自己的資料夾
        self.assertEqual(list(accounts.removed()), [accounts.MAX_ACCOUNTS + 1])
        self.assertEqual(accounts.accounts(), [1, 2])
        self.assertEqual(accounts.next_free(), 3)
        self.open_login(3)
        self.assertEqual(accounts.profile(3), accounts.folder_path(3))

    def test_number_is_free_when_every_folder_is_left_over(self):
        self.make_accounts(*range(4, accounts.MAX_ACCOUNTS + 1))
        self.assertIsNone(accounts.next_free())
        self.remove(False)
        self.assertEqual(accounts.next_free(), 3)

    def test_clear_login_opens_the_old_folder(self):
        import chrome_login
        with mock.patch.object(chrome_login, "clear_cookies") as clear:
            self.assertTrue(accounts._clear_login(3))
        clear.assert_called_once_with(accounts.folder_path(3))

    def test_window_open_changes_nothing(self):
        with mock.patch.object(accounts, "in_use", return_value=True), \
                mock.patch("chrome_login.close_leftover", return_value=False):  # 使用者看得到的視窗：不能關
            self.assertEqual(accounts.remove_account(3), "open")
        self.assertEqual(accounts.accounts(), [1, 2, 3])

    def test_hidden_leftover_does_not_block_removing(self):
        with mock.patch.object(accounts, "in_use", return_value=True), \
                mock.patch("chrome_login.close_leftover", return_value=True):
            self.assertNotEqual(self.remove(deletes=True), "open")
        self.assertEqual(accounts.accounts(), [1, 2])


class SettleTest(Base):
    """只剩一個帳號：它就是帳號 1（#2）"""

    def setUp(self):
        super().setUp()
        self.make_accounts(1, 2, 3, 4, 5)
        gone = {str(n): {"at": 1, "tried": time.time(), "cleared": True} for n in range(1, 5)}
        self.set_state(removed=gone, names={"5": "公司的"}, usage={"muse": {"5": usage(60)}}, disabled=[5],
                       who={"muse": {"5": "a@example.com"}, "gemini": {"5": "b@example.com"}}, spent={"gemini:video": {"5": 9e9}})

    def test_lone_account_becomes_one_and_keeps_everything(self):
        self.assertEqual(accounts.accounts(), [5])
        self.assertEqual(runner.settle_numbers(), [(5, 1)])
        self.assertEqual(accounts.accounts(), [1])
        self.assertEqual(accounts.profile(1), accounts.folder_path(5))
        state = accounts.load_state()
        self.assertEqual(accounts.display(1), "帳號 1（公司的）")
        self.assertEqual(accounts.disabled(), {1})
        self.assertEqual(accounts.who_of("muse", 1), "a@example.com")
        self.assertEqual(state["spent"], {"gemini:video": {"1": 9e9}})
        self.assertEqual(list(state["usage"]["muse"]), ["1"])
        self.assertEqual(runner.settle_numbers(), [])
        accounts.claim(5)  # 之後新增到第 5 個：5 號資料夾是帳號 1 的，不能用到同一個
        self.assertNotEqual(accounts.profile(5), accounts.profile(1))
        self.assertEqual(accounts.next_free(), 2)

    def test_not_while_it_is_being_used(self):
        with accounts.file_lock(runner._account_lock(get("muse"), 5), wait=0):
            self.assertEqual(runner.settle_numbers(), [])
        with mock.patch.object(runner, "in_use", return_value=True):
            self.assertEqual(runner.settle_numbers(), [])
        self.assertEqual(accounts.accounts(), [5])

    def test_not_right_after_a_removal(self):
        """「移除帳號 1」送了兩次，第二次不能移除剩下的那一個"""
        accounts.STATE.unlink()
        for n in (3, 4, 5):
            accounts.profile(n).rmdir()
        with mock.patch.object(accounts, "to_recycle_bin", side_effect=lambda p: p.rmdir() or True):
            self.assertIsNone(accounts.remove_account(1))
        self.assertEqual(runner.settle_numbers(), [])
        self.assertEqual(accounts.accounts(), [2])
        accounts.update_state(lambda s: s.update(last_remove=time.time() - 61))
        self.assertEqual(runner.settle_numbers(), [(2, 1)])

    def test_skipped_numbers_are_filled_once(self):
        """1.9.0：移除 1～4、重新登入四個，變成 5～8"""
        self.make_accounts(6, 7, 8)
        with mock.patch.object(runner, "in_use", side_effect=lambda n: n == 5):
            self.assertEqual(runner.settle_numbers(), [])  # 第一個正在用：後面的不能先補上來，順序會亂
        with mock.patch.object(runner, "in_use", side_effect=lambda n: n == 8):
            self.assertEqual(runner.settle_numbers(), [(5, 1), (6, 2), (7, 3)])
        self.assertEqual(runner.settle_numbers(), [(8, 4)])  # 剛才正在用，下次再改
        self.assertEqual(accounts.accounts(), [1, 2, 3, 4])
        self.assertEqual([accounts.profile(n) for n in (1, 2, 3, 4)], [accounts.folder_path(k) for k in (5, 6, 7, 8)])
        self.assertEqual(accounts.next_free(), 5)
        with mock.patch.object(accounts, "to_recycle_bin", return_value=False), \
                mock.patch.object(accounts, "_clear_login", return_value=True):
            accounts.remove_account(1)
        accounts.update_state(lambda s: s.update(last_remove=0))
        self.assertEqual(runner.settle_numbers(), [])  # 之後自己移除留下的空號，不會動到別的帳號
        self.assertEqual(accounts.accounts(), [2, 3, 4])
        self.assertEqual(accounts.next_free(), 1)

    def test_two_accounts_keep_their_numbers(self):
        accounts.update_state(lambda s: s.update(numbers_ok=True))
        accounts.claim(1)
        accounts.profile(1).mkdir()
        self.assertEqual(runner.settle_numbers(), [])
        self.assertEqual(accounts.accounts(), [1, 5])


class MakeTest(Base):
    """runner.make 換帳號：沒登入的記下來、成功的記下用的時間"""

    def setUp(self):
        super().setUp()
        self.make_accounts(1, 2, 3)
        accounts.save_state({"usage": {"muse": {str(n): usage(80) for n in (1, 2, 3)}}})

    def run_make(self, draw) -> tuple[int, list]:
        svc = mock.Mock(key="muse", makes_video=True, login_key="")
        svc.name = "Muse"
        svc.label = lambda n: f"Muse 帳號 {n}"
        svc.draw = draw
        steps = []
        with tempfile.TemporaryDirectory() as out:
            code, _ = runner.make(svc, "一隻貓", say=lambda *_: None, out_dir=Path(out), retry=False,
                                  step=lambda kind, n=None: steps.append((kind, n)))
        return code, steps

    def test_draws_take_turns_and_skip_not_logged_in(self):
        def draw(n, prompt, out_dir, say):
            if n == 1:
                raise NotLoggedIn("還沒登入")
            return runner_result("ok")

        code, steps = self.run_make(draw)
        self.assertEqual(code, 0)
        self.assertEqual(steps, [("start", 1), ("skip", 1), ("start", 2), ("ok", 2)])
        self.assertEqual(self.order(), [3, 2, 1])  # 1 沒登入排最後；2 剛用過，輪到 3
        code, steps = self.run_make(draw)
        self.assertEqual(steps, [("start", 3), ("ok", 3)])  # 不再先試沒登入的 1


def runner_result(status: str):
    from services import Result
    return Result(status)


if __name__ == "__main__":
    unittest.main()
