"""逐字稿（#23）和附檔案（#24）的單元測試：不連網路、不開 Chrome。

- muse_upload.py：切封包、上傳（用假的 Muse 主機，會故意失敗幾次）、附檔案的方式、等回覆。
- transcript.py：寫完了沒、接起來、存檔；很長的錄音切成幾段、一段一段接起來。
- audio_split.py：真的切一個錄音（要有 PyAV 才跑：uv run --with av …）。
- Muse.transcribe：用假的 muse_upload.py（fake_muse_upload.py）跑完整個流程。
- Gemini 的逐字稿：用假的 Gemini 對話。
- runner、kit、MCP 服務：transcribe 這件事、參數。
"""
import asyncio
import base64
import io
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest import mock

from kit_test_env import Base

import accounts
import kit
import mcp_server
import muse_upload
import notebooklm_worker
import runner
import services
import speakers
import transcript
from services import Result, gemini, muse, notebooklm
from services.muse import Muse, own_files, reply_text

HERE = Path(__file__).resolve().parent
FAKE_MUSE = HERE / "fake_muse_cli.py"
FAKE_UPLOAD = HERE / "fake_muse_upload.py"
CUT = "說話者 1：好。" * 2600  # 很長的一行（LONG 以上）：回覆寫到上限被切掉時的樣子


class FakeHost:
    """假的 Muse 主機：fs.write／stat／rename／delete、chat.history。fail 可以讓某個呼叫先失敗幾次"""

    def __init__(self, fail: dict | None = None, lost_reply: int = 0):
        self.files: dict[str, bytes] = {}
        self.calls: list[str] = []
        self.fail = dict(fail or {})
        self.lost_reply = lost_reply  # 前幾次 fs.write 寫進去了、但回覆不見（要認出已經寫了，不能再寫一次）
        self.history: list[list] = []

    def call_json(self, method, body=None):
        self.calls.append(method)
        if self.fail.get(method):
            self.fail[method] -= 1
            raise RuntimeError("502 service unavailable")
        if method == "fs.write":
            data = base64.b64decode(body["data_base64"])
            old = b"" if body["overwrite"] else self.files.get(body["path"], b"")
            self.files[body["path"]] = old + data
            if self.lost_reply:
                self.lost_reply -= 1
                raise RuntimeError("connection reset")
            return {"ok": True}
        if method == "fs.stat":
            if body["path"] not in self.files:
                raise RuntimeError("404 not found")
            return {"kind": "file", "size": len(self.files[body["path"]])}
        if method == "fs.rename":
            self.files[body["destination"]] = self.files.pop(body["source"])
            return {"ok": True}
        if method == "fs.delete":
            self.files.pop(body["path"], None)
            return {"ok": True}
        if method == "chat.history":
            return {"chat_events": self.history.pop(0) if len(self.history) > 1 else self.history[0]}
        raise AssertionError(method)


class UploadTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="kit-upload-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        patch = mock.patch.object(muse_upload, "UPLOAD_CHUNK", 1000)
        patch.start()
        self.addCleanup(patch.stop)

    def audio(self, size: int, name: str = "會議.m4a") -> Path:
        f = self.dir / name
        f.write_bytes(bytes(i % 251 for i in range(size)))
        return f

    def test_split_frames(self):
        self.assertEqual(muse_upload.split_frames(b""), [b""])
        pieces = muse_upload.split_frames(b"x" * (muse_upload.FRAME * 2 + 1))
        self.assertEqual([len(p) for p in pieces], [muse_upload.FRAME, muse_upload.FRAME, 1])
        with self.assertRaises(ValueError):
            muse_upload.split_frames(b"x" * (muse_upload.FRAME * muse_upload.MAX_FRAMES + 1))

    def test_remote_name_is_plain_and_relative(self):
        name = muse_upload.remote_name("會議 錄音 (1).m4a")
        self.assertRegex(name, r"^workspace/user/files/[A-Za-z0-9._-]+_0_[a-z0-9]{4}\.m4a$")

    def test_upload_puts_the_whole_file_there(self):
        f = self.audio(4500)
        host = FakeHost()
        remote = muse_upload.upload(host, f, pause=0)
        self.assertEqual(host.files, {remote: f.read_bytes()})  # .part 改名了，沒有留下來
        self.assertEqual(host.calls.count("fs.write"), 5)

    def test_a_write_that_got_through_is_not_written_twice(self):
        f = self.audio(2500)
        host = FakeHost(lost_reply=1)
        remote = muse_upload.upload(host, f, pause=0)
        self.assertEqual(host.files[remote], f.read_bytes())

    def test_failed_calls_are_tried_again(self):
        f = self.audio(2500)
        host = FakeHost(fail={"fs.write": 1, "fs.stat": 2, "fs.rename": 1})
        remote = muse_upload.upload(host, f, pause=0)
        self.assertEqual(host.files[remote], f.read_bytes())

    def test_giving_up_removes_the_half_written_file(self):
        f = self.audio(2500)
        host = FakeHost(fail={"fs.rename": 99})
        with self.assertRaises(RuntimeError):
            muse_upload.upload(host, f, pause=0)
        self.assertEqual(host.files, {})

    def test_small_files_go_in_the_message_big_ones_are_uploaded(self):
        small, picture, big = self.audio(100, "a.m4a"), self.audio(50, "p.png"), self.audio(3000, "b.m4a")
        host = FakeHost()
        with mock.patch.object(muse_upload, "INLINE_MAX", 1000):
            items, uploaded = muse_upload.attach(host, [small, picture, big], pause=0)
        self.assertEqual([i["type"] for i in items], ["file", "image", "file_ref"])
        self.assertEqual(items[0]["mime_type"], "audio/mp4")
        self.assertEqual(base64.b64decode(items[1]["data_base64"]), picture.read_bytes())
        self.assertEqual(uploaded, [items[2]["path"]])
        self.assertEqual(host.files[items[2]["path"]], big.read_bytes())
        items, uploaded = muse_upload.attach(FakeHost(), [small], pause=0, upload_all=True)
        self.assertEqual(([i["type"] for i in items], len(uploaded)), (["file_ref"], 1))


class FakeCli:
    @staticmethod
    def is_reply(ev, baseline):
        p = ev.get("payload") or {}
        return ev.get("event_name") == "message.assistant" and ev["seq"] > baseline and bool(p.get("status"))


def reply(seq: int, text: str, done: bool = True) -> dict:
    return {"seq": seq, "event_name": "message.assistant",
            "payload": {"role": "assistant", "content": text, "display_text": text[:10],
                        **({"status": "completed"} if done else {})}}


class WaitTest(unittest.TestCase):
    def wait(self, snapshots: list[list], wait: float = 100, settle: float = 10, info: dict | None = None):
        host = FakeHost()
        host.history = snapshots
        now = [0.0]
        self.now = now
        return muse_upload.wait_replies(host, FakeCli, 5, wait, settle, clock=lambda: now[0],
                                        sleep=lambda s: now.__setitem__(0, now[0] + s), info=info)

    def test_speech_timeout_stops_waiting(self):
        user = {"seq": 6, "event_name": "message.user",
                "payload": {"content": "請轉\n[Voice note]", "metadata": {"transcription_status": "timeout"}}}
        info = {}
        replies, _, settled = self.wait([[user]], wait=3600, info=info)
        self.assertEqual((replies, settled, info), ([], False, {"speech": "timeout"}))
        self.assertLess(self.now[0], muse_upload.SPEECH_GRACE + 2 * muse_upload.POLL)

    def test_waits_for_the_chat_to_go_quiet(self):
        first = [reply(6, "第一段")]
        both = first + [reply(7, "第二段" * 10)]
        replies, events, settled = self.wait([[], first, both, both])
        self.assertTrue(settled)
        self.assertEqual([r["text"] for r in replies], ["第一段", "第二段" * 10])  # 完整的內容，不是縮短的
        self.assertEqual(len(events), 2)

    def test_a_reply_still_being_written_is_waited_for(self):
        writing = [reply(6, "寫到一半", done=False)]
        replies, _, settled = self.wait([writing] * 10 + [[reply(6, "寫完了")]])
        self.assertTrue(settled)
        self.assertEqual(replies[0]["text"], "寫完了")

    def test_no_reply_gives_up_after_the_wait(self):
        replies, _, settled = self.wait([[]], wait=30)
        self.assertEqual((replies, settled), ([], False))


class TranscriptTest(unittest.TestCase):
    def test_finished_and_join(self):
        self.assertTrue(transcript.finished("說話者 1：今天"))  # 不長：寫完了（切出來的一段，最後本來就可能是半句話）
        self.assertTrue(transcript.finished(f"{CUT}\n說話者 1：好\n{transcript.END}\n希望有幫助！"))
        self.assertFalse(transcript.finished(f"{CUT}\n說話者 1：今天"))  # 很長又沒寫 END：多半是被切掉的
        self.assertFalse(transcript.finished(""))
        text = transcript.join(["[00:00:01] 說話者 1：開始", f"[00:30:00] 說話者 2：結束\n{transcript.END}"])
        self.assertNotIn(transcript.END, text)
        self.assertIn("開始\n[00:30:00]", text)

    def test_more_prompt_says_where_it_stopped(self):
        self.assertIn("[01:02:03]", transcript.more_prompt("[00:00:01] 甲\n[01:02:03] 乙說到一半"))
        self.assertIn("「說話者 2：那個資安的問題", transcript.more_prompt("說話者 1：嗨\n 說話者 2：那個資安的問題"))
        self.assertIn(transcript.END, transcript.more_prompt("沒有時間"))

    def test_join_drops_repeated_lines_and_spaces(self):
        text = transcript.join(["說話者 1：甲\n 說話者 2：乙", f" 說話者 2：乙\n說話者 1：丙\n{transcript.END}"])
        self.assertEqual(text, "說話者 1：甲\n說話者 2：乙\n說話者 1：丙\n")

    def test_join_drops_citation_marks(self):
        text = transcript.join(["[cite_start]說話者 1：甲 [cite: 1]\n說話者 2：乙[cite: 2, 3]\n[cite: 1]"])
        self.assertEqual(text, "說話者 1：甲\n說話者 2：乙\n")

    def test_not_a_transcript(self):
        self.assertTrue(transcript.not_a_transcript("目前沒有看到附加的錄音檔，因此無法進行逐字稿轉錄。請重新附加或提供錄音檔。"))
        self.assertTrue(transcript.not_a_transcript("我無法處理這個要求。[cite: 1]"))
        for real in ("說話者 1：你好。", "王經理：開始吧", "[00:00:03] 說話者 2: OK", "Speaker 1: hi", "說話者1：嗯"):
            self.assertFalse(transcript.not_a_transcript(real), real)
        self.assertFalse(transcript.not_a_transcript("好" * 400))  # 長的就當作是

    def test_nothing_more(self):
        self.assertTrue(transcript.nothing_more("錄音已經全部轉完了，沒有更多內容。"))
        self.assertTrue(transcript.nothing_more(transcript.END))
        self.assertFalse(transcript.nothing_more("說話者 1：還有一句。"))

    def test_save_next_to_the_audio_without_overwriting(self):
        folder = Path(tempfile.mkdtemp(prefix="kit-save-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        audio = folder / "會議.m4a"
        first = transcript.save(audio, "甲\n", folder)
        second = transcript.save(audio, "乙\n", folder)
        self.assertEqual((first.name, second.name), ("會議.txt", "會議-2.txt"))
        self.assertEqual(first.read_text(encoding="utf-8-sig"), "甲\n")
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["會議-2.txt", "會議.txt"])  # 沒有留下暫存資料夾


class OwnFilesWithAttachmentTest(unittest.TestCase):
    """附了檔案的話，Muse 在使用者那句話後面加上「[Voice note]」「[file:…]」或聽到的內容：還是認得出是我們傳的"""

    def chat(self, said: str) -> list:
        return [
            {"seq": 1, "event_name": "message.user", "payload": {"content": said}},
            {"seq": 2, "event_name": "message.assistant",
             "payload": {"content": "好了", "status": "completed", "metadata": {"root_message_execution_id": "t1"}}},
            {"seq": 3, "event_name": "delta.presentation",
             "payload": {"data": {"images": [{"path": "sandbox://workspace/imagine_media/cat.webp"}]},
                         "metadata": {"root_message_execution_id": "t1"}}},
        ]

    def test_placeholder_lines(self):
        sent = "請參考附上的圖片，生成一張圖片：貓"
        said = sent + "\n[image:image/png workspace/user/files/ref_0_ab12.png]"
        self.assertEqual(own_files(self.chat(said), sent), {"workspace/imagine_media/cat.webp"})

    def test_recognized_speech_after_our_words(self):
        sent = "請轉成逐字稿"
        said = sent + "\n大家好，今天開會\n[file:audio/mp4 workspace/user/files/a_0_ab12.m4a]"
        self.assertEqual(own_files(self.chat(said), sent), {"workspace/imagine_media/cat.webp"})


class MuseTranscribeTest(Base):
    """整個 Muse.transcribe：假的 muse_upload.py 照劇本回覆"""

    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.work = Path(tempfile.mkdtemp(prefix="kit-muse-tr-"))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.audio = self.work / "週會.m4a"
        self.audio.write_bytes(b"fake audio")
        self.scenario_file = self.work / "scenario.json"
        self.svc = Muse()
        self.svc.quiet = True
        self.lines: list[str] = []
        patches = [
            mock.patch.object(muse, "read_cookies", return_value={"hatch_sess": "test"}),
            mock.patch.dict(os.environ, {"FAKE_UPLOAD": str(self.scenario_file)}),
            muse.use_command([sys.executable, str(FAKE_MUSE)], 30, uploader=[sys.executable, str(FAKE_UPLOAD)]),
        ]
        for p in patches:
            p.__enter__()
            self.addCleanup(p.__exit__, None, None, None)

    def scenario(self, *rounds: dict) -> None:
        self.scenario_file.write_text(json.dumps({"rounds": list(rounds)}, ensure_ascii=False), encoding="utf-8")

    def calls(self) -> list[list[str]]:
        f = self.scenario_file.with_suffix(".calls")
        return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

    def run_it(self):
        return self.svc.transcribe(1, self.audio, "說話的是王經理", self.work, self.lines.append)

    def test_keeps_asking_until_the_end_and_cleans_up(self):
        self.scenario({"replies": [f"{CUT}\n[00:00:01] 說話者 1：大家好，今天"]},
                      {"replies": [f"[00:10:00] 說話者 2：散會\n{transcript.END}"]})
        result = self.run_it()
        self.assertEqual((result.status, result.message), ("ok", ""))
        self.assertEqual(result.files, [self.work / "週會.txt"])
        text = result.files[0].read_text(encoding="utf-8-sig")
        self.assertEqual(text, f"{CUT}\n[00:00:01] 說話者 1：大家好，今天\n[00:10:00] 說話者 2：散會\n")
        sends = [c for c in self.calls() if c[0] == "send"]
        self.assertIn("--file", sends[0])
        self.assertIn("--upload", sends[0])  # 小的錄音也先上傳：轉完才刪得掉
        self.assertIn(str(self.audio), sends[0])
        self.assertIn("說話的是王經理", sends[0][-1])
        self.assertNotIn("--file", sends[1])  # 接著寫不用再傳一次錄音
        self.assertEqual(self.calls()[-1], ["remove", "workspace/user/files/週會_0_test.m4a"])
        self.assertTrue(any("上傳" in line for line in self.lines))  # 上傳進度有告訴使用者
        self.assertEqual(sorted(p.name for p in self.work.iterdir()),
                         ["scenario.calls", "scenario.json", "週會.m4a", "週會.txt"])  # 暫存資料夾清掉了

    def test_unfinished_after_every_round_is_saved_with_a_note(self):
        self.scenario(*[{"replies": [f"{CUT}\n[00:0{i}:00] 第 {i} 段，說到"]} for i in range(transcript.MAX_ROUNDS)])
        result = self.run_it()
        self.assertEqual(result.status, "ok")
        self.assertIn("可能少了後面", result.message)
        self.assertEqual(len([c for c in self.calls() if c[0] == "send"]), transcript.MAX_ROUNDS)

    def test_a_transcript_written_as_a_file_is_used(self):
        self.scenario({"replies": ["逐字稿放在檔案裡了"], "files": {"逐字稿.md": f"說話者 1：嗨\n{transcript.END}"}})
        result = self.run_it()
        self.assertEqual(result.files[0].read_text(encoding="utf-8-sig"), "說話者 1：嗨\n")

    def test_a_reply_that_is_not_a_transcript_is_a_failure(self):
        self.scenario({"replies": ["我沒有收到錄音檔，請再傳一次。"]})
        result = self.run_it()
        self.assertEqual((result.status, result.final), ("fail", False))
        self.assertIn("回的不是逐字稿", result.message)
        self.assertEqual(self.calls()[-1][0], "remove")

    def test_speech_recognition_timeout_stops_trying_muse(self):
        self.scenario({"replies": [], "speech": "timeout"})
        result = self.run_it()
        self.assertEqual((result.status, result.final), ("fail", True))
        self.assertIn("聽不了這麼長的錄音", result.message)
        self.assertEqual(self.calls()[-1][0], "remove")

    def test_no_reply_is_a_failure_and_still_cleans_up(self):
        self.scenario({"replies": []})
        result = self.run_it()
        self.assertEqual(result.status, "fail")
        self.assertIn("等太久沒有回覆", result.message)
        self.assertEqual(self.calls()[-1][0], "remove")
        self.assertFalse((self.work / "週會.txt").exists())

    def test_reply_text_prefers_a_downloaded_text_file_inside_the_folder(self):
        outside = self.work / "別的.txt"
        outside.write_text("不是這次的", encoding="utf-8")
        res = {"replies": [{"text": "甲"}, {"text": "乙"}], "downloads": [{"file": str(outside)}]}
        self.assertEqual(reply_text(res, self.work / "sub"), "甲\n\n乙")


class FakeChat:
    def __init__(self, answers: list):
        self.answers, self.sent = answers, []

    async def send_message(self, prompt, files=None, temporary=False):
        self.sent.append((prompt, files, temporary))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return types.SimpleNamespace(text=answer)


class FakeClient:
    def __init__(self, chat: FakeChat):
        self.chat, self.closed = chat, False

    def start_chat(self):
        return self.chat

    async def close(self):
        self.closed = True


class GeminiTranscribeTest(Base):
    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.work = Path(tempfile.mkdtemp(prefix="kit-gem-tr-"))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.audio = self.work / "訪談.mp3"
        self.audio.write_bytes(b"fake audio")
        try:
            from gemini_webapi import exceptions
        except ImportError:  # 測試的電腦沒裝 gemini-webapi：放一個假的
            exceptions = types.ModuleType("gemini_webapi.exceptions")
            exceptions.UsageLimitExceededError = type("UsageLimitExceededError", (Exception,), {})
            exceptions.TemporarilyBlockedError = type("TemporarilyBlockedError", (Exception,), {})
            package = types.ModuleType("gemini_webapi")
            package.exceptions = exceptions
            p = mock.patch.dict(sys.modules, {"gemini_webapi": package, "gemini_webapi.exceptions": exceptions})
            p.start()
            self.addCleanup(p.stop)
        self.exceptions = exceptions

    def run_it(self, *answers):
        chat = FakeChat(list(answers))
        client = FakeClient(chat)

        async def fake_open(account):
            return client

        with mock.patch.object(gemini, "open_client", fake_open), mock.patch.object(gemini, "remember_usage"):
            result = gemini.Gemini().transcribe(1, self.audio, "", self.work, lambda *_: None)
        self.assertTrue(client.closed)
        return result, chat

    def test_continues_in_the_same_temporary_chat(self):
        result, chat = self.run_it(f"{CUT}\n說話者 1：嗨，今天", f"說話者 2：再見\n{transcript.END}")
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.files[0].read_text(encoding="utf-8-sig"), f"{CUT}\n說話者 1：嗨，今天\n說話者 2：再見\n")
        self.assertEqual(chat.sent[0][1], [str(self.audio)])
        self.assertIsNone(chat.sent[1][1])
        self.assertTrue(all(temporary for _, _, temporary in chat.sent))  # 錄音和逐字稿不留在 Gemini 的紀錄裡

    def test_a_complete_answer_without_the_end_mark_is_enough(self):
        result, chat = self.run_it("說話者 1：嗨。\n說話者 2：再見，那")  # 錄音停在半句話：不要請它接著寫（它會自己編）
        self.assertEqual((result.status, result.message, len(chat.sent)), ("ok", "", 1))

    def test_already_done_is_not_added(self):
        result, _ = self.run_it(f"{CUT}\n說話者 1：嗨，今天", "已經全部轉完了。")
        self.assertEqual((result.status, result.message), ("ok", ""))
        self.assertEqual(result.files[0].read_text(encoding="utf-8-sig"), f"{CUT}\n說話者 1：嗨，今天\n")

    def test_a_request_that_never_answers_times_out(self):
        chat = FakeChat([])

        async def never(prompt, files=None, temporary=False):
            await asyncio.sleep(10)

        chat.send_message = never
        client = FakeClient(chat)

        async def fake_open(account):
            return client

        with mock.patch.object(gemini, "open_client", fake_open), mock.patch.object(gemini, "remember_usage"), \
                mock.patch.object(gemini.Gemini, "FIRST_ROUND", 0.1):
            result = gemini.Gemini().transcribe(1, self.audio, "", self.work, lambda *_: None)
        self.assertEqual(result.status, "fail")
        self.assertIn("等太久", result.message)

    def test_a_reply_that_is_not_a_transcript_tries_the_next_account(self):
        result, chat = self.run_it("目前沒有看到附加的錄音檔，因此無法進行逐字稿轉錄。")
        self.assertEqual((result.status, len(chat.sent)), ("fail", 1))
        self.assertIn("回的不是逐字稿", result.message)
        self.assertFalse((self.work / "訪談.txt").exists())

    def test_limit_on_the_first_message(self):
        result, _ = self.run_it(self.exceptions.UsageLimitExceededError())
        self.assertEqual(result.status, "limit")

    def test_an_error_halfway_keeps_what_was_written(self):
        result, _ = self.run_it(f"{CUT}\n說話者 1：前半，然後", RuntimeError("網路斷了"))
        self.assertEqual(result.status, "ok")
        self.assertIn("可能少了後面", result.message)
        self.assertEqual(result.files[0].read_text(encoding="utf-8-sig"), f"{CUT}\n說話者 1：前半，然後\n")


class FakeTranscriber:
    key, name, makes_video, makes_transcript, quiet = "muse", "Muse", False, True, False

    def __init__(self, result: Result):
        self.result, self.calls = result, []

    def label(self, n):
        return f"Muse 帳號 {n}"

    def transcribe(self, n, audio, note, out_dir, say):
        self.calls.append((n, audio, note, out_dir))
        return self.result

    def all_failed_transcript_text(self):
        return "每個 Muse 帳號都沒有轉出逐字稿"

    def no_account_text(self):
        return "還沒登入"


class RunnerTest(Base):
    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.out = Path(tempfile.mkdtemp(prefix="kit-runner-tr-"))
        self.addCleanup(shutil.rmtree, self.out, ignore_errors=True)
        self.lines: list[str] = []

    def run_it(self, svc):
        return runner.make(svc, "說話的是王經理", say=self.lines.append, out_dir=self.out, retry=False,
                           job="transcribe", files=[self.out / "a.m4a"])

    def test_ok_prints_the_file_and_the_note(self):
        svc = FakeTranscriber(Result("ok", [self.out / "a.txt"], "Muse：逐字稿可能少了後面的部分"))
        code, files = self.run_it(svc)
        self.assertEqual((code, files), (0, [self.out / "a.txt"]))
        self.assertEqual(svc.calls, [(1, self.out / "a.m4a", "說話的是王經理", self.out)])
        self.assertIn("逐字稿好了：", "\n".join(self.lines))
        self.assertIn("可能少了後面", self.lines[-1])

    def test_all_failed(self):
        code, _ = self.run_it(FakeTranscriber(Result("fail", message="Muse 帳號 1：沒有回逐字稿")))
        self.assertEqual(code, 1)
        self.assertIn("每個 Muse 帳號都沒有轉出逐字稿", self.lines[-1])

    def test_a_service_that_cannot_transcribe(self):
        svc = FakeTranscriber(Result("ok"))
        svc.makes_transcript = False
        self.assertEqual(self.run_it(svc)[0], 1)
        self.assertIn("不能轉逐字稿", self.lines[0])

    def test_rerun_arguments(self):
        audio = Path("C:/a/b.m4a")
        self.assertEqual(runner._again_args(FakeTranscriber(Result("ok")), "transcribe", [""], [audio]),
                         ["transcribe", "--via", "muse", str(audio)])
        self.assertEqual(runner._again_args(FakeTranscriber(Result("ok")), "draw", ["貓", "狗"], [audio]),
                         ["draw", "--via", "muse", "--image", str(audio), "貓", "--and", "狗"])


class KitArgsTest(unittest.TestCase):
    def test_parse_transcribe(self):
        self.assertEqual(kit.parse_transcribe(["a.m4a"]), (None, "a.m4a", ""))
        self.assertEqual(kit.parse_transcribe(["--via", "gemini", "a.m4a", "說話的是", "王經理"]),
                         ("gemini", "a.m4a", "說話的是 王經理"))
        self.assertEqual(kit.parse_transcribe([]), (None, None, ""))

    def test_take_images(self):
        folder = Path(tempfile.mkdtemp(prefix="kit-img-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        (folder / "ref.png").write_bytes(b"png")
        (folder / "note.txt").write_text("x", encoding="utf-8")
        images, rest = kit.take_images(["--image", str(folder / "ref.png"), "--count", "2", "貓"])
        self.assertEqual((images, rest), ([(folder / "ref.png").resolve()], ["--count", "2", "貓"]))
        for bad in (["--image", str(folder / "missing.png")], ["--image", str(folder / "note.txt")],
                    [w for _ in range(5) for w in ("--image", str(folder / "ref.png"))]):
            with self.assertRaises(SystemExit):
                kit.take_images(bad)

    def test_transcribe_refuses_files_that_are_not_audio(self):
        folder = Path(tempfile.mkdtemp(prefix="kit-tr-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        (folder / "a.txt").write_text("x", encoding="utf-8")
        for args in ([], [str(folder / "missing.m4a")], [str(folder / "a.txt")]):
            with self.assertRaises(SystemExit):
                kit.cmd_transcribe(args)


class LongRecordingTest(unittest.TestCase):
    """很長的錄音：切成幾段（transcript.split_audio 的結果）、一段一段的要求、接起來"""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="kit-parts-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.parts = [transcript.Part(self.folder / f"part-0{i + 1}.m4a", i * 1200.0, 1200.0) for i in range(3)]

    def test_times(self):
        self.assertEqual(transcript.hms(3725.4), "01:02:05")
        self.assertEqual(transcript.length_text(11435), "3 小時 11 分")
        self.assertEqual(transcript.length_text(1500), "25 分鐘")
        self.assertEqual(transcript.wait_minutes(11435), (6, 16))
        self.assertEqual(transcript.wait_minutes(1600), (1, 3))

    def test_part_note_says_where_it_is_and_what_came_before(self):
        note = transcript.part_note("說話的是王經理", self.parts[1], "說話者 1：好。")
        self.assertIn("00:20:00 到 00:40:00", note)
        self.assertIn("[00:20:00]", note)
        self.assertNotIn("段", note)  # 不說第幾段：它會把「第二段」寫進逐字稿
        self.assertIn("說話者 1：好。", note)
        self.assertTrue(note.endswith("說話的是王經理"))
        self.assertNotIn("前面的錄音", transcript.part_note("", self.parts[0]))
        self.assertEqual(transcript.tail("a\n\nb\nc\nd\ne\n"), "b\nc\nd\ne")

    def test_stamps_counted_from_zero_are_moved(self):
        self.assertEqual(transcript.shift_stamps("[00:01:05] 說話者 1：好\n[02:10] 嗯", 1200),
                         "[00:21:05] 說話者 1：好\n[00:22:10] 嗯")
        already = "[00:21:05] 說話者 1：好"
        self.assertEqual(transcript.shift_stamps(already, 1200), already)
        self.assertEqual(transcript.shift_stamps("[00:00:03] 好", 0), "[00:00:03] 好")

    def test_assemble_marks_each_part_and_the_missing_ones(self):
        text = transcript.assemble(self.parts, ["說話者 1：第一段", None, "[00:00:10] 說話者 2：第三段"])
        self.assertIn("──── 00:00:00 ～ 00:20:00 ────\n說話者 1：第一段", text)
        self.assertIn("──── 00:20:00 ～ 00:40:00 ────\n" + transcript.NOT_DONE, text)
        self.assertIn("[00:40:10] 說話者 2：第三段", text)
        waiting = transcript.assemble(self.parts, ["說話者 1：第一段"], waiting="（還沒轉到）")
        self.assertEqual(waiting.count("（還沒轉到）"), 2)

    def test_split_audio_reads_the_tool_output(self):
        out = json.dumps({"duration": 3600.0, "parts": [{"path": str(p.path), "start": p.start, "length": p.length}
                                                       for p in self.parts]})
        done = subprocess.CompletedProcess([], 0, stdout="下載中…\n" + out + "\n", stderr="")
        with mock.patch.object(transcript, "_uv", return_value="uv.exe"), \
                mock.patch.object(transcript.subprocess, "run", return_value=done) as run:
            duration, parts, why = transcript.split_audio(Path("a.m4a"), self.folder)
        self.assertEqual((duration, parts, why), (3600.0, self.parts, ""))
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[:3], ["uv.exe", "run", "-q"])
        self.assertIn("--every", cmd)

    def test_split_audio_problems_are_explained(self):
        bad = subprocess.CompletedProcess([], 1, stdout=json.dumps({"error": "InvalidDataError: bad"}), stderr="")
        crash = subprocess.CompletedProcess([], 1, stdout="", stderr="Traceback\nModuleNotFoundError: av")
        with mock.patch.object(transcript, "_uv", return_value="uv.exe"):
            with mock.patch.object(transcript.subprocess, "run", return_value=bad):
                self.assertIn("讀不了這個錄音", transcript.split_audio(Path("a.m4a"), self.folder)[2])
            with mock.patch.object(transcript.subprocess, "run", return_value=crash):
                self.assertIn("ModuleNotFoundError", transcript.split_audio(Path("a.m4a"), self.folder)[2])
        with mock.patch.object(transcript, "_uv", return_value=None):
            self.assertEqual(transcript.split_audio(Path("a.m4a"), self.folder)[2], "找不到 uv")


class FakeSegmentService:
    """kit._transcribe_parts 用的假服務（runner.make 換成假的，所以只要名字）"""
    name, key, transcribe_long, makes_transcript = "Gemini", "gemini", True, True


class TranscribePartsTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="kit-parts-run-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        (self.folder / "work").mkdir()
        self.audio = self.folder / "meeting.m4a"
        self.audio.write_bytes(b"x")
        self.parts = [transcript.Part(self.folder / "work" / f"part-0{i + 1}.m4a", i * 1200.0, 1200.0) for i in range(3)]
        self.asked: list[str] = []
        self.lines: list[str] = []

    def fake_make(self, fail: set[int]):
        def make(svc, prompt, say, out_dir, job, step, files, announce):
            self.assertFalse(announce)
            self.asked.append(prompt)
            i = len(self.asked)
            if i in fail:
                return 1, []
            txt = out_dir / f"part-0{i}.txt"
            txt.write_text(f"說話者 1：第 {i} 段的話", encoding="utf-8-sig")
            return 0, [txt]
        return make

    def run_parts(self, fail: set[int]) -> int:
        with mock.patch.object(kit.runner, "make", side_effect=self.fake_make(fail)), \
                mock.patch.object(kit, "_say", side_effect=self.lines.append):
            return kit._transcribe_parts(self.audio, 3600.0, self.parts, "說話的是王經理", [FakeSegmentService()],
                                         self.folder)

    def test_every_part_is_transcribed_and_joined(self):
        self.assertEqual(self.run_parts(set()), 0)
        text = (self.folder / "meeting.txt").read_text(encoding="utf-8-sig")
        self.assertIn("──── 00:40:00 ～ 01:00:00 ────\n說話者 1：第 3 段的話", text)
        self.assertNotIn("還沒轉", text)
        self.assertIn("00:20:00 到 00:40:00", self.asked[1])
        self.assertIn("說話者 1：第 1 段的話", self.asked[1])  # 告訴它前一段最後幾句
        self.assertIn("說話的是王經理", self.asked[2])
        self.assertIn("切成 3 段", self.lines[0])

    def test_a_missing_part_is_marked_and_the_rest_is_kept(self):
        self.assertEqual(self.run_parts({2}), 2)
        text = (self.folder / "meeting.txt").read_text(encoding="utf-8-sig")
        self.assertIn(transcript.NOT_DONE, text)
        self.assertIn("第 3 段的話", text)
        self.assertIn("說話者 1：第 1 段的話", self.asked[2])  # 第 2 段沒有：給第 1 段的最後幾句
        self.assertTrue(any("第 2 段（00:20:00～00:40:00）沒轉出來" in line for line in self.lines))

    def test_nothing_transcribed(self):
        self.assertEqual(self.run_parts({1, 2, 3}), 1)
        self.assertFalse((self.folder / "meeting.txt").exists())

    def test_window_events_and_recent_list(self):
        """視窗（#25）要的進度：幾段、每段好了沒、先存在哪裡；「最近的逐字稿」記下少了哪幾段"""
        out = io.StringIO()
        with mock.patch.object(kit, "EVENTS", out):
            self.assertEqual(self.run_parts({2}), 2)
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(events[0], {"parts": [{"start": 0.0, "length": 1200.0}, {"start": 1200.0, "length": 1200.0},
                                               {"start": 2400.0, "length": 1200.0}], "duration": 3600.0})
        self.assertEqual([(e["part_done"], e["ok"]) for e in events if "part_done" in e], [(1, True), (2, False), (3, True)])
        saved = [e["saved"] for e in events if "saved" in e]
        self.assertEqual(saved, [str(self.folder / "meeting.txt")])  # 只說一次（之後同一個檔案再寫）
        self.assertEqual(events[-1], {"done": 2, "files": saved})
        item = transcript.load_history()[0]
        self.assertEqual(Path(item["path"]), self.folder / "meeting.txt")
        self.assertEqual((item["parts"], item["missing"], item["pending"]), (3, [2], 0))
        self.assertGreater(item["chars"], 0)


    def test_notebooklm_takes_the_whole_recording_first(self):
        """自動：先給 NotebookLM 整個錄音，轉好了就不用切、也不用 Gemini"""
        with mock.patch.object(transcript, "split_audio") as split, mock.patch.object(kit, "_make", return_value=0) as make:
            self.assertEqual(kit.cmd_transcribe([str(self.audio)]), 0)
        split.assert_not_called()
        self.assertEqual([c[0][0] for c in make.call_args_list], ["notebooklm"])

    def test_long_recordings_are_split_for_gemini(self):
        with mock.patch.object(transcript, "split_audio", return_value=(3600.0, self.parts, "")), \
                mock.patch.object(kit, "_make", return_value=1) as make, mock.patch.object(kit, "_say"), \
                mock.patch.object(kit, "_transcribe_parts", return_value=0) as parts:
            self.assertEqual(kit.cmd_transcribe([str(self.audio)]), 0)
        self.assertEqual([c[0][0] for c in make.call_args_list], ["notebooklm"])
        self.assertEqual(parts.call_args[0][2], self.parts)
        self.assertEqual([s.key for s in parts.call_args[0][4]], ["gemini"])

    def test_everything_failed_says_done_once_and_skips_muse_for_long_ones(self):
        out = io.StringIO()
        with mock.patch.object(transcript, "split_audio", return_value=(3600.0, self.parts, "")), \
                mock.patch.object(kit, "_make", return_value=1) as make, mock.patch.object(kit, "EVENTS", out), \
                mock.patch.object(kit, "_transcribe_parts", return_value=1):
            self.assertEqual(kit.cmd_transcribe([str(self.audio)]), 1)
        self.assertEqual([c[0][0] for c in make.call_args_list], ["notebooklm"])  # Muse 聽不了長錄音
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([e for e in events if "done" in e], [{"done": 1, "files": []}])

    def test_a_note_goes_to_gemini_first_only_without_labels(self):
        """NotebookLM 轉成文字時不看另外的要求：要標說話的人就照樣先用它（標的時候看要求）；--no-speakers 才先用 Gemini"""
        self.assertEqual([s.key for s in services.transcribers()], ["notebooklm", "gemini", "muse"])
        self.assertEqual([s.key for s in services.transcribers(True)], ["gemini", "notebooklm", "muse"])
        with mock.patch.object(transcript, "split_audio", return_value=(60.0, [], "")), \
                mock.patch.object(kit, "_make", return_value=0) as make:
            self.assertEqual(kit.cmd_transcribe([str(self.audio), "說話的是王經理"]), 0)
            self.assertEqual(kit.cmd_transcribe(["--no-speakers", str(self.audio), "說話的是王經理"]), 0)
        self.assertEqual([c[0][0] for c in make.call_args_list], ["notebooklm", "gemini"])
        self.assertEqual(make.call_args_list[1][0][1], ["說話的是王經理"])  # --no-speakers 不會被當成要求

    def test_labels_the_transcript_after_it_is_made(self):
        out = self.audio.with_suffix(".txt")

        def made(via, prompts, got=None, **kw):
            out.write_text("第一句。\n第二句。\n", encoding="utf-8")
            got.append(out)
            return 0
        events = io.StringIO()
        with mock.patch.object(transcript, "split_audio", return_value=(60.0, [], "")), \
                mock.patch.object(kit, "_make", side_effect=made), mock.patch.object(kit, "EVENTS", events), \
                mock.patch.object(kit, "_label", return_value=True) as label:
            self.assertEqual(kit.cmd_transcribe([str(self.audio), "王經理"]), 0)
            label.assert_called_once_with(out, "王經理")
            label.reset_mock()
            self.assertEqual(kit.cmd_transcribe(["--no-speakers", str(self.audio)]), 0)
            label.assert_not_called()
        done = [json.loads(x) for x in events.getvalue().splitlines() if '"done"' in x]
        self.assertEqual(done[0], {"done": 0, "files": [str(out)]})

    def test_needs_labels(self):
        path = self.audio.with_suffix(".txt")
        path.write_text("第一句。\n第二句。\n", encoding="utf-8")
        self.assertTrue(kit._needs_labels(path))
        path.write_text("王經理：第一句。\n陳小姐：第二句。\n", encoding="utf-8")
        self.assertFalse(kit._needs_labels(path))
        path.write_text("只有一句。\n", encoding="utf-8")
        self.assertFalse(kit._needs_labels(path))

    def test_cannot_split_falls_back_to_the_whole_recording(self):
        with mock.patch.object(transcript, "split_audio", return_value=(None, [], "找不到 uv")), \
                mock.patch.object(kit, "_make", return_value=0) as make, \
                mock.patch.object(kit, "_say", side_effect=self.lines.append):
            self.assertEqual(kit.cmd_transcribe(["--via", "gemini", str(self.audio)]), 0)
        self.assertIn("沒辦法把錄音切成幾段", self.lines[0])
        self.assertEqual(make.call_args[1]["files"], [self.audio.resolve()])

    def test_muse_only_is_not_split(self):
        with mock.patch.object(transcript, "split_audio") as split, mock.patch.object(kit, "_make", return_value=0):
            self.assertEqual(kit.cmd_transcribe(["--via", "muse", str(self.audio)]), 0)
        split.assert_not_called()


class NotebookLMTest(Base):
    """NotebookLM（notebooklm_worker.py 換成假的，不連網路）"""

    def setUp(self):
        super().setUp()
        self.make_accounts(1, 2)
        self.out = Path(tempfile.mkdtemp(prefix="kit-nblm-"))
        self.addCleanup(shutil.rmtree, self.out, ignore_errors=True)
        self.audio = self.out / "週會.m4a"
        self.audio.write_bytes(b"x")
        self.lines: list[str] = []

    def run_it(self, *results, cookies=({"name": "__Secure-1PSID"},)):
        results = list(results)

        def fake(svc, args, login, label, say, limit=None):
            self.assertNotIn("週會", login)
            r = results.pop(0)
            if r.get("ok"):
                Path(args[1]).write_text("好，我們開始。\n", encoding="utf-8")
            return r
        with mock.patch.object(notebooklm, "read_cookie_list", return_value=list(cookies)), \
                mock.patch.object(notebooklm.NotebookLM, "_run", fake):
            return runner.make(services.get("notebooklm"), "", say=self.lines.append, out_dir=self.out, job="transcribe",
                               files=[self.audio])

    def test_ok_saves_next_to_the_audio(self):
        code, files = self.run_it({"ok": True})
        self.assertEqual((code, files), (0, [self.out / "週會.txt"]))
        self.assertEqual(files[0].read_text(encoding="utf-8-sig"), "好，我們開始。\n")

    def test_limit_moves_on_to_the_next_account(self):
        self.assertEqual(self.run_it({"error": "limit"}, {"ok": True})[0], 0)
        self.assertGreater(accounts.spent_until("notebooklm", 1), 0)
        self.assertEqual(accounts.spent_until("gemini", 1), 0)  # Gemini 畫圖照常

    def test_no_google_login_is_shared_with_gemini(self):
        self.assertEqual(self.run_it(cookies=())[0], 1)
        self.assertTrue(accounts.known_no_login("gemini", 1))

    def test_a_recording_it_cannot_read_is_not_tried_on_other_accounts(self):
        self.assertEqual(self.run_it({"error": "rejected"})[0], 1)  # 只有一個結果：再試一次就會出錯

    def test_too_big(self):
        with mock.patch.object(notebooklm, "MAX_SIZE", 0):
            self.assertEqual(self.run_it()[0], 1)
        self.assertTrue(any("太大了" in line for line in self.lines))

    def test_it_cannot_draw(self):
        self.assertEqual(runner.make(services.get("notebooklm"), "貓", say=self.lines.append, out_dir=self.out)[0], 1)
        self.assertIn("不能畫圖", self.lines[0])

    def test_tidy(self):
        raw = "我 們 開 始 。  看 104 的 HR 系 統  對  可 以 ？  Google Drive 也 行"
        self.assertEqual(notebooklm_worker.tidy(raw), "我們開始。\n看104的HR系統 對 可以？\nGoogle Drive也行")
        self.assertEqual(notebooklm_worker.tidy("Hello there.  How are you?"), "Hello there.\nHow are you?")
        self.assertEqual(notebooklm_worker.tidy("안녕 하세요.  네 맞아요"), "안녕 하세요.\n네 맞아요")
        self.assertEqual(notebooklm_worker.tidy("  "), "")


MEETING = """好，我們開始。
上次說的報表做好了嗎？ 做好了，我給你看。
這一頁是主管看的。
那員工看得到嗎？ 看不到。
"""


class SpeakersTextTest(unittest.TestCase):
    """speakers.py：切短句、寫回名字（字一個都不改）、改名字、改錯字"""

    def test_pieces_split_sentences_inside_a_line(self):
        lines = speakers.parse(MEETING)
        self.assertFalse(speakers.labelled(lines))
        self.assertEqual([p for _, p in speakers.pieces(lines)],
                         ["好，我們開始。", "上次說的報表做好了嗎？", "做好了，我給你看。", "這一頁是主管看的。", "那員工看得到嗎？", "看不到。"])

    def test_write_plain_keeps_every_word(self):
        lines = speakers.parse(MEETING)
        out = speakers.write_plain(lines, ["A", "A", "B", "B", "A", None], {"A": "王經理", "B": ""})
        self.assertEqual(out.splitlines()[2:], ["王經理：好，我們開始。上次說的報表做好了嗎？", "說話者 1：做好了，我給你看。這一頁是主管看的。",
                                               "王經理：那員工看得到嗎？", "不確定：看不到。"])
        said = "".join(line.split("：", 1)[1] for line in out.splitlines()[2:])
        self.assertEqual(said.replace(" ", ""), MEETING.replace("\n", "").replace(" ", ""))

    def test_parse_finds_names_and_keeps_line_numbers(self):
        text = "──── 00:00:00 ～ 00:20:00 ────\n[00:00:05] 說話者 1：好。\n說話者 2：對。\n\n（這一段沒轉出來）\nJohn Smith：OK."
        lines = speakers.parse(text)
        self.assertEqual([line.who for line in lines], ["", "說話者 1", "說話者 2", "", "", "John Smith"])
        self.assertEqual([line.kind for line in lines], ["divider", "speech", "speech", "blank", "aside", "speech"])
        self.assertEqual(speakers.parts_of(lines), 1)

    def test_a_few_colons_are_not_speakers(self):
        lines = speakers.parse("時間是 10:30 開始。\n這個很好。\n那個也是。\n對。")
        self.assertFalse(speakers.labelled(lines))

    def test_groups_from_every_part_become_one_person(self):
        text = ("──── 00:00:00 ～ 00:20:00 ────\n說話者 1：好。\n說話者 2：對。\n"
                "──── 00:20:00 ～ 00:40:00 ────\n說話者 1：嗯。\n說話者 2：是。\n")
        lines = speakers.parse(text)
        self.assertEqual(speakers.parts_of(lines), 2)
        self.assertEqual(speakers.groups(lines), [(1, "說話者 1"), (1, "說話者 2"), (2, "說話者 1"), (2, "說話者 2")])
        out = speakers.write_groups(lines, ["A", "B", "B", "A"], {"A": "王經理", "B": "陳小姐"})
        self.assertIn("王經理：好。\n陳小姐：對。\n──── 00:20:00 ～ 00:40:00 ────\n陳小姐：嗯。\n王經理：是。", out)

    def test_rename_all_line_and_part(self):
        text = "──── a ────\n說話者 1：好。\n說話者 2：對。\n──── b ────\n說話者 1：嗯。"
        self.assertEqual(speakers.rename(text, "說話者 1", "王經理")[1], 2)
        new, n = speakers.rename(text, "說話者 1", "王經理", "line", 4)
        self.assertEqual((n, new.splitlines()[1], new.splitlines()[4]), (1, "說話者 1：好。", "王經理：嗯。"))
        new, n = speakers.rename(text, "說話者 1", "王經理", "part", 1)
        self.assertEqual((n, new.splitlines()[4]), (1, "說話者 1：嗯。"))
        self.assertEqual(speakers.rename(text, "說話者 2", "王經理", "line", 1)[1], 0)  # 那一行不是他說的
        self.assertEqual(speakers.rename(text, "說話者 1", "：（）")[1], 0)          # 名字只剩不能用的字

    def test_replace(self):
        self.assertEqual(speakers.replace("信意經理說，信意", "信意", "信義"), ("信義經理說，信義", 2))
        self.assertEqual(speakers.replace("abc", "x", "y")[1], 0)


class SpeakersWorkerTest(unittest.TestCase):
    """notebooklm_worker.py：讀懂它回的「有哪些人」「哪幾句是誰」"""

    def test_roster(self):
        got = notebooklm_worker.parse_roster("**A|林經理|客戶的人資**\nB|?|工程師 [1]\nC｜王經理（客戶）｜一直在問\n說明文字")
        self.assertEqual(got, {"A": {"name": "林經理", "about": "客戶的人資"}, "B": {"name": "", "about": "工程師"},
                               "C": {"name": "王經理", "about": "一直在問"}})

    def test_ranges(self):
        got = notebooklm_worker.parse_ranges("1-3:A\n4：B\n5 ～ 6 : 講者C\n7-9:Z\n10-12:A", {"A", "B", "C"}, 11)
        self.assertEqual(got, {1: "A", 2: "A", 3: "A", 4: "B", 5: "C", 6: "C"})
        self.assertEqual(notebooklm_worker.spans_of([1, 2, 3, 7, 9, 10]), [(1, 3), (7, 7), (9, 10)])


class SpeakersServiceTest(NotebookLMTest):
    """標說話的人：換帳號、寫回同一個檔"""

    def label(self, *results, text=MEETING):
        path = self.out / "週會.txt"
        path.write_text(text, encoding="utf-8-sig")
        results = list(results)

        def fake(svc, args, login, label, say, limit=None):
            self.assertEqual(args[0], "--speakers")
            r = results.pop(0)
            if r.get("ok"):
                job = Path(args[1])
                data = json.loads(job.read_text(encoding="utf-8"))
                data.update(roster={"A": {"name": "王經理"}, "B": {"name": ""}},
                            who=["A", "A", "B", "B", "A", "B"][:len(data["lines"])] if "groups" not in data else ["A", "B", "B", "A"])
                job.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            return r
        with mock.patch.object(notebooklm, "read_cookie_list", return_value=[{"name": "__Secure-1PSID"}]), \
                mock.patch.object(notebooklm.NotebookLM, "_run", fake):
            code, _ = runner.make(services.get("notebooklm"), "", say=self.lines.append, job="speakers", files=[path], out_dir=self.out)
        return code, path.read_text(encoding="utf-8-sig")

    def test_labels_are_written_back(self):
        code, text = self.label({"ok": True})
        self.assertEqual(code, 0)
        self.assertIn("王經理：好，我們開始。上次說的報表做好了嗎？", text)
        self.assertTrue(any("說話的人：王經理" in line for line in self.lines))

    def test_limit_moves_on_and_unclear_stops(self):
        self.assertEqual(self.label({"error": "limit"}, {"ok": True})[0], 0)
        self.assertEqual(self.label({"error": "unclear"})[0], 1)

    def test_gemini_parts_are_joined(self):
        text = ("──── 00:00:00 ～ 00:20:00 ────\n說話者 1：好。\n說話者 2：對。\n"
                "──── 00:20:00 ～ 00:40:00 ────\n說話者 1：嗯。\n說話者 2：是。\n")
        code, out = self.label({"ok": True}, text=text)
        self.assertEqual(code, 0)
        self.assertIn(speakers.NOTE_GROUPS, out)
        self.assertIn("說話者 1：嗯。\n王經理：是。", out)  # 第 2 段的說話者 1 是 B（沒有名字的那位）

    def test_too_short(self):
        self.assertEqual(self.label(text="好。\n")[0], 1)


class HistoryTest(unittest.TestCase):
    """「最近的逐字稿」（transcripts.json）：同一份只留一筆、最新的在前面、最多 HISTORY_MAX 筆"""

    def test_newest_first_and_no_duplicates(self):
        folder = Path(tempfile.mkdtemp(prefix="kit-history-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        with mock.patch.object(transcript, "HOME", folder / "home"), \
                mock.patch.object(transcript, "HISTORY", folder / "home" / "transcripts.json"):
            self.assertEqual(transcript.load_history(), [])
            a, b = folder / "a.txt", folder / "b.txt"
            a.write_text("說話者 1：好", encoding="utf-8-sig")
            b.write_text("x", encoding="utf-8-sig")
            transcript.remember(a, folder / "a.m4a")
            transcript.remember(b, folder / "b.m4a", parts=3, missing=[2], pending=1)
            transcript.remember(Path(str(a).upper()), folder / "a.m4a")  # 大小寫不同也是同一個檔案
            items = transcript.load_history()
            self.assertEqual([Path(i["path"]).name.lower() for i in items], ["a.txt", "b.txt"])
            self.assertEqual(items[0]["chars"], len("說話者 1：好"))
            self.assertEqual(items[1]["missing"], [2])
            for k in range(transcript.HISTORY_MAX + 5):
                transcript.remember(folder / f"n{k}.txt", folder / "n.m4a")
            self.assertEqual(len(transcript.load_history()), transcript.HISTORY_MAX)


def _have_av() -> bool:
    try:
        import av  # noqa: F401
        return True
    except ImportError:
        return False


@unittest.skipUnless(_have_av(), "要有 PyAV（uv run --with av …）才測真的切錄音")
class AudioSplitTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(HERE.parent / "tools"))
        import audio_split
        self.split = audio_split
        self.folder = Path(tempfile.mkdtemp(prefix="kit-split-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.wav = self.folder / "tone.wav"
        with wave.open(str(self.wav), "wb") as w:  # 70 秒的嗶聲
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 8))) for i in range(8000 * 70)))

    def lengths(self, paths):
        return [round(self.split.duration_of(Path(p))) for p in paths]

    def test_short_recordings_are_not_split(self):
        self.assertEqual(self.split.split(self.wav, self.folder / "out"), {"duration": 70.0, "parts": []})

    def test_long_ones_are_cut_into_even_parts(self):
        got = self.split.split(self.wav, self.folder / "out", every=30, over=40)
        self.assertEqual([round(p["start"]) for p in got["parts"]], [0, 23, 47])
        self.assertEqual(self.lengths(p["path"] for p in got["parts"]), [23, 23, 23])
        self.assertTrue(all(p["path"].endswith(".wav") for p in got["parts"]))  # 直接搬：格式不變

    def test_formats_that_cannot_be_copied_are_encoded(self):
        (self.folder / "enc").mkdir()
        paths = self.split.encode_split(self.wav, self.folder / "enc", self.split.plan(70.0, 30))
        self.assertEqual([p.suffix for p in paths], [".m4a"] * 3)
        self.assertEqual(self.lengths(paths), [23, 23, 23])

    def test_command_line_prints_json(self):
        with mock.patch("sys.stdout", new_callable=lambda: __import__("io").StringIO()) as out:
            self.assertEqual(self.split.main([str(self.wav), str(self.folder / "cli"), "--every", "30", "--over", "40"]), 0)
        self.assertEqual(len(json.loads(out.getvalue())["parts"]), 3)
        with mock.patch("sys.stdout", new_callable=lambda: __import__("io").StringIO()) as out:
            self.assertEqual(self.split.main([str(self.folder / "missing.m4a"), str(self.folder / "x")]), 1)
        self.assertIn("error", json.loads(out.getvalue()))


class McpTest(unittest.TestCase):
    def test_transcribe_tool_checks_the_file(self):
        self.assertIn("audio_path", mcp_server.start_transcribe({}))
        self.assertIn("找不到", mcp_server.start_transcribe({"audio_path": "C:/沒有這個/a.m4a"}))
        names = [t["name"] for t in mcp_server.TOOLS]
        self.assertIn("transcribe_audio", names)

    def test_reference_images_are_checked(self):
        got = mcp_server.start_job("draw", {"prompt": "貓", "reference_images": ["C:/沒有這個/a.png"]})
        self.assertIsInstance(got, str)
        self.assertIn("找不到參考圖", got)


if __name__ == "__main__":
    unittest.main()
