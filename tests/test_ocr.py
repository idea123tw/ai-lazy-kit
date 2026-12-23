"""OCR（kit ocr，圖片、PDF 轉成文字）：怎麼請它寫、接起來、Markdown 轉成純文字（ocr.py），
Gemini 一段一段轉（假的 Gemini 對話），kit ocr 整個流程（假的服務、假的 doc_tools）。不連網路、不開 Chrome。
doc_tools.py 真的做 Word 檔的部分要有 python-docx 才跑（uv run --with python-docx …）。"""
import importlib.util
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from kit_test_env import Base

import kit
import mcp_server
import ocr
from services import Result
from services import gemini

PAGE1 = "=== 第 1 頁 ==="


class PromptTest(unittest.TestCase):
    def test_first_prompt_says_pages_markdown_and_no_code(self):
        part = ocr.unpack(ocr.pack([Path("a.png"), Path("b.png")], 6, 7, "part-002", "表格照原本的欄位"))
        text = ocr.first_prompt(part)
        for want in ("2 張圖片", "第 6 到第 7 頁", "Markdown", "不要寫程式", "=== 第 N 頁 ===", ocr.END, "表格照原本的欄位"):
            self.assertIn(want, text)
        one = ocr.first_prompt(ocr.unpack(ocr.pack([Path("a.png")], 1, 1, "part-001")))
        self.assertIn("第 1 頁", one)
        self.assertNotIn("另外", one)

    def test_more_prompt_says_where_it_stopped(self):
        text = ocr.more_prompt(f"{PAGE1}\n甲\n=== 第 2 頁 ===\n最後一句")
        self.assertIn("寫到第 2 頁", text)
        self.assertIn("最後一句", text)

    def test_finished_nothing_more_and_not_a_document(self):
        self.assertTrue(ocr.finished(f"{PAGE1}\n字\n{ocr.END}\n希望有幫助"))
        self.assertTrue(ocr.finished("短短的"))
        self.assertFalse(ocr.finished("字" * ocr.LONG))
        self.assertTrue(ocr.nothing_more("已經全部寫完了。"))
        self.assertTrue(ocr.nothing_more(ocr.END))
        self.assertFalse(ocr.nothing_more("=== 第 3 頁 ===\n接著的字"))
        self.assertFalse(ocr.nothing_more(f"最後一行\n{ocr.END}"))  # 短，但是是文件的字
        self.assertTrue(ocr.not_a_document("抱歉，我沒有看到附加的圖片。"))
        self.assertTrue(ocr.not_a_document(""))
        self.assertFalse(ocr.not_a_document(f"{PAGE1}\n無法出席的名單"))  # 有頁碼：是內容
        self.assertFalse(ocr.not_a_document("收據\n金額 300 元"))


class CleanJoinTest(unittest.TestCase):
    def test_code_it_wrote_before_the_first_page_is_dropped(self):
        reply = "import pypdfium2 as pdfium\nprint(len(pdf))\n\nPage count: 5\n[]\n\n[]\n" + f"{PAGE1}\n\n標題"
        self.assertEqual(ocr.clean(reply), [PAGE1, "", "標題"])

    def test_text_before_the_first_page_is_kept_when_it_is_not_code(self):
        self.assertEqual(ocr.clean("第一頁忘了寫頁碼\n=== 第 2 頁 ===\n乙"), ["第一頁忘了寫頁碼", "=== 第 2 頁 ===", "乙"])

    def test_intro_fence_end_and_chatter_are_dropped(self):
        reply = f"好的，以下是辨識結果：\n```markdown\n{PAGE1}\n內容 [cite: 1]\n```\n{ocr.END}\n希望對你有幫助！"
        self.assertEqual(ocr.clean(reply), [PAGE1, "內容"])

    def test_join_drops_lines_repeated_when_continuing(self):
        text = ocr.join([f"{PAGE1}\n甲\n乙", "乙\n丙\n" + ocr.END])
        self.assertEqual(text, f"{PAGE1}\n甲\n乙\n\n丙\n")

    def test_assemble_marks_missing_pages_and_adds_a_page_number(self):
        md = ocr.assemble([(1, 5), (6, 10), (11, 12)], ["沒寫頁碼的字", None, "=== 第 11 頁 ===\n尾"])
        self.assertTrue(md.startswith(f"{PAGE1}\n\n沒寫頁碼的字"))
        self.assertIn(f"=== 第 6 頁 ===\n\n{ocr.NOT_DONE}（第 6 到第 10 頁）", md)
        self.assertEqual(ocr.missing_pages([(1, 5), (6, 10)], ["字", " "]), [(6, 10)])


class MarkdownTest(unittest.TestCase):
    MD = (f"{PAGE1}\n\n# 報價單\n\n公司：**好朋友**有限公司\n地址：台北市\n\n"
          "| 品名 | 數量 | 備註 |\n|---|---:|---|\n| 蘋果 | 3 | 特價<br>限量 |\n| A\\|B | 1 | |\n\n"
          "- 第一點\n  - 子項目\n1. 原本的一\n2) 原本的二\n\n---\n\n=== 第 2 頁 ===\n\n（這一頁沒有文字）\n")

    def test_blocks(self):
        kinds = [b["type"] for b in ocr.blocks(self.MD)]
        self.assertEqual(kinds, ["page", "heading", "para", "table", "item", "item", "item", "item", "rule", "page", "para"])
        table = next(b for b in ocr.blocks(self.MD) if b["type"] == "table")
        self.assertEqual(table["rows"], [["品名", "數量", "備註"], ["蘋果", "3", "特價\n限量"], ["A|B", "1", ""]])
        items = [b for b in ocr.blocks(self.MD) if b["type"] == "item"]
        self.assertEqual([(b["level"], b["numbered"], b["marker"]) for b in items],
                         [(0, False, "-"), (1, False, "-"), (0, True, "1."), (0, True, "2)")])

    def test_plain_text_keeps_pages_and_tabs_table_columns(self):
        text = ocr.to_text(self.MD)
        self.assertTrue(text.startswith("──── 第 1 頁 ────\n\n報價單\n\n公司：好朋友有限公司\n地址：台北市\n"))
        self.assertIn("品名\t數量\t備註\n蘋果\t3\t特價 限量\nA|B\t1\t\n", text)
        self.assertIn("• 第一點\n  • 子項目\n1. 原本的一\n2) 原本的二", text)
        self.assertIn("──── 第 2 頁 ────\n\n（這一頁沒有文字）\n", text)

    def test_inline_marks(self):
        self.assertEqual(ocr.runs("**粗** 和 *斜* 和 file_name_here"),
                         [("粗", True, False), (" 和 ", False, False), ("斜", False, True), (" 和 file_name_here", False, False)])
        self.assertEqual(ocr.plain(r"價格 \*含稅\*"), "價格 *含稅*")


class SaveTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="kit-ocr-save-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_targets_never_overwrite_either_file(self):
        self.assertEqual(ocr.targets("報表", self.dir), (self.dir / "報表.docx", self.dir / "報表.txt"))
        (self.dir / "報表.txt").write_text("舊的", encoding="utf-8")
        self.assertEqual(ocr.targets("報表", self.dir), (self.dir / "報表-2.docx", self.dir / "報表-2.txt"))

    def test_name_for(self):
        self.assertEqual(ocr.name_for([Path("合約-1.jpg")]), "合約-1")
        self.assertEqual(ocr.name_for([Path("合約-1.jpg"), Path("合約-2.jpg")]), "合約-1等2個")


class DocToolsTest(unittest.TestCase):
    """真的做一個 Word 檔（要有 python-docx：uv run --with python-docx …，沒有就跳過）"""

    def test_docx_has_headings_tables_and_page_breaks(self):
        if importlib.util.find_spec("docx") is None:
            self.skipTest("沒有 python-docx")
        folder = Path(tempfile.mkdtemp(prefix="kit-docx-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        (folder / "doc.md").write_text(MarkdownTest.MD, encoding="utf-8")
        sys.path.insert(0, str(Path(ocr.__file__).parent))
        import doc_tools
        doc_tools.docx(folder / "doc.md", folder / "out.docx", "報價單")
        from docx import Document
        d = Document(str(folder / "out.docx"))
        self.assertEqual([p.style.name for p in d.paragraphs if p.text == "報價單"], ["Heading 1"])
        self.assertEqual([c.text for c in d.tables[0].rows[1].cells], ["蘋果", "3", "特價\n限量"])
        self.assertTrue(any(p.paragraph_format.page_break_before and "第 2 頁" in p.text for p in d.paragraphs))


class KitArgsTest(unittest.TestCase):
    def test_files_and_note(self):
        o = kit.parse_ocr(["--via", "gemini", "a.JPG", "表格", "照原本的欄位", "b.pdf", "--out=D:/out"])
        self.assertEqual((o["via"], o["files"], o["note"], o["out"]), ("gemini", ["a.JPG", "b.pdf"], "表格 照原本的欄位", "D:/out"))

    def test_bad_files_stop_with_a_message(self):
        folder = Path(tempfile.mkdtemp(prefix="kit-ocr-args-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        (folder / "empty.png").write_bytes(b"")
        for args in ([], [str(folder / "missing.png")], [str(folder / "empty.png")]):
            with self.assertRaises(SystemExit):
                kit.cmd_ocr(args)


class PartsTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="kit-ocr-parts-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def image(self, name: str) -> Path:
        p = self.dir / name
        p.write_bytes(b"png")
        return p

    def test_images_and_pdf_pages_are_numbered_in_order_five_a_part(self):
        images = [self.image(f"{k}.png") for k in range(1, 4)]
        pdf = self.dir / "掃描.pdf"
        pdf.write_bytes(b"%PDF")
        rendered = [str(self.dir / f"page-{k:03d}.png") for k in range(1, 5)]

        def fake_tool(args, timeout=0):
            self.assertEqual(args[:2], ["--render", str(pdf)])
            return {"pages": 4, "images": rendered}

        with mock.patch.object(ocr, "run_tool", fake_tool), mock.patch.object(kit, "_say"):
            parts = kit._ocr_parts([images[0], pdf, images[1], images[2]], self.dir)
        self.assertEqual([(p["first"], p["last"], len(p["files"])) for p in parts], [(1, 5, 5), (6, 7, 2)])
        self.assertEqual(parts[0]["files"][:2], [images[0], Path(rendered[0])])
        self.assertEqual(parts[1]["files"], [images[1], images[2]])

    def test_a_locked_pdf_stops_with_a_message(self):
        pdf = self.dir / "有密碼.pdf"
        pdf.write_bytes(b"%PDF")
        with mock.patch.object(ocr, "run_tool", return_value={"error": "encrypted"}), mock.patch.object(kit, "_say"):
            with self.assertRaises(SystemExit) as e:
                kit._ocr_parts([pdf], self.dir)
        self.assertIn("有密碼", str(e.exception))


class FakeReader:
    key, name, quiet, has_usage, makes_ocr, makes_video = "gemini", "Gemini", False, False, True, False

    def __init__(self, refuse: set[int] = frozenset()):
        self.refuse, self.calls = set(refuse), []

    def label(self, n):
        return f"Gemini 帳號 {n}"

    def ocr(self, n, prompt, out_dir, say):
        part = ocr.unpack(prompt)
        self.calls.append(part)
        if part["first"] in self.refuse:
            return Result("fail", message=f"Gemini 帳號 {n}：回的不是檔案裡的字，換下一個帳號試試")
        path = out_dir / f"{part['name']}.md"
        body = "\n\n".join(f"=== 第 {k} 頁 ===\n第 {k} 頁的字" for k in range(part["first"], part["last"] + 1))
        path.write_text(ocr.join([body + f"\n{ocr.END}"]), encoding="utf-8")  # 跟 Gemini 一樣：存的是接好的
        return Result("ok", [path])

    def all_failed_ocr_text(self):
        return "每個 Gemini 帳號都沒有轉出文字"

    def no_account_text(self):
        return "還沒登入"


class KitOcrTest(Base):
    """kit ocr 整個流程：分段、交給服務、接起來、存成 Word 和 .txt（doc_tools 換成假的）"""

    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.dir = Path(tempfile.mkdtemp(prefix="kit-ocr-run-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.images = []
        for k in range(1, 8):
            p = self.dir / f"相片{k}.jpg"
            p.write_bytes(b"jpg")
            self.images.append(p)
        self.lines: list[str] = []

    def run_it(self, reader: FakeReader, files: list[Path]) -> int:
        def fake_tool(args, timeout=0):
            if args[0] == "--docx":
                Path(args[2]).write_bytes(b"docx")
                self.md = Path(args[1]).read_text(encoding="utf-8")
                return {"ok": True}
            return {"error": "不該跑到這裡"}

        with mock.patch.object(kit, "readers", return_value=[reader]), mock.patch.object(ocr, "run_tool", fake_tool), \
                mock.patch.object(kit, "_say", self.lines.append):
            return kit.cmd_ocr([str(f) for f in files] + ["表格", "照原本的欄位"])

    def test_seven_photos_become_one_document(self):
        reader = FakeReader()
        code = self.run_it(reader, self.images)
        self.assertEqual(code, 0)
        self.assertEqual([(c["first"], c["last"]) for c in reader.calls], [(1, 5), (6, 7)])
        self.assertEqual(reader.calls[0]["note"], "表格 照原本的欄位")
        docx, txt = self.dir / "相片1等7個.docx", self.dir / "相片1等7個.txt"
        self.assertTrue(docx.is_file())
        text = txt.read_text(encoding="utf-8-sig")
        self.assertEqual(text.count("────"), 14)  # 7 頁，每頁一行頁碼（前後各一個 ────）
        self.assertIn("第 7 頁的字", text)
        self.assertNotIn(ocr.END, text + self.md)
        self.assertTrue(Path(ocr.load_history()[0]["txt"]).samefile(txt))  # 暫存資料夾可能是短路徑（RUNNER~1），比是不是同一個檔
        self.assertTrue(any("轉好了" in line for line in self.lines))

    def test_a_part_that_fails_is_marked_and_the_rest_is_kept(self):
        code = self.run_it(FakeReader(refuse={6}), self.images)
        self.assertEqual(code, 2)
        text = (self.dir / "相片1等7個.txt").read_text(encoding="utf-8-sig")
        self.assertIn("第 5 頁的字", text)
        self.assertIn(f"{ocr.NOT_DONE}（第 6 到第 7 頁）", text)
        self.assertTrue(any("第 6 到第 7 頁沒轉出來" in line for line in self.lines))

    def test_nothing_comes_back(self):
        code = self.run_it(FakeReader(refuse={1}), self.images[:2])
        self.assertEqual(code, 1)
        self.assertFalse(list(self.dir.glob("*.txt")))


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


class GeminiOcrTest(Base):
    def setUp(self):
        super().setUp()
        self.make_accounts(1)
        self.work = Path(tempfile.mkdtemp(prefix="kit-gem-ocr-"))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.image = self.work / "收據.png"
        self.image.write_bytes(b"png")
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

        prompt = ocr.pack([self.image], 1, 1, "part-001")
        with mock.patch.object(gemini, "open_client", fake_open), mock.patch.object(gemini, "remember_usage"):
            result = gemini.Gemini().ocr(1, prompt, self.work, lambda *_: None)
        self.assertTrue(client.closed)
        return result, chat

    def test_continues_in_the_same_temporary_chat(self):
        result, chat = self.run_it(f"{PAGE1}\n" + "字" * ocr.LONG, f"最後一行\n{ocr.END}")
        self.assertEqual((result.status, result.message), ("ok", ""))
        self.assertEqual(result.files[0].name, "part-001.md")
        self.assertTrue(result.files[0].read_text(encoding="utf-8").endswith("最後一行\n"))
        self.assertEqual(chat.sent[0][1], [str(self.image)])
        self.assertIsNone(chat.sent[1][1])
        self.assertTrue(all(temporary for _, _, temporary in chat.sent))  # 檔案和內容不留在 Gemini 的紀錄裡

    def test_a_reply_that_is_not_the_document_tries_the_next_account(self):
        result, _ = self.run_it("抱歉，我沒有看到附加的圖片。")
        self.assertEqual(result.status, "fail")
        self.assertIn("回的不是檔案裡的字", result.message)
        self.assertFalse((self.work / "part-001.md").exists())

    def test_limit_on_the_first_message(self):
        result, _ = self.run_it(self.exceptions.UsageLimitExceededError())
        self.assertEqual(result.status, "limit")

    def test_an_error_halfway_keeps_what_was_written(self):
        result, _ = self.run_it(f"{PAGE1}\n" + "字" * ocr.LONG, RuntimeError("網路斷了"))
        self.assertEqual(result.status, "ok")
        self.assertIn("可能少了後面", result.message)



class McpTest(unittest.TestCase):
    """MCP 的 ocr_document、speak_text：檢查參數、交給 kit 的參數、做好了回什麼（kit 換成假的）"""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="kit-mcp-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.calls: list[list[str]] = []

    def fake_kit(self, events):
        def run(args, on_event, on_line):
            self.calls.append(list(args))
            if args[0] == "speak" and "--text" in args:
                self.sent_text = Path(args[args.index("--text") + 1]).read_text(encoding="utf-8")
            for e in events:
                on_event(e)
            return 0
        return run

    def run_job(self, start, args, events):
        with mock.patch.object(mcp_server, "stream_kit", self.fake_kit(events)), mock.patch.object(mcp_server, "WAIT", 5):
            job = start(args)
            self.assertNotIsInstance(job, str, job)
            mcp_server.wait_for(job, None)
            return job, mcp_server.job_result(job, False)

    def test_tools_are_listed_and_arguments_checked(self):
        names = [t["name"] for t in mcp_server.TOOLS]
        self.assertIn("ocr_document", names)
        self.assertIn("speak_text", names)
        self.assertIn("files", mcp_server.start_ocr({}))
        self.assertIn("找不到", mcp_server.start_ocr({"files": ["C:/沒有這個/a.png"]}))
        (self.dir / "a.docx").write_bytes(b"x")
        self.assertIn("pdf", mcp_server.start_ocr({"files": [str(self.dir / "a.docx")]}))
        self.assertIn("給一個", mcp_server.start_speak({}))
        self.assertIn("speed", mcp_server.start_speak({"text": "你好", "speed": 500}))

    def test_ocr_job_returns_the_word_and_text_files_not_the_parts(self):
        image = self.dir / "收據.jpg"
        image.write_bytes(b"jpg")
        part, docx, txt = self.dir / "part-001.md", self.dir / "收據.docx", self.dir / "收據.txt"
        for f in (part, docx, txt):
            f.write_text("x", encoding="utf-8")
        events = [{"step": "ok", "account": 1, "via": "gemini", "item": 1, "files": [str(part)]},
                  {"say": "第 2 頁沒轉出來，文件裡標了「（這幾頁沒轉出來）」：可以等一下再轉一次。"},
                  {"done": 2, "files": [str(docx), str(txt)]}]
        job, result = self.run_job(mcp_server.start_ocr, {"files": [str(image)], "note": "金額照原本的寫"}, events)
        self.assertEqual(self.calls, [["ocr", str(image.resolve()), "金額照原本的寫"]])
        self.assertEqual(result["structuredContent"]["files"], [str(docx), str(txt)])
        self.assertIn("沒轉出來", result["content"][0]["text"])

    def test_long_text_goes_through_a_file_that_is_removed_afterwards(self):
        merged = self.dir / "課文.mp3"
        merged.write_bytes(b"mp3")
        article = "第一段。\n\n第二段。" * 10
        job, result = self.run_job(mcp_server.start_speak, {"text": article, "voice": "Snug Balcony", "speed": 85},
                                   [{"done": 0, "files": [str(merged)]}])
        args = self.calls[0]
        self.assertEqual(args[:3], ["speak", "--via", "muse"])
        self.assertIn("--name", args)
        self.assertEqual(args[args.index("--speed") + 1], "85")
        self.assertEqual(self.sent_text, article)
        self.assertFalse(Path(args[args.index("--text") + 1]).exists())
        self.assertEqual(result["structuredContent"]["files"], [str(merged)])

    def test_short_text_is_passed_as_is(self):
        self.run_job(mcp_server.start_speak, {"text": "你好"}, [{"done": 0, "files": []}])
        self.assertEqual(self.calls, [["speak", "--via", "muse", "你好"]])

if __name__ == "__main__":
    unittest.main()
