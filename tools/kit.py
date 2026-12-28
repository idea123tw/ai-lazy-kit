# /// script
# requires-python = ">=3.10"
# dependencies = ["websocket-client", "gemini_webapi"]
# ///
"""AI 懶人包的 Python 入口（由 tools/kit.ps1 呼叫；使用者和 AI 都用 kit.ps1，不用直接跑這支）。

用法：
  uv run tools/kit.py draw [--via 服務] "描述"   畫一張圖（沒寫 --via 就用 Muse）
  uv run tools/kit.py draw --count 4 "描述" [--and "描述2" …]   一次畫好幾張（分給不同帳號同時畫，一次最多 10 張）
  uv run tools/kit.py draw --image 圖檔 "描述"    附上參考圖畫（--image 可以給好幾個，最多 4 張）
  uv run tools/kit.py video [--via 服務] "描述"  做一段影片（沒寫 --via 就用第一個能做影片的服務）
  uv run tools/kit.py transcribe [--via 服務] "錄音檔" [另外的要求]   錄音轉逐字稿，存成錄音旁邊同名的 .txt
                                                 （沒寫 --via 就先用 NotebookLM 整個錄音一次轉；不行再換 Gemini：長的切成 20 分鐘一段；
                                                  最後才是 Muse：只能轉很短的。有寫另外的要求就先用 Gemini：NotebookLM 不看要求）
                                                 （NotebookLM 轉的會再請它猜每一句是誰說的；Gemini 一段一段轉的，請它把每一段的說話者對起來。
                                                  不要的話加 --no-speakers）
  uv run tools/kit.py speakers "逐字稿.txt" [另外的說明]   標出逐字稿裡是誰說的（寫回同一個檔；標過的會重新猜）
  uv run tools/kit.py speakers "逐字稿.txt" --rename "說話者 1" "王經理" [--line 第幾行]   改說話的人的名字（改成已經有的名字＝合在一起）
  uv run tools/kit.py fix "逐字稿.txt" "錯的字" "對的字"   把整份逐字稿裡的錯字換掉（同音字寫錯的）
  uv run tools/kit.py speak [--voice 聲音] [--speed 85] [--style 怎麼唸] [--out 資料夾] "要唸的字" [--and "第二句" …]
                                                 唸稿（文字轉語音）：一句一個 mp3（沒寫 --out 就存在 img）；
                                                 聲音的名字用 muse voices --search Chinese 查；--speed 是平常的幾 %（100＝平常）
  uv run tools/kit.py speak --lines 稿子.txt [--batch 20] [--force] …   稿子一行一句（「名字｜要唸的字」指定檔名，沒寫就 001、002…）；
                                                 好幾批分給不同帳號同時唸；資料夾裡已經有的句子跳過（--force 全部重唸），沒唸出來的再補一次
  uv run tools/kit.py speak --text 文章.txt [--name 名字] …   長的文章：自動切段、分給不同帳號同時唸，唸好接成一個 <名字>.mp3
                                                 （每一段在「<名字>-段落」資料夾；再執行一次只補沒唸好、或字改過的段落）。
                                                 直接給比一句長的字也一樣
  uv run tools/kit.py ocr [--via 服務] [--out 資料夾] 檔案… [另外的要求]   圖片、PDF 轉成文字（OCR），存成第一個檔案旁邊的
                                                 Word（.docx）和純文字（.txt）。好幾個檔案照順序接成一份；好幾頁的分段給不同帳號同時轉
  uv run tools/kit.py check                      每個帳號、每個服務有沒有登入
  uv run tools/kit.py login [N|new]              打開第 N 個帳號（new＝新增一個）的專用 Chrome 視窗讓使用者登入
  uv run tools/kit.py accounts [add|name|disable|enable|logout|remove] …   帳號管理（kit accounts help 看說明）
  uv run tools/kit.py status [--json] [--cached] [--account N]   每個帳號還剩多少額度（--cached：只看上次記下的，不重新查；--account：只看第 N 個）
  uv run tools/kit.py muse [--account N] <…>     muse-cli 的其他指令
  uv run tools/kit.py update                     現在就看懶人包、Muse 工具、Gemini 工具有沒有新版（平常每天自動在背景看一次）
  uv run tools/kit.py version                    懶人包和畫圖工具現在的版本
  uv run tools/kit.py howto [專案名稱]            印出一段可以貼到別的專案 CLAUDE.md／AGENTS.md 的使用說明
  （draw、video、speak 可以加 --project 名稱：存進 img/<名稱>/；沒寫就看是從哪個專案的資料夾執行的，見 projects.py）
  uv run tools/kit.py mcp [setup|remove]         讓別的專案的 AI 也能用懶人包畫圖（登記 MCP 服務到 Claude Code、OpenCode）

服務：muse、gemini；只能轉逐字稿的 notebooklm（清單在 tools/services/__init__.py）。OCR 現在只有 Gemini，唸稿只有 Muse。

視窗程式（tools/app.py）跑 draw、video（MCP 服務還有 transcribe）時會設環境變數 AI_KIT_EVENTS=1：進度改成一行一個 JSON 印到 stdout
（{"say": 訊息}、{"step": 種類, "account": 編號, "via": 服務}、{"notice": 自動更新的訊息}、最後 {"done": 結束代碼, "files": [檔案]}），
其他輸出（muse-cli 的回覆這些）改印到 stderr。一次畫好幾張時，跟某一張有關的 step 多一個 "item"（第幾張，從 1 算；種類見 runner.py）。
逐字稿（#25）另外有：{"stage": "split"}（先看錄音多長、要不要切）、
{"parts": [{"start": 秒, "length": 秒}, …], "duration": 秒}（長錄音切成幾段；之後每一段的 step 都帶 "item"＝第幾段）、
{"part_done": 第幾段, "ok": true/false}、{"saved": 逐字稿的路徑}（長錄音每轉好一段就先存一次）、
{"stage": "speakers"}（轉好了，接著標說話的人）、{"spk": 做到第幾批, "of": 共幾批}、{"speakers": "ok"／"failed", "names": [名字]}。
kit speakers 也送 {"spk"…}、{"speakers"…}，最後 {"done": 結束代碼, "files": [逐字稿]}。
kit ocr：{"stage": "pages"}（看有幾頁、把 PDF 轉成圖片）、{"parts": [{"first": 頁, "last": 頁}, …], "pages": 共幾頁}
（之後每一段的 step 都帶 "item"＝第幾段）、{"part_done": 第幾段, "ok": true/false}、{"stage": "docx"}（做成 Word 檔），
最後 {"done": 結束代碼, "files": [Word 檔, 純文字檔]}。
kit speak：{"spoken": 唸好幾句（段）, "of": 共幾句}（每唸好一批送一次）、一批一批的 step（"item"＝這一輪的第幾批）、
{"stage": "join"}（接成一個檔），最後 {"done": 結束代碼, "files": [接好的 mp3]（--text）或每一句的語音檔}。
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ocr  # noqa: E402
import projects  # noqa: E402
import runner  # noqa: E402
import speakers  # noqa: E402
import speech  # noqa: E402
import status  # noqa: E402
import transcript  # noqa: E402
import updater  # noqa: E402
from accounts import (MAX_ACCOUNTS, accounts, disabled, display, last_login, load_state, login_hint,  # noqa: E402
                      next_free, profile, remove_account, set_disabled, set_name)
from chrome_login import LoginError, open_window  # noqa: E402
from services import SERVICES, get, labellers, logins, readers, transcribers  # noqa: E402


EVENTS = None  # 視窗程式要的進度輸出（AI_KIT_EVENTS=1 時是原本的 stdout）


def emit(**event) -> None:
    """印一行給視窗程式看的 JSON（只用英數字元，不管主控台是什麼編碼都不會壞）"""
    try:
        EVENTS.write(json.dumps(event) + "\n")
        EVENTS.flush()
    except (AttributeError, OSError, ValueError):
        pass  # 視窗不在了：照樣做完，檔案還是會存進 img


def _make(via: str, prompts: list[str], job: str = "draw", files: list[Path] | None = None,
          out_dir: Path = runner.IMG, last: bool = True, got: list | None = None, announce_done: bool = True) -> int:
    """畫一張（make）或好幾張（make_many）。結束代碼：0＝都做好了、2＝做好一部分、1＝都沒有。
    files：參考圖（draw）或錄音（transcribe）。last＝False：沒做出來的話還會換別的服務再試（先不送 done）。
    got：給一個 list 的話，做好的檔案加進去"""
    svc = get(via)
    if EVENTS is None:
        code, made = runner.make_many(svc, prompts, job=job, files=files, out_dir=out_dir)
        if got is not None:
            got += made
        return code

    def step(kind: str, n: int | None = None, item: int | None = None, **extra) -> None:
        emit(step=kind, account=n, via=svc.key, **({"item": item} if item is not None else {}), **extra)

    code, made = runner.make_many(svc, prompts, say=lambda msg: emit(say=msg), job=job, step=step, files=files,
                                  out_dir=out_dir)
    if got is not None:
        got += made
    if (last or code == 0) and (announce_done or code != 0):  # 還要標說話的人：標好才送 done
        emit(done=code, files=[str(p) for p in made])
    return code


IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".bmp")
MAX_IMAGES = 4
MAX_IMAGE_SIZE = 20 * 1024 * 1024


def take_images(args: list[str]) -> tuple[list[Path], list[str]]:
    """拿出 --image 圖檔（參考圖，#24；可以給好幾個）。回傳 (參考圖, 其他參數)；檔案不對就結束並說明"""
    raw, rest, i = [], [], 0
    while i < len(args):
        if args[i] == "--image" and i + 1 < len(args):
            raw.append(args[i + 1])
            i += 2
        elif args[i].startswith("--image="):
            raw.append(args[i].split("=", 1)[1])
            i += 1
        else:
            rest.append(args[i])
            i += 1
    images = []
    for r in raw:
        f = Path(r.strip('"')).expanduser()
        if not f.is_file():
            sys.exit(f"找不到參考圖：{r}")
        if f.suffix.lower() not in IMAGE_EXT:
            sys.exit(f"參考圖要是圖片檔（{'、'.join(IMAGE_EXT)}）：{r}")
        if f.stat().st_size > MAX_IMAGE_SIZE:
            sys.exit(f"參考圖太大了（最多 {MAX_IMAGE_SIZE // 1024 // 1024} MB）：{r}")
        images.append(f.resolve())
    if len(images) > MAX_IMAGES:
        sys.exit(f"參考圖最多 {MAX_IMAGES} 張")
    return images, rest


def parse_draw(args: list[str], default_via: str) -> tuple[str, list[str]]:
    """kit draw [--via 服務] [--count N] "描述" [--and "描述2" …] → (服務, 每一張的描述)。
    描述裡的字用空白接起來（沒加引號也可以）；--and 隔開不同的描述；--count 是每個描述畫幾張。"""
    via, count, prompts, words = default_via, 1, [], []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("--via", "--count") and i + 1 < len(args):
            value, i = args[i + 1], i + 2
        elif arg.startswith(("--via=", "--count=")):
            arg, value = arg.split("=", 1)
            i += 1
        elif arg == "--and":
            prompts.append(" ".join(words))
            words, i = [], i + 1
            continue
        else:
            words.append(arg)
            i += 1
            continue
        if arg == "--via":
            via = value
        else:
            try:
                count = int(value)
            except ValueError:
                sys.exit(f"--count 後面要寫張數（1 到 {runner.MAX_BATCH}），例如 --count 4")
    prompts.append(" ".join(words))
    prompts = [p.strip() for p in prompts if p.strip()]
    if not 1 <= count <= runner.MAX_BATCH:
        sys.exit(f"--count 要是 1 到 {runner.MAX_BATCH}")
    if len(prompts) * count > runner.MAX_BATCH:
        sys.exit(f"一次最多畫 {runner.MAX_BATCH} 張（現在是 {len(prompts) * count} 張）：分幾次畫，或把 --count 改小")
    return via, [p for p in prompts for _ in range(count)]


def cmd_draw(args: list[str]) -> int:
    out_dir, args = take_project(args)
    images, args = take_images(args)
    via, prompts = parse_draw(args, SERVICES[0].key)
    if not prompts:
        sys.exit('要說畫什麼：kit draw "描述"（一次畫好幾張：kit draw --count 4 "描述"）')
    return _make(via, prompts, files=images or None, out_dir=out_dir)


def take_project(args: list[str]) -> tuple[Path, list[str]]:
    """拿出 --project（#10）：(做好的檔案放哪裡, 其他參數)"""
    name, args = projects.take(args, os.environ.get("AI_KIT_FROM"))
    return projects.folder(name, runner.IMG), args


def cmd_howto(args: list[str]) -> int:
    print(projects.howto(" ".join(args) or projects.detect(os.environ.get("AI_KIT_FROM"))))
    return 0


def cmd_video(args: list[str]) -> int:
    out_dir, args = take_project(args)
    makers = [s for s in SERVICES if s.makes_video]
    via = makers[0].key if makers else SERVICES[0].key
    if len(args) >= 2 and args[0] == "--via":
        via, args = args[1], args[2:]
    if not args:
        sys.exit('要說做什麼影片：kit video "描述"')
    return _make(via, [" ".join(args)], job="video", out_dir=out_dir)


def parse_speak(args: list[str]) -> dict:
    """kit speak 的參數 → {via, voice, style, speed, out, batch, lines, text, name, texts, packed, force}"""
    o = {"via": None, "voice": "", "style": "", "speed": None, "out": None, "batch": None,
         "lines": None, "text": None, "name": None, "texts": [], "packed": [], "force": False}
    words, i = [], 0
    takes = {"--via": "via", "--voice": "voice", "--style": "style", "--speed": "speed", "--out": "out",
             "--batch": "batch", "--lines": "lines", "--text": "text", "--name": "name", "--packed": "packed"}
    while i < len(args):
        arg = args[i]
        if "=" in arg and arg.split("=", 1)[0] in takes:
            arg, value = arg.split("=", 1)
            i += 1
        elif arg in takes and i + 1 < len(args):
            value, i = args[i + 1], i + 2
        elif arg == "--force":
            o["force"], i = True, i + 1
            continue
        elif arg == "--and":
            o["texts"].append(" ".join(words))
            words, i = [], i + 1
            continue
        else:
            words.append(arg)
            i += 1
            continue
        key = takes[arg]
        if key == "packed":
            o["packed"].append(value)
        elif key in ("batch", "speed"):
            try:
                o[key] = int(value)
            except ValueError:
                sys.exit(f"{arg} 後面要寫數字，例如 {arg} {'20' if key == 'batch' else '85'}")
        else:
            o[key] = value
    o["texts"].append(" ".join(words))
    o["texts"] = [t.strip() for t in o["texts"] if t.strip()]
    if o["speed"] is not None and not 20 <= o["speed"] <= 200:
        sys.exit("--speed 是平常的幾 %：20 到 200（100＝平常，85＝慢一點）")
    if o["batch"] is not None and not 1 <= o["batch"] <= speech.MAX_BATCH:
        sys.exit(f"--batch 要是 1 到 {speech.MAX_BATCH}")
    return o


def cmd_speak(args: list[str]) -> int:
    """唸稿（文字轉語音）。一批（--batch 句）交給一個帳號一次唸，好幾批分給不同帳號同時唸。
    - kit speak "字"、--lines 稿子.txt：一句一個語音檔。
    - kit speak --text 文章.txt（或給的字比一句長）：自動切段，唸好接成一個 <名字>.mp3（每一段留在「<名字>-段落」）"""
    home, args = take_project(args)
    o = parse_speak(args)
    makers = [s for s in SERVICES if s.makes_speech]
    via = o["via"] or (makers[0].key if makers else SERVICES[0].key)
    out_dir = Path(o["out"].strip('"')).expanduser().resolve() if o["out"] else home
    style = "、".join(x for x in (f"語速設成平常的 {o['speed']}%" if o["speed"] else "", o["style"]) if x)
    voice = o["voice"]
    merged: Path | None = None
    try:
        if o["packed"]:  # 用新版重跑（runner._again_args）：一批一批原封不動
            todo, voice = [x for p in o["packed"] for x in speech.unpack(p)[0]], speech.unpack(o["packed"][0])[1]
            style = speech.unpack(o["packed"][0])[2]
        elif o["text"] or (o["texts"] and not o["lines"] and max(len(t) for t in o["texts"]) > speech.MAX_LINE):
            if o["text"]:
                src = Path(o["text"].strip('"')).expanduser()
                if not src.is_file():
                    sys.exit(f"找不到文章：{o['text']}")
                text = speech.read_text(src)
            else:
                src, text = None, "\n\n".join(o["texts"])
            name = speech.check_name(o["name"] or (src.stem.replace(" ", "-") if src else time.strftime("speak-%Y%m%d-%H%M%S")))
            todo = speech.numbered(speech.split_text(text))
            if not todo:
                sys.exit("文章裡沒有要唸的字")
            merged = out_dir / f"{name}.mp3"
            parts_dir = out_dir / f"{name}-段落"
            if o["force"]:
                shutil.rmtree(parts_dir, ignore_errors=True)
            speech.prepare_parts(parts_dir, todo)
            _say(f"文章切成 {len(todo)} 段（一段最多 {speech.SEG_LIMIT} 字），唸好接成一個檔：{merged.name}")
            out_dir = parts_dir
        elif o["lines"]:
            src = Path(o["lines"].strip('"')).expanduser()
            if not src.is_file():
                sys.exit(f"找不到稿子：{o['lines']}")
            todo = speech.parse_lines(speech.read_text(src))
        else:
            stamp = speech.check_name(o["name"]) if o["name"] else time.strftime("speak-%Y%m%d-%H%M%S")
            todo = [(stamp if len(o["texts"]) == 1 else f"{stamp}-{k}", t) for k, t in enumerate(o["texts"], 1)]
    except speech.SpeechError as e:
        sys.exit(str(e))
    if not todo:
        sys.exit('要說唸什麼：kit speak "要唸的字"、kit speak --text 文章.txt，或 kit speak --lines 稿子.txt')
    batch = o["batch"] or (speech.MERGE_BATCH if merged else speech.DEFAULT_BATCH)
    out_dir.mkdir(parents=True, exist_ok=True)
    if o["force"] and not merged:
        for name, _ in todo:
            for ext in speech.AUDIO_EXT:
                (out_dir / f"{name}{ext}").unlink(missing_ok=True)
    try:  # 唸很久：進度一行一行馬上印出來
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    left = speech.missing_in(out_dir, todo)
    if EVENTS is not None:
        emit(spoken=len(todo) - len(left), of=len(todo))
    if len(left) < len(todo):
        _say(f"{len(todo) - len(left)} {'段' if merged else '句'}已經唸好了（在 {out_dir}），跳過；要重唸加 --force")
    svc = get(via)
    for round_ in (1, 2):  # 第二輪：沒唸出來的再補一次（可能換別的帳號）
        if not left:
            break
        if round_ == 2:
            _say(f"\n還有 {len(left)} {'段' if merged else '句'}沒唸出來，再補一次…")
        prompts = [speech.pack(c, voice, style) for c in speech.chunks(left, batch)]

        def step(kind: str, n: int | None = None, item: int | None = None, **extra) -> None:
            if EVENTS is None:
                return
            emit(step=kind, account=n, via=svc.key, **({"item": item} if item is not None else {}), **extra)
            if kind == "ok":
                emit(spoken=len(todo) - len(speech.missing_in(out_dir, todo)), of=len(todo))

        code, _ = runner.make_many(svc, prompts, say=_say, out_dir=out_dir, job="speak", step=step,
                                   announce=not merged)
        before, left = len(left), speech.missing_in(out_dir, todo)
        if code == 1 and round_ == 1 and len(left) == before:  # 一句都沒唸出來（沒有帳號、額度用完）：不用再補
            break
    if EVENTS is not None:
        emit(spoken=len(todo) - len(left), of=len(todo))
    if left:
        unit = "段" if merged else "句"
        names = "、".join(n for n, _ in left[:10]) + ("…" if len(left) > 10 else "")
        _say(f"\n還有 {len(left)} {unit}沒唸出來：{names}（再執行一次同一個指令，只會唸這幾{unit}）")
        code = 2 if len(left) < len(todo) else 1
        if EVENTS is not None:
            emit(done=code, files=[])
        return code
    if merged:
        if EVENTS is not None:
            emit(stage="join")
        _say("每一段都唸好了，接成一個檔…（第一次要先下載需要的工具，多等一下）")
        why = speech.join_audio([speech.audio_of(out_dir, n) for n, _ in todo], merged)
        if why:
            _say(f"沒有接起來（{why}）：每一段的語音檔在 {out_dir}，再執行一次同一個指令會再接一次")
            if EVENTS is not None:
                emit(done=2, files=[])
            return 2
        _say(f"\n{runner.DONE_TEXT['speak']}\n  {merged}\n（每一段的語音檔在 {out_dir}）")
        if EVENTS is not None:
            emit(done=0, files=[str(merged)])
        return 0
    _say(f"\n{len(todo)} 句都唸好了，在 {out_dir}")
    if EVENTS is not None:
        emit(done=0, files=[str(speech.audio_of(out_dir, n)) for n, _ in todo])
    return 0


def parse_transcribe(args: list[str]) -> tuple[str | None, str | None, str]:
    """kit transcribe [--via 服務] [--no-speakers] "錄音檔" [另外的要求] → (服務（沒寫是 None）, 錄音檔, 另外的要求)"""
    via, words, i = None, [], 0
    while i < len(args):
        if args[i] == "--no-speakers":
            i += 1
        elif args[i] == "--via" and i + 1 < len(args):
            via, i = args[i + 1], i + 2
        elif args[i].startswith("--via="):
            via, i = args[i].split("=", 1)[1], i + 1
        else:
            words.append(args[i])
            i += 1
    if not words:
        return via, None, ""
    return via, words[0], " ".join(words[1:]).strip()


def _writable(folder: Path) -> bool:
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def cmd_transcribe(args: list[str]) -> int:
    """錄音轉逐字稿（#23）。存在錄音旁邊（那裡不能寫就存在 img）。沒寫 --via：每個能轉的服務照順序試，轉出來就停"""
    via, raw, note = parse_transcribe(args)
    label = "--no-speakers" not in args
    if not raw:
        sys.exit('要說哪個錄音檔：kit transcribe "錄音檔"（可以在後面加另外的要求，例如「說話的是王經理和陳小姐」）')
    audio = Path(raw.strip('"')).expanduser()
    if not audio.is_file():
        sys.exit(f"找不到錄音檔：{raw}")
    audio = audio.resolve()
    if audio.suffix.lower() not in transcript.AUDIO:
        sys.exit(f"這不是錄音檔（可以轉的：{'、'.join(transcript.AUDIO)}）：{audio.name}")
    size = audio.stat().st_size
    if size == 0:
        sys.exit(f"錄音檔是空的：{audio}")
    if size > transcript.MAX_SIZE:
        sys.exit(f"錄音檔太大了（{size / 1e6:.0f} MB，最多 {transcript.MAX_SIZE // 1024 // 1024} MB）：可以切成幾段再分別轉")
    try:  # 轉很久：進度一行一行馬上印出來（輸出被別的程式接走時也是）
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    order = [get(via)] if via else transcribers(bool(note) and not label)  # 標說話的人時，另外的要求給 NotebookLM 參考
    out_dir = audio.parent if _writable(audio.parent) else runner.IMG
    work = Path(tempfile.mkdtemp(prefix="ai-kit-split-"))
    split, duration, parts = False, None, []
    code, made, tried = 1, [], 0
    try:
        for svc in order:
            if svc.makes_transcript and svc.transcribe_long and not svc.transcribe_whole and not split:
                # 很長的錄音整個丟給它會少一大段：先切成幾段（不長就不切；切一次，後面的服務也用同一份）
                split = True
                if EVENTS is not None:
                    emit(stage="split")
                duration, parts, why = transcript.split_audio(audio, work)
                if why:
                    _say(f"（沒辦法把錄音切成幾段：{why}。整個錄音一次轉：很長的錄音，逐字稿可能少了後面的部分）")
            if parts and not (svc.transcribe_long or svc.transcribe_whole):
                continue  # Muse 聽不了 20 分鐘一段的
            if note and not svc.transcribe_note:
                _say(f"（{svc.name} 轉成文字時不看另外的要求" + ("；標說話的人時會參考）" if label else "）"))
            if tried:
                _say(f"\n改用 {svc.name} 再轉一次…")
            tried += 1
            if parts and not svc.transcribe_whole:
                code = _transcribe_parts(audio, duration, parts, note, [svc], out_dir, last=False, label=label)
                if code != 1:  # 轉好了（或少了幾段）：已經存好、記好了
                    return code
                continue
            code = _make(svc.key, [note], job="transcribe", files=[audio], out_dir=out_dir, last=False, got=made,
                         announce_done=not label)
            if code == 0:
                break
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for path in made:  # 視窗的「最近的逐字稿」
        transcript.remember(path, audio)
    if code == 0 and made and label:
        for path in made:
            if _needs_labels(path):
                _label(path, note)
                transcript.remember(path, audio)
        if EVENTS is not None:
            emit(done=0, files=[str(p) for p in made])
    if code == 1 and EVENTS is not None:
        emit(done=1, files=[])
    return code


def _say(msg: str) -> None:
    if EVENTS is not None:
        emit(say=msg)
    else:
        print(msg)


def _transcribe_parts(audio: Path, duration: float | None, parts: list, note: str, services: list, out_dir: Path,
                      last: bool = True, label: bool = False) -> int:
    """很長的錄音切成好幾段（transcript.split_audio），一段一段轉（每一段照樣換帳號、換服務），再接成一份逐字稿。
    每轉好一段就先存一次（中途斷掉也留得下轉好的部分）。last＝False：一段都沒有的話還會換別的服務（先不送 done）。結束代碼：0＝每一段都轉好了、2＝少了幾段、1＝一段都沒有"""
    total = len(parts)
    minutes = round(parts[0].length / 60)
    lo, hi = transcript.wait_minutes(duration or parts[-1].end)
    if EVENTS is not None:
        emit(parts=[{"start": round(p.start, 3), "length": round(p.length, 3)} for p in parts], duration=duration)
    _say(f"錄音有 {transcript.length_text(duration or parts[-1].end)}，整個一次轉會少一大段：切成 {total} 段"
         f"（一段大約 {minutes} 分鐘），一段一段轉，大約要等 {lo} 到 {hi} 分鐘。")
    texts: list[str | None] = []
    path: Path | None = None
    for i, part in enumerate(parts, 1):
        _say(f"\n第 {i}/{total} 段（{transcript.hms(part.start)}～{transcript.hms(part.end)}）：")
        before = next((t for t in reversed(texts) if t), "")
        ask = transcript.part_note(note, part, transcript.tail(before) if before else "")
        text = None
        for j, svc in enumerate(services):
            if j:
                _say(f"改用 {svc.name} 再轉這一段…")

            def step(kind: str, n: int | None = None, item: int | None = None, svc=svc, **extra) -> None:
                if EVENTS is not None and kind not in ("failed", "none", "busy"):  # 一段沒轉出來不算整個失敗
                    emit(step=kind, account=n, via=svc.key, item=i, **extra)

            code, made = runner.make(svc, ask, say=_say, out_dir=part.path.parent, job="transcribe", step=step,
                                     files=[part.path], announce=False)
            if code == 0 and made:
                text = made[0].read_text(encoding="utf-8-sig")
                break
        texts.append(text)
        if EVENTS is not None:
            emit(part_done=i, ok=bool(text))
        if text or path:  # 先存一次：還沒轉到的段落標「還沒轉」
            body = transcript.assemble(parts, texts, waiting="（還沒轉到這一段）")
            if path is None:
                path = transcript.save(audio, body, out_dir)
                if EVENTS is not None:
                    emit(saved=str(path))  # 視窗按「停止」時，轉好的段落在這裡
            else:
                path.write_text(body, encoding="utf-8-sig")
            transcript.remember(path, audio, parts=total, missing=[k for k, t in enumerate(texts, 1) if not t],
                                pending=total - len(texts))
    missing = [i for i, t in enumerate(texts, 1) if not t]
    if path is None:
        _say(f"\n{total} 段都沒有轉出逐字稿：可能是額度用完了，或錄音的格式不支援。")
        if EVENTS is not None and last:
            emit(done=1, files=[])
        return 1
    _say(f"\n{runner.DONE_TEXT['transcribe']}\n  {path}")
    if missing:
        spans = "、".join(f"第 {i} 段（{transcript.hms(parts[i - 1].start)}～{transcript.hms(parts[i - 1].end)}）"
                         for i in missing)
        _say(f"{spans}沒轉出來，逐字稿裡標了「{transcript.NOT_DONE}」：逐字稿少了這幾段，可以等一下再轉一次整個錄音。")
    if not (label and _needs_labels(path) and _label(path, note)):
        _say("（每一段前面標了它在錄音裡的時間；說話者的編號是一段一段編的，不同段的「說話者 1」不一定是同一個人）")
    transcript.remember(path, audio, parts=total, missing=missing, pending=0)
    code = 2 if missing else 0
    if EVENTS is not None:
        emit(done=code, files=[str(path)])
    return code


def _needs_labels(path: Path) -> bool:
    """逐字稿要不要再標說話的人：沒有標的（NotebookLM），或一段一段編號、還沒對起來的（Gemini 的長錄音）"""
    try:
        text = speakers.read(path)
    except (OSError, UnicodeDecodeError):
        return False
    lines = speakers.parse(text)
    if not speakers.labelled(lines):
        return sum(line.kind == "speech" for line in lines) >= 2
    return speakers.parts_of(lines) > 1 and speakers.NOTE_GROUPS not in text


def _label(path: Path, note: str = "") -> bool:
    """標出 path 裡是誰說的（每個能標的服務、每個帳號照順序試）。標好了回 True；沒標出來，逐字稿照原樣留著"""
    if EVENTS is not None:
        emit(saved=str(path))  # 逐字稿已經存好了：標的時候按停止，留下沒有名字的
        emit(stage="speakers")
    _say("\n接著標出每一句是誰說的（看文字猜的，可能會標錯；不要的話下次加 --no-speakers）…")
    code = 1
    for svc in labellers():
        quiet = svc.progress
        svc.progress = (lambda k, of: emit(spk=k, of=of)) if EVENTS is not None else (lambda k, of: print(f"  {k}/{of}", flush=True))

        def step(kind: str, n: int | None = None, item: int | None = None, svc=svc, **extra) -> None:
            if EVENTS is not None and kind in ("start", "ok", "fail", "limit", "skip"):
                emit(spk_step=kind, account=n, via=svc.key)
        try:
            code, _ = runner.make(svc, note, say=_say, job="speakers", step=step, files=[path], out_dir=path.parent)
        finally:
            svc.progress = quiet
        if code == 0:
            break
    names = [p["name"] for p in speakers.people(speakers.parse(speakers.read(path)))] if code == 0 else []
    if EVENTS is not None:
        emit(speakers="ok" if code == 0 else "failed", names=names)
    if code:
        _say("說話的人沒有標出來，逐字稿照原樣留著：可以晚一點再試一次（kit speakers \"逐字稿\"）")
    return code == 0


def _transcript_arg(raw: str | None) -> Path:
    if not raw:
        sys.exit('要說哪一份逐字稿：kit speakers "逐字稿.txt"')
    path = Path(raw.strip('"')).expanduser()
    if not path.is_file() or path.suffix.lower() != ".txt":
        sys.exit(f"找不到逐字稿（要是 .txt）：{raw}")
    return path.resolve()


def cmd_speakers(args: list[str]) -> int:
    """標出逐字稿裡是誰說的；--rename 舊名字 新名字 [--line 第幾行]：改名字"""
    if "--rename" in args:
        i = args.index("--rename")
        rest = args[:i] + args[i + 3:]
        if len(args) < i + 3:
            sys.exit('要寫舊的和新的名字：kit speakers "逐字稿.txt" --rename "說話者 1" "王經理"')
        old, new = args[i + 1], args[i + 2]
        at = None
        if "--line" in rest:
            j = rest.index("--line")
            try:
                at = int(rest[j + 1]) - 1
            except (IndexError, ValueError):
                sys.exit("--line 後面要寫第幾行（從 1 算）")
            rest = rest[:j] + rest[j + 2:]
        path = _transcript_arg(rest[0] if rest else None)
        text, count = speakers.rename(speakers.read(path), old, new, "line" if at is not None else "all", at)
        if not count:
            sys.exit(f"逐字稿裡沒有「{old}」說的話" + ("（或那一行不是他說的）" if at is not None else ""))
        speakers.write(path, text)
        transcript.touch(path)
        print(f"好了：把 {count} 行的「{old}」改成「{speakers.clean_name(new)}」")
        return 0
    path = _transcript_arg(args[0] if args else None)
    try:  # 轉很久：進度一行一行馬上印出來
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    ok = _label(path, " ".join(args[1:]).strip())
    if ok:
        transcript.touch(path)
        _say(f"\n標好說話的人了：\n  {path}")
    if EVENTS is not None:
        emit(done=0 if ok else 1, files=[str(path)] if ok else [])
    return 0 if ok else 1


def cmd_fix(args: list[str]) -> int:
    """把整份逐字稿裡的錯字換掉"""
    if len(args) < 3:
        sys.exit('kit fix "逐字稿.txt" "錯的字" "對的字"')
    path = _transcript_arg(args[0])
    text, count = speakers.replace(speakers.read(path), args[1], args[2])
    if not count:
        sys.exit(f"逐字稿裡沒有「{args[1]}」")
    speakers.write(path, text)
    transcript.touch(path)
    print(f"好了：把 {count} 個「{args[1]}」換成「{args[2]}」")
    return 0


def parse_ocr(args: list[str]) -> dict:
    """kit ocr [--via 服務] [--out 資料夾] 檔案… [另外的要求] → {via, out, files, note}。
    副檔名是圖片或 PDF 的參數算檔案（照順序接成一份），其他的字接起來是另外的要求"""
    o = {"via": None, "out": None, "files": [], "note": ""}
    words, i = [], 0
    while i < len(args):
        arg = args[i]
        if arg in ("--via", "--out") and i + 1 < len(args):
            o[arg[2:]], i = args[i + 1], i + 2
            continue
        if arg.startswith(("--via=", "--out=")):
            key, value = arg.split("=", 1)
            o[key[2:]], i = value, i + 1
            continue
        if Path(arg.strip('"')).suffix.lower() in ocr.KINDS:
            o["files"].append(arg)
        else:
            words.append(arg)
        i += 1
    o["note"] = " ".join(words).strip()
    return o


def _ocr_parts(files: list[Path], work: Path) -> list[dict]:
    """每張圖一頁，PDF 一頁轉成一張圖（doc_tools.py --render）；照順序每 ocr.PAGES_PER_PART 頁一段：[{files, first, last}]"""
    pages: list[Path] = []
    for k, f in enumerate(files, 1):
        if f.suffix.lower() != ocr.PDF:
            pages.append(f)
            continue
        _say(f"把 {f.name} 一頁一頁轉成圖片…（第一次要先下載需要的工具，多等一下）")
        r = ocr.run_tool(["--render", str(f), str(work / f"pdf-{k}")])
        if r.get("error") == "encrypted":
            sys.exit(f"這個 PDF 有密碼，打不開：{f.name}（先用 PDF 軟體拿掉密碼，再轉一次）")
        if r.get("error"):
            sys.exit(f"讀不了這個 PDF：{f.name}（{r['error']}）")
        pages += [Path(p) for p in r.get("images") or []]
        if len(pages) > ocr.MAX_PAGES:
            sys.exit(f"一共超過 {ocr.MAX_PAGES} 頁：分幾次轉")
    return [{"files": pages[i:i + ocr.PAGES_PER_PART], "first": i + 1, "last": min(len(pages), i + ocr.PAGES_PER_PART)}
            for i in range(0, len(pages), ocr.PAGES_PER_PART)]


def cmd_ocr(args: list[str]) -> int:
    """圖片、PDF 轉成文字（OCR）：存成第一個檔案旁邊的 Word（.docx）和純文字（.txt）。
    好幾頁的分成幾段，分給不同帳號同時轉，再照順序接起來。沒寫 --via：每個能轉的服務照順序試"""
    o = parse_ocr(args)
    if not o["files"]:
        sys.exit('要說哪些圖片或 PDF：kit ocr "檔案"（好幾個檔案照順序接成一份；後面可以加另外的要求，例如「表格照原本的欄位」）')
    files = []
    for raw in o["files"]:
        f = Path(raw.strip('"')).expanduser()
        if not f.is_file():
            sys.exit(f"找不到檔案：{raw}")
        size = f.stat().st_size
        if size == 0:
            sys.exit(f"檔案是空的：{f}")
        if size > ocr.MAX_SIZE:
            sys.exit(f"檔案太大了（{size / 1e6:.0f} MB，一個最多 {ocr.MAX_SIZE // 1024 // 1024} MB）：{f.name}")
        files.append(f.resolve())
    if len(files) > ocr.MAX_FILES:
        sys.exit(f"一次最多 {ocr.MAX_FILES} 個檔案：分幾次轉")
    order = [get(o["via"])] if o["via"] else readers()
    if o["out"]:
        out_dir = Path(o["out"].strip('"')).expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = files[0].parent if _writable(files[0].parent) else runner.IMG
    try:  # 轉很久：進度一行一行馬上印出來
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    work = Path(tempfile.mkdtemp(prefix="ai-kit-ocr-"))
    try:
        if EVENTS is not None:
            emit(stage="pages")
        parts = _ocr_parts(files, work)
        if not parts:
            sys.exit("檔案裡沒有任何一頁")
        total = parts[-1]["last"]
        if total > ocr.MAX_PAGES:
            sys.exit(f"一共 {total} 頁，一次最多 {ocr.MAX_PAGES} 頁：分幾次轉")
        if EVENTS is not None:
            emit(parts=[{"first": p["first"], "last": p["last"]} for p in parts], pages=total)
        _say(f"一共 {total} 頁" + (f"，分成 {len(parts)} 段（一段最多 {ocr.PAGES_PER_PART} 頁）" if len(parts) > 1 else "")
             + "，轉成文字中…")
        texts: list[str | None] = [None] * len(parts)
        out = work / "out"
        out.mkdir()
        for k, svc in enumerate(order):
            todo = [i for i, t in enumerate(texts) if t is None]
            if not todo:
                break
            if k:
                _say(f"\n改用 {svc.name} 再轉沒轉出來的 {len(todo)} 段…")
            prompts = [ocr.pack(parts[i]["files"], parts[i]["first"], parts[i]["last"], f"part-{i + 1:03d}", o["note"])
                       for i in todo]

            def step(kind: str, n: int | None = None, item: int | None = None, svc=svc, todo=todo, **extra) -> None:
                if EVENTS is None:
                    return
                at = todo[item - 1] if isinstance(item, int) and 0 < item <= len(todo) else todo[0] if len(todo) == 1 else None
                emit(step=kind, account=n, via=svc.key, **({"item": at + 1} if at is not None else {}), **extra)

            runner.make_many(svc, prompts, say=_say, out_dir=out, job="ocr", step=step, announce=False)
            for i in todo:
                f = out / f"part-{i + 1:03d}.md"
                if f.is_file() and f.read_text(encoding="utf-8").strip():
                    texts[i] = f.read_text(encoding="utf-8")
        if EVENTS is not None:
            for i, t in enumerate(texts, 1):
                emit(part_done=i, ok=bool(t))
        spans = [(p["first"], p["last"]) for p in parts]
        missing = ocr.missing_pages(spans, texts)
        if len(missing) == len(parts):
            _say(f"\n{total} 頁都沒有轉出文字：可能是額度用完了，或檔案的格式不支援。")
            if EVENTS is not None:
                emit(done=1, files=[])
            return 1
        md = ocr.assemble(spans, texts)
        (work / "doc.md").write_text(md, encoding="utf-8")
        name = ocr.name_for(files)
        docx, txt = ocr.targets(name, out_dir)
        txt.write_text(ocr.to_text(md), encoding="utf-8-sig")  # 加 BOM：記事本、Word 打開不會亂碼
        if EVENTS is not None:
            emit(stage="docx")
        _say("做成 Word 檔…（第一次要先下載需要的工具，多等一下）")
        r = ocr.run_tool(["--docx", str(work / "doc.md"), str(docx), "--title", name])
        made = [docx, txt] if not r.get("error") and docx.is_file() else [txt]
        if docx not in made:
            _say(f"Word 檔沒做出來（{r.get('error') or '沒有檔案'}）：純文字檔有存好。")
        ocr.remember(txt, docx if docx in made else None, files, total, len(missing))
        _say(f"\n{runner.DONE_TEXT['ocr']}" + "".join(f"\n  {p}" for p in made))
        if missing:
            _say(f"{'、'.join(ocr.pages_text(a, b) for a, b in missing)}沒轉出來，文件裡標了「{ocr.NOT_DONE}」："
                 "可以等一下再轉一次。")
        code = 2 if missing or docx not in made else 0
        if EVENTS is not None:
            emit(done=code, files=[str(p) for p in made])
        return code
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_check(args: list[str]) -> int:
    services = [get(k) for k in args] if args else SERVICES
    first = SERVICES[0]
    code = 0
    for svc in services:
        rc = runner.check(svc)
        if svc is first:
            code = rc
            if rc:
                print(f"{svc.name}：沒有可以用的帳號，照上面的訊息做")
        elif rc:
            print(f"（{svc.name} 沒有登入的話，只用 {first.name} 可以不管）")
    return code


def cmd_login(args: list[str]) -> int:
    n = 1
    if args and args[0] == "new":  # 新增帳號：用最小的空號
        n = next_free()
        if n is None:
            sys.exit(f"[錯誤] 已經有 {MAX_ACCOUNTS} 個帳號了，最多 {MAX_ACCOUNTS} 個。要換的話先移除一個（kit accounts remove <編號>）")
    elif args:
        if not (args[0].isdigit() and 1 <= int(args[0]) <= MAX_ACCOUNTS):
            sys.exit(f"[錯誤] login 後面接第幾個帳號（1 到 {MAX_ACCOUNTS}）或 new（新增一個帳號），例如 login 2")
        n = int(args[0])
    try:
        open_window(n, [s.login_url for s in SERVICES])
    except LoginError:
        sys.exit("[錯誤] 找不到 Google Chrome。請使用者先安裝 Chrome。")
    if n == 1:
        print("已經打開一個「新的 Chrome 視窗」（專門給 AI 用的 Chrome 身分，跟平常的 Chrome 分開，裡面什麼都沒登入是正常的）。請使用者：")
        steps = [s.login_step_first for s in SERVICES]
    else:
        print(f"已經打開「第 {n} 個帳號」專用的 Chrome 視窗（跟第 1 個帳號、跟平常的 Chrome 都分開，裡面什麼都沒登入是正常的）。請使用者：")
        steps = [s.login_step_more.format(n=n) for s in SERVICES]
    steps.append("登入好，把這個 Chrome 視窗整個關掉（右上角的 X），再跟你說「好了」")
    for i, step in enumerate(steps, 1):
        print(f"  {i}. {step}")
    print("使用者說好了之後，執行 check。")
    return 0


ACCOUNTS_HELP = """帳號管理：
  kit accounts                     列出每個帳號（編號、名字、上次檢查的登入結果、有沒有停用）
  kit accounts add                 新增一個帳號（跟 kit login new 一樣，打開新的專用 Chrome 視窗）
  kit accounts name 2 "公司的"     幫帳號取名字（名字留空 "" 就是拿掉）
  kit accounts disable 2           停用：不拿來畫圖、也不查用量
  kit accounts enable 2            恢復使用
  kit accounts logout 3 muse       只登出這個帳號的 Muse（或 gemini），另一個登入留著（要先問過使用者）
  kit accounts remove 2            說明會移除什麼（不會真的刪）
  kit accounts remove 2 --yes      真的移除：把專用 Chrome 身分丟到資源回收筒（要先問過使用者）"""


def _d(n: int) -> str:
    """「帳號 3 」「帳號 2（公司的）」：後面接中文時，數字後面空一格比較好讀"""
    s = display(n)
    return s + " " if s[-1].isdigit() else s


def _account_arg(args: list[str]) -> int:
    if not args or not args[0].isdigit() or int(args[0]) not in accounts():
        have = "、".join(str(n) for n in accounts()) or "（還沒有）"
        sys.exit(f"[錯誤] 要寫哪一個帳號：現在有的帳號是 {have}")
    return int(args[0])


def cmd_accounts(args: list[str]) -> int:
    sub, rest = (args[0], args[1:]) if args else ("list", [])
    if sub in ("-h", "--help", "help"):
        print(ACCOUNTS_HELP)
        return 0
    if sub == "add":
        return cmd_login(["new"])
    if sub == "list":
        found = accounts()
        if not found:
            print(f"還沒有任何帳號：{login_hint()}")
            return 1
        state = load_state()
        off = disabled(state)
        for n in found:
            parts = []
            for svc in SERVICES:
                last = last_login(svc.key, n, state)
                parts.append(f"{svc.name} " + ("✓" if last and last["ok"] else "✗" if last else "？"))
            note = "　已停用" if n in off else ""
            who = status.logins_text(logins(n, state))
            print(f"{display(n, state)}　{'　'.join(parts)}{note}" + (f"　（{who}）" if who else ""))
            for svc in SERVICES:
                if runner.same_text(svc, n):
                    print(f"  {runner.same_text(svc, n)}")
        print("（✓＝上次檢查有登入、✗＝上次檢查沒登入、？＝還沒檢查過；要重新檢查：kit check）")
        return 0
    if sub == "name":
        n = _account_arg(rest)
        name = " ".join(rest[1:]).strip()
        set_name(n, name)
        print(f"好了：帳號 {n} 的名字" + (f"是「{name}」" if name else "拿掉了"))
        return 0
    if sub in ("disable", "enable"):
        n = _account_arg(rest)
        set_disabled(n, sub == "disable")
        print(f"好了：{display(n)} " + ("停用了，不會拿來畫圖、也不查用量（要恢復：kit accounts enable %d）" % n
                                        if sub == "disable" else "恢復使用了"))
        return 0
    if sub == "logout":
        n = _account_arg(rest)
        svc = next((s for s in SERVICES if rest[1:] == [s.key]), None)
        if svc is None:
            sys.exit(f"[錯誤] 要寫登出哪一個：kit accounts logout {n} " + " 或 ".join(s.key for s in SERVICES))
        problem = runner.sign_out(svc, n)
        if problem:
            sys.exit(f"[錯誤] {svc.name} 沒有登出：" + {
                "open": f"{_d(n)}的專用 Chrome 視窗還開著，請先關掉那個視窗，再試一次",
                "busy": f"{_d(n)}正在做別的，等它做完再試一次",
                "failed": "Chrome 開不起來或沒有清乾淨，等一下再試一次"}[problem])
        print(f"好了：{_d(n)}的 {svc.name} 登出了，另一個登入沒有動。要登入別的帳號：kit login {n}")
        return 0
    if sub == "remove":
        n = _account_arg(rest)
        folder = profile(n)
        if "--yes" not in rest:
            print(f"這會把{_d(n)}的專用 Chrome 身分（{folder}）丟到資源回收筒，裡面的登入狀態會一起移除；"
                  "img 裡畫好的圖不受影響。")
            print(f"跟使用者確認過之後，執行：kit accounts remove {n} --yes")
            return 0
        title = _d(n)
        problem = remove_account(n)
        if problem == "open":
            sys.exit(f"{title}的專用 Chrome 視窗還開著：請先關掉那個視窗，再試一次")
        if problem:  # 帳號移除了，只是資料夾刪不掉（accounts.py 的 sweep_removed 之後會再試）
            print(f"好了：{title}已經移除，不會再出現、也不會再拿來用。" +
                  ("裡面的登入也清掉了。" if problem == "kept" else "不過裡面的登入這次沒有清掉，之後會自動再試。"))
            print(f"它的資料夾（{folder}）現在刪不掉，可能是防毒軟體在保護瀏覽器的資料；之後會自動再試，留著沒有關係。")
            return 0
        print(f"好了：{title}已經移除（專用 Chrome 身分在資源回收筒，後悔的話可以從那裡還原）")
        return 0
    print(ACCOUNTS_HELP)
    return 1


def cmd_status(args: list[str]) -> int:
    as_json, cached = "--json" in args, "--cached" in args
    only, keys, rest = None, [], iter(args)
    for a in rest:
        if a == "--account":  # 只看這個帳號（視窗程式一個帳號一個帳號更新用）
            only = [_account_arg([next(rest, "")])]
        elif not a.startswith("--"):
            keys.append(a)
    services = [get(k) for k in keys] if keys else SERVICES
    if not accounts():
        if as_json:
            print(json.dumps({"accounts": []}, ensure_ascii=False))
        else:
            print(f"還沒有任何帳號：{login_hint()}")
        return 1
    if not as_json and not cached:
        count = len(only or accounts())
        print(f"正在看每個帳號還剩多少（{count} 個帳號，每個大約要 15 秒）…\n")
    rows = status.collect(fresh=not cached, services=services, only=only)
    if as_json:
        print(json.dumps({"accounts": rows}, ensure_ascii=False, indent=2))
    else:
        print(status.render(rows, services))
    return 0


def cmd_muse(args: list[str]) -> int:
    account = 1
    if len(args) >= 2 and args[0] in ("--account", "-a") and args[1].isdigit():
        account, args = int(args[1]), args[2:]
    if not args:
        print(__doc__)
        return 0
    return get("muse").passthrough(args, account)


def cmd_update(args: list[str]) -> int:
    if "--background" in args:
        return updater.background_main()
    if "--kit" in args:  # 視窗的「檢查更新」：只看懶人包自己，結果印成一行 JSON（說明印到 stderr）
        print(json.dumps(updater.check_kit(say=lambda m: print(m, file=sys.stderr)), ensure_ascii=False))
        return 0
    print("看看懶人包、Muse 工具（muse-cli）、Gemini 工具（gemini-webapi）有沒有新版；有的話先試用，能用才換（可能要一兩分鐘）…")
    results = updater.run_updates(say=print)
    if "updated" in results.values():
        print("更新好了。")
    elif "retry" in results.values():
        print("這次有些沒辦法更新（看上面的訊息），之後會自動再試，現在照常可以畫圖。")
    return 0


def cmd_version(args: list[str]) -> int:
    import time
    for tool in updater.TOOLS:
        version = tool.installed() or "（還沒裝）"
        note = f"（{tool.skip_reason()}）" if tool.skip_reason() else ""
        print(f"{tool.name}：{version}{note}")
    state = updater.load()
    if state.get("next_check"):
        print("下次自動檢查更新：" + time.strftime("%m/%d %H:%M", time.localtime(state["next_check"])))
    return 0


def cmd_selftest(args: list[str]) -> int:
    """（自動更新內部用）用這個環境裡的版本做一次不花額度的檢查。結束代碼：0＝過、1＝沒過、3＝沒辦法試"""
    if not args:
        return 3
    svc = get(args[0])
    if svc.key == "gemini":
        import importlib.metadata
        version = importlib.metadata.version("gemini_webapi")
        if "--version-only" in args:
            print(version)
            return 0
        if "--expect" in args and args[args.index("--expect") + 1:args.index("--expect") + 2] != [version]:
            print(f"版本不對：這個環境是 {version}")
            return 3
    n = updater.test_account(svc.key)
    if n is None:
        print("還沒有帳號")
        return 3
    try:
        c = svc.check(n, say=print)
    except Exception as e:  # noqa: BLE001
        print(f"{type(e).__name__}: {e}")
        return 1
    print(c.status, c.detail)
    return {"ok": 0, "no_login": 3}.get(c.status, 1)


def cmd_mcp(args: list[str]) -> int:
    import mcp_setup
    return mcp_setup.main(args)


COMMANDS = {"draw": cmd_draw, "video": cmd_video, "speak": cmd_speak, "transcribe": cmd_transcribe, "speakers": cmd_speakers, "fix": cmd_fix,
            "ocr": cmd_ocr,
            "check": cmd_check, "login": cmd_login, "status": cmd_status, "accounts": cmd_accounts,
            "muse": cmd_muse, "update": cmd_update, "version": cmd_version, "selftest": cmd_selftest, "mcp": cmd_mcp, "howto": cmd_howto}
QUIET = ("update", "selftest", "version", "howto")  # 自動更新自己的指令：不印更新訊息、不再開背景檢查


def main(argv: list[str] | None = None) -> int:
    global EVENTS
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help") or args[0] not in COMMANDS:
        print(__doc__)
        return 0
    if os.environ.get("AI_KIT_EVENTS") == "1" and args[0] in ("draw", "video", "transcribe", "speakers", "ocr", "speak"):
        EVENTS, sys.stdout = sys.stdout, sys.stderr  # stdout 只留給進度；muse-cli 的回覆這些印到 stderr
    if args[0] not in QUIET:
        for line in updater.pop_notices():  # 背景更新好了：告訴使用者一行就好（--json 時印到 stderr，不弄壞 JSON）
            if EVENTS is not None:
                emit(notice=line)
            else:
                print(f"（自動更新：{line}）", file=sys.stderr if "--json" in args else sys.stdout)
    if args[0] not in (*QUIET, "mcp") and "--account" not in args and not any(a.isdigit() for a in args[1:]):
        moved = runner.settle_numbers()  # 有寫編號的指令（login 2、accounts remove 2…）先照那個編號做，不要中途改號
        if moved and EVENTS is None:
            print("（整理了帳號的編號：" + "、".join(f"帳號 {a} 改叫帳號 {b}" for a, b in moved) + "，不用重新登入）", file=sys.stderr if "--json" in args else sys.stdout)
    try:
        return COMMANDS[args[0]](args[1:])
    finally:
        if args[0] not in QUIET:
            updater.maybe_start_background()


if __name__ == "__main__":
    sys.exit(main())
