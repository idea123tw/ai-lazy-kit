"""唸稿（kit speak，文字轉語音）：稿子怎麼讀、分批、唸好的檔案怎麼對回每一句（speech.py），
長的文章切段、只重唸改過的段落、kit speak --text 整個流程（假的服務、假的接檔工具），
Muse 唸一批的流程用假的 muse-cli（fake_muse_cli.py），不連網路、不開 Chrome。"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from kit_test_env import Base

import kit
import speech
from services import Result, muse
from services.muse import Muse

FAKE = Path(__file__).resolve().parent / "fake_muse_cli.py"


class LinesTest(unittest.TestCase):
    def test_names_comments_and_blank_lines(self):
        text = "\ufeff# 試聽\n01｜放學\n\n兔子\n03｜ 踩 \n"
        self.assertEqual(speech.parse_lines(text), [("01", "放學"), ("001", "兔子"), ("03", "踩")])

    def test_lines_without_names_are_numbered_in_order(self):
        rows = speech.parse_lines("\n".join(f"第 {k} 句" for k in range(1, 1001)))
        self.assertEqual((rows[0][0], rows[-1][0]), ("0001", "1000"))

    def test_bad_names_say_which_line(self):
        for bad in ("a/b｜字", "有 空格｜字", "｜字", ".hidden｜字"):
            with self.assertRaises(speech.SpeechError) as e:
                speech.parse_lines("01｜好\n" + bad)
            self.assertIn("第 2 行", str(e.exception))

    def test_duplicate_names_and_empty_text(self):
        with self.assertRaises(speech.SpeechError):
            speech.parse_lines("a｜一\nA｜二")
        with self.assertRaises(speech.SpeechError):
            speech.parse_lines("a｜  ")

    def test_too_long_line(self):
        with self.assertRaises(speech.SpeechError):
            speech.parse_lines("字" * (speech.MAX_LINE + 1))

    def test_chunks_and_pack_round_trip(self):
        lines = [(f"{k:02}", f"第{k}句") for k in range(1, 46)]
        parts = speech.chunks(lines, 20)
        self.assertEqual([len(p) for p in parts], [20, 20, 5])
        back = speech.unpack(speech.pack(parts[2], "Snug Balcony", "慢一點"))
        self.assertEqual(back, (parts[2], "Snug Balcony", "慢一點"))
        with self.assertRaises(speech.SpeechError):
            speech.chunks(lines, speech.MAX_BATCH + 1)

    def test_request_says_names_voice_style_and_word_for_word(self):
        text = speech.request_text([("01", "我做措了"), ("02", "兔子")], "Snug Balcony", "語速設成平常的 85%")
        for want in ("01.mp3", "Snug Balcony", "85%", "一字不改", "01｜我做措了", "02｜兔子", "跳過那一行", "不要停下來問"):
            self.assertIn(want, text)
        self.assertNotIn("聲音用", speech.request_text([("01", "好")]))


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def file(self, name: str, data: bytes = b"mp3") -> Path:
        p = self.dir / name
        p.write_bytes(data)
        return p

    def test_files_match_lines_by_name(self):
        files = [self.file("01.MP3"), self.file("02.wav"), self.file("notes.txt")]
        done, missing = speech.collect(files, [("01", "一"), ("02", "二"), ("03", "三")], self.dir)
        self.assertEqual([p.name for p in done], ["01.mp3", "02.wav"])
        self.assertEqual(missing, ["03"])
        self.assertFalse(any(p.name.startswith(".unzip-") for p in self.dir.iterdir()))

    def test_a_zip_of_the_batch_is_unpacked(self):
        z = self.dir / "batch.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("國語練習/01A.mp3", b"one")
            f.writestr("國語練習/02A.mp3", b"two")
            f.writestr("國語練習/清單.txt", "01A 放學")
            f.writestr("../evil/03A.mp3", b"three")  # 路徑只取檔名：不會寫到別的資料夾
        done, missing = speech.collect([z], [("01A", "放學"), ("02A", "兔子"), ("03A", "踩")], self.dir)
        self.assertEqual(sorted(p.name for p in done), ["01A.mp3", "02A.mp3", "03A.mp3"])
        self.assertEqual(missing, [])
        self.assertEqual((self.dir / "02A.mp3").read_bytes(), b"two")
        self.assertFalse((self.dir.parent / "evil").exists())

    def test_one_line_takes_whatever_single_file_came_back(self):
        done, missing = speech.collect([self.file("星期-垃圾-危險.mp3")], [("speak-1", "星期、垃圾、危險")], self.dir)
        self.assertEqual(([p.name for p in done], missing), (["speak-1.mp3"], []))

    def test_speaking_a_line_again_replaces_the_old_file(self):
        self.file("01.wav", b"old")
        speech.collect([self.file("new-01.mp3")], [("01", "一")], self.dir)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["01.mp3"])

    def test_missing_in_out_dir(self):
        self.file("01.mp3")
        self.assertEqual(speech.missing_in(self.dir, [("01", "一"), ("02", "二")]), [("02", "二")])
        self.assertEqual(speech.missing_in(self.dir / "nope", [("01", "一")]), [("01", "一")])


class ParseSpeakTest(unittest.TestCase):
    def test_options(self):
        o = kit.parse_speak(["--voice", "Snug Balcony", "--speed=85", "--out", "D:/voice", "你好", "--and", "再見"])
        self.assertEqual((o["voice"], o["speed"], o["out"], o["texts"]), ("Snug Balcony", 85, "D:/voice", ["你好", "再見"]))
        self.assertEqual(kit.parse_speak(["--lines", "稿.txt", "--batch", "10", "--force"])["batch"], 10)

    def test_bad_numbers_stop_with_a_message(self):
        for args in (["--speed", "fast"], ["--speed", "500"], ["--batch", "0"]):
            with self.assertRaises(SystemExit):
                kit.parse_speak(args)


class ParseSpeakTextTest(unittest.TestCase):
    def test_text_file_and_name(self):
        o = kit.parse_speak(["--text", "D:/文章.txt", "--name", "第一課", "--voice", "Snug Balcony"])
        self.assertEqual((o["text"], o["name"], o["voice"], o["texts"]), ("D:/文章.txt", "第一課", "Snug Balcony", []))


class SplitTextTest(unittest.TestCase):
    """長的文章切成一段一段：照段落、句子切，短的句子併在一起，字一個都不改"""

    def test_a_heading_is_its_own_segment_and_short_sentences_are_packed(self):
        text = "第一課　春天\n\n春天來了。花開了，草也綠了。\n小鳥在樹上唱歌！\n\n夏天很熱。"
        self.assertEqual(speech.split_text(text), ["第一課 春天", "春天來了。花開了，草也綠了。小鳥在樹上唱歌！", "夏天很熱。"])

    def test_english_lines_are_joined_with_a_space_and_numbers_are_not_cut(self):
        text = "The price is 3.5 dollars and it\nis cheap. That is all."
        self.assertEqual(speech.split_text(text, limit=50), ["The price is 3.5 dollars and it is cheap.", "That is all."])
        self.assertEqual(speech.split_text(text, limit=30), ["The price is 3.5 dollars and", "it is cheap. That is all."])

    def test_a_long_sentence_is_cut_at_commas_then_by_length(self):
        sentence = "，".join(["一二三四五六七八九十"] * 6) + "。"
        segs = speech.split_text(sentence, limit=25)
        self.assertTrue(all(len(x) <= 25 for x in segs))
        self.assertEqual("".join(segs), sentence)
        self.assertEqual(speech.split_text("甲" * 60, limit=25), ["甲" * 25, "甲" * 25, "甲" * 10])

    def test_nothing_to_say(self):
        self.assertEqual(speech.split_text("……\n\n——"), [])

    def test_numbered(self):
        self.assertEqual(speech.numbered(["甲", "乙"]), [("001", "甲"), ("002", "乙")])
        self.assertEqual(speech.numbered(["字"] * 1200)[-1][0], "1200")


class PreparePartsTest(unittest.TestCase):
    """段落資料夾：再唸一次時，字沒改的段落留著，改過、多出來的拿掉"""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="kit-parts-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_changed_and_extra_segments_are_removed(self):
        speech.prepare_parts(self.dir, [("001", "甲"), ("002", "乙"), ("003", "丙")])
        for n in ("001", "002", "003"):
            (self.dir / f"{n}.mp3").write_bytes(b"x")
        removed = speech.prepare_parts(self.dir, [("001", "甲"), ("002", "乙改了")])
        self.assertEqual(removed, 2)
        self.assertEqual(sorted(p.name for p in self.dir.glob("*.mp3")), ["001.mp3"])
        self.assertEqual(speech.parse_lines((self.dir / speech.MANIFEST).read_text(encoding="utf-8-sig")),
                         [("001", "甲"), ("002", "乙改了")])
        self.assertEqual(speech.audio_of(self.dir, "001"), self.dir / "001.mp3")
        self.assertIsNone(speech.audio_of(self.dir, "002"))


class FakeSpeaker:
    key, name, quiet, has_usage, makes_speech, makes_video = "muse", "Muse", False, False, True, False

    def __init__(self, skip: set[str] = frozenset()):
        self.skip, self.batches = set(skip), []

    def label(self, n):
        return f"Muse 帳號 {n}"

    def speak(self, n, prompt, out_dir, say):
        lines, _, _ = speech.unpack(prompt)
        self.batches.append([name for name, _ in lines])
        files = []
        for name, words in lines:
            if name in self.skip:
                continue
            f = out_dir / f"{name}.mp3"
            f.write_text(words, encoding="utf-8")
            files.append(f)
        return Result("ok", files) if files else Result("fail", message=f"Muse 帳號 {n}：沒有回語音檔")

    def all_failed_speech_text(self):
        return "每個 Muse 帳號都沒有唸出來"

    def no_account_text(self):
        return "還沒登入"


class KitSpeakTextTest(Base):
    """kit speak --text：切段、分批唸、全部唸好才接成一個 mp3（接的工具換成假的）"""

    ARTICLE = "\n\n".join(f"第 {k} 段的第一句話。第 {k} 段的第二句話，比較長一點點。" for k in range(1, 13))

    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.dir = Path(tempfile.mkdtemp(prefix="kit-speak-text-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.article = self.dir / "課文.txt"
        self.article.write_text(self.ARTICLE, encoding="utf-8")
        self.joined: list[list[str]] = []
        self.lines: list[str] = []

    def fake_join(self, files, out, gap=speech.GAP):
        self.joined.append([f.name for f in files])
        out.write_bytes(b"mp3")
        return ""

    def run_it(self, svc, *extra) -> int:
        with mock.patch.object(kit, "get", return_value=svc), mock.patch.object(speech, "join_audio", self.fake_join), \
                mock.patch.object(kit, "_say", self.lines.append):
            return kit.cmd_speak(["--text", str(self.article), "--out", str(self.dir), *extra])

    def test_segments_are_spoken_in_batches_then_joined_in_order(self):
        svc = FakeSpeaker()
        self.assertEqual(self.run_it(svc), 0)
        segs = speech.split_text(self.ARTICLE)
        self.assertEqual([len(b) for b in svc.batches], [10] * (len(segs) // 10) + ([len(segs) % 10] if len(segs) % 10 else []))
        self.assertEqual(self.joined, [[f"{k:03d}.mp3" for k in range(1, len(segs) + 1)]])
        self.assertTrue((self.dir / "課文.mp3").is_file())
        parts = self.dir / "課文-段落"
        self.assertEqual((parts / "001.mp3").read_text(encoding="utf-8"), segs[0])
        self.assertTrue((parts / speech.MANIFEST).is_file())

    def test_a_missing_segment_is_retried_and_nothing_is_joined_until_all_are_there(self):
        self.assertEqual(self.run_it(FakeSpeaker(skip={"003"})), 2)
        self.assertEqual(self.joined, [])
        self.assertFalse((self.dir / "課文.mp3").exists())
        self.assertTrue(any("003" in line and "沒唸出來" in line for line in self.lines))
        again = FakeSpeaker()  # 再執行一次：只唸缺的那一段，接起來
        self.assertEqual(self.run_it(again), 0)
        self.assertEqual(again.batches, [["003"]])
        self.assertEqual(len(self.joined), 1)

    def test_name_option_and_long_text_without_a_file(self):
        svc = FakeSpeaker()
        with mock.patch.object(kit, "get", return_value=svc), mock.patch.object(speech, "join_audio", self.fake_join), \
                mock.patch.object(kit, "_say", self.lines.append):
            code = kit.cmd_speak(["--out", str(self.dir), "--name", "長的", "一二三四五。" * 120])
        self.assertEqual(code, 0)
        self.assertTrue((self.dir / "長的.mp3").is_file())
        self.assertGreater(len(self.joined[0]), 1)


class MuseSpeakTest(Base):
    """Muse.speak：請 Muse 唸一批，只拿這次的語音檔、照名字改名，少了的句子說出來"""

    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.out = self.work / "voice"
        self.out.mkdir()
        self.svc = Muse()
        patches = [
            mock.patch.object(muse, "read_cookies", return_value={"hatch_sess": "test"}),
            mock.patch.dict(os.environ, {"FAKE_MUSE": str(self.work / "scenario.json")}),
            muse.use_command([sys.executable, str(FAKE)], 30),
        ]
        for p in patches:
            p.__enter__()
            self.addCleanup(p.__exit__, None, None, None)

    def scenario(self, mine: list[str], others: list[str] = ()) -> None:
        (self.work / "scenario.json").write_text(json.dumps({"mine": mine, "others": list(others), "history": "ok"}),
                                                 encoding="utf-8")

    def speak(self, lines):
        return self.svc.speak(1, speech.pack(lines, "Snug Balcony", ""), self.out, lambda *_: None)

    def test_a_batch_comes_back_named_by_line(self):
        self.scenario(["01.mp3", "02.mp3", "清單.txt"], others=["別人的.webp"])
        result = self.speak([("01", "放學"), ("02", "兔子")])
        self.assertEqual((result.status, sorted(p.name for p in result.files)), ("ok", ["01.mp3", "02.mp3"]))
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["01.mp3", "02.mp3"])  # 文字檔、別人的圖都沒留
        sent = (self.work / "scenario.sent").read_text(encoding="utf-8")
        self.assertIn("01｜放學", sent)
        self.assertIn("Snug Balcony", sent)

    def test_some_lines_missing_is_still_ok_with_a_note(self):
        self.scenario(["01.mp3"])
        result = self.speak([("01", "放學"), ("02", "兔子")])
        self.assertEqual(result.status, "ok")
        self.assertIn("少了 1 句", result.message)
        self.assertIn("02", result.message)

    def test_no_audio_is_a_failure(self):
        self.scenario(["picture.webp"])
        result = self.speak([("01", "放學")])
        self.assertEqual(result.status, "fail")
        self.assertEqual(list(self.out.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
