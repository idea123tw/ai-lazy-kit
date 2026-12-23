"""別的專案叫的圖放進 img/<專案>/（#10）。只用暫存資料夾，不畫圖。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import kit_test_env  # noqa: F401

import app
import kit
import kitrun
import mcp_server
import projects
import runner


class DetectTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.top = Path(self.dir.name).resolve()
        p = mock.patch.object(projects.tempfile, "gettempdir", return_value=str(self.top / "temp"))
        p.start()
        self.addCleanup(p.stop)

    def make(self, path: str) -> Path:
        f = self.top / path
        f.mkdir(parents=True)
        return f

    def test_project_is_the_git_root_or_the_folder(self):
        inner = self.make("我的網站/src/pages")
        self.assertEqual(projects.detect(inner), "pages")
        (self.top / "我的網站" / ".git").mkdir()
        self.assertEqual(projects.detect(inner), "我的網站")

    def test_not_a_project(self):
        self.assertEqual(projects.detect(projects.ROOT), "")
        self.assertEqual(projects.detect(projects.ROOT / "tools"), "")
        self.assertEqual(projects.detect(Path.home()), "")
        self.assertEqual(projects.detect(Path(self.top.anchor)), "")
        self.assertEqual(projects.detect(self.make("temp/x")), "")
        self.assertEqual(projects.detect(self.top / "沒有這個資料夾"), "")
        self.assertEqual(projects.detect(None), "")

    def test_names_cannot_leave_img(self):
        for raw, want in (("../..", ""), ("a/b", "a-b"), (r"C:\x", "C-x"), (" 我的 專案. ", "我的 專案"), (".git", "git"),
                          ("con", "con-1"), ("第三課-段落", "第三課"), ("", "")):
            self.assertEqual(projects.clean(raw), want, raw)
            self.assertTrue(projects.in_img(projects.folder(raw)), raw)

    def test_take(self):
        self.assertEqual(projects.take(["--project", "網站", "一隻貓"]), ("網站", ["一隻貓"]))
        self.assertEqual(projects.take(["一隻貓", "--project=網站"]), ("網站", ["一隻貓"]))
        self.assertEqual(projects.take(["一隻貓"], str(self.make("blog"))), ("blog", ["一隻貓"]))
        self.assertEqual(projects.take(["--project", "", "貓"], str(self.top / "blog")), ("", ["貓"]))  # 空的＝就要 img


class KitTest(unittest.TestCase):
    def test_draw_video_speak_use_the_folder(self):
        with mock.patch.object(kit, "_make", return_value=0) as made, mock.patch.dict(os.environ, {"AI_KIT_FROM": ""}):
            kit.main(["draw", "--project", "網站", "--count", "2", "一隻貓"])
            self.assertEqual(made.call_args.args[1], ["一隻貓"] * 2)
            self.assertEqual(made.call_args.kwargs["out_dir"], runner.IMG / "網站")
            kit.main(["video", "--via", "gemini", "--project", "網站", "一隻貓在跑"])
            self.assertEqual(made.call_args.args[:2], ("gemini", ["一隻貓在跑"]))
            self.assertEqual(made.call_args.kwargs["out_dir"], runner.IMG / "網站")
            kit.main(["draw", "一隻貓"])
            self.assertEqual(made.call_args.kwargs["out_dir"], runner.IMG)

    def test_retry_with_a_new_version_keeps_the_folder(self):
        svc = mock.Mock(key="gemini")
        args = runner._again_args(svc, "draw", ["貓", "狗"], None, runner.IMG / "網站")
        self.assertEqual(args, ["draw", "--via", "gemini", "--project", "網站", "貓", "--and", "狗"])
        self.assertEqual(runner._again_args(svc, "draw", ["貓"], None), ["draw", "--via", "gemini", "貓"])
        with mock.patch.dict(os.environ, {"AI_KIT_FROM": "D:/別的專案"}):  # 視窗、重畫再叫的 kit.py 不看這個
            self.assertNotIn("AI_KIT_FROM", kitrun.kit_env())

    def test_howto_has_the_commands_and_the_name(self):
        text = projects.howto("我的網站")
        self.assertIn('draw --project "我的網站"', text)
        self.assertIn(str(projects.ROOT / "tools" / "kit.ps1"), text)
        self.assertIn(str(projects.ROOT / "img" / "我的網站"), text)


class McpTest(unittest.TestCase):
    def test_project_goes_to_the_command(self):
        seen = []
        with mock.patch.object(mcp_server, "stream_kit", side_effect=lambda args, *a: seen.append(args) or 1), \
                mock.patch.object(mcp_server, "may_use", return_value=False):
            for args, want in (({"project": "a/b"}, "a-b"), ({}, "blog")):
                with mock.patch.object(projects, "detect", return_value="blog"):
                    mcp_server.start_job("draw", {"prompt": "貓", **args}).done.wait(5)
                self.assertEqual(seen[-1][seen[-1].index("--project") + 1], want)
                with mock.patch.object(projects, "detect", return_value="blog"):
                    mcp_server.start_speak({"text": "你好", **args}).done.wait(5)
                self.assertEqual(seen[-1][seen[-1].index("--project") + 1], want)


class WindowTest(unittest.TestCase):
    """視窗「最近的作品」也看得到專案資料夾裡的"""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.img = Path(self.dir.name).resolve()
        p = mock.patch.object(app, "IMG", self.img)
        p.start()
        self.addCleanup(p.stop)
        for i, name in enumerate(("a.webp", "網站/b.webp", "網站/b.png", "網站/c.mp3", "課文-段落/001.mp3", ".drawing-x/d.webp", "網站/深/e.webp")):
            f = self.img / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"x")
            os.utime(f, (1_700_000_000 + i, 1_700_000_000 + i))

    def test_lists_works_in_project_folders(self):
        self.assertEqual([w["name"] for w in app.recent_works(1_700_000_100)["all"]], ["網站/b.webp", "a.webp"])
        self.assertEqual([s["name"] for s in app.recent_sounds()], ["網站/c.mp3"])
        self.assertTrue(app.recent_works(0)["all"][0]["url"].startswith("/img/%E7%B6%B2%E7%AB%99/b.webp?v="))

    def test_only_files_inside_img(self):
        self.assertEqual(app.work_file("網站/b.webp"), self.img / "網站" / "b.webp")
        for bad in ("../a.webp", "網站/../a.webp", "網站/深/e.webp", ".drawing-x/d.webp", "/a.webp", "C:/a.webp", r"網站\b.webp", "網站/", ""):
            self.assertIsNone(app.work_file(bad), bad)


if __name__ == "__main__":
    unittest.main()
