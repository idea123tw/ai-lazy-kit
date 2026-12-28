# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright", "websocket-client", "av", "pillow", "numpy"]
# ///
"""README 和使用說明的視窗截圖：視窗改了就重截一次。

- 使用說明（docs/使用說明.md）的九張：docs/截圖/*.png，1100×720，繁體中文。
- README 每種語言六張（#12）：docs/readme/圖/<語言>/{hero,draw,video,tr,ocr,sp}.webp。畫面和假資料都用那個語言
  （假資料在 docs/readme/text/<語言>.json 的 demo）。

視窗用假的 kit、全新的暫存資料夾跑：帳號、用量、檔案、逐字稿都是假的，不會讀到這台電腦真的帳號、登入和 img。
用 Playwright（這台電腦的 Chrome）點按鈕、截圖；每張截之前檢查畫面上的字，有使用者名稱、使用者資料夾、AppData、Temp、「@」就停下來。
圖片素材用 docs/設計稿/素材/圖/ 的範例圖（多肉、柴犬、燈塔、小木屋）。

用法：
  uv run tools/design/readme_shots.py                      使用說明的九張
  uv run tools/design/readme_shots.py --readme             README 的 14 種語言（一次 4 種一起截，大約一分鐘）
  uv run tools/design/readme_shots.py --readme en ja       只截這幾種
截完自己看一遍每一張（有沒有擠、前後對不對得起來），再 commit。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

repo = Path(__file__).resolve().parents[2]
PICS = repo / "docs" / "readme" / "圖"
LANG = sys.argv[2] if sys.argv[1:2] == ["--one"] else ""  # 這一個程式只截這種語言（--readme 一種語言開一個）
PORT = int(sys.argv[3]) if LANG else 47901


def every_language(codes: list[str]) -> int:
    """一種語言一個程式、4 個一起跑（視窗的語言、假帳號是整個程式共用的，不能在同一個程式裡換來換去）"""
    sys.path.insert(0, str(repo / "tools"))
    from concurrent.futures import ThreadPoolExecutor

    from i18n import CODES
    PICS.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(repo / "tools" / "ui" / "app-icon.webp", PICS / "icon.webp")

    def one(item):
        i, code = item
        r = subprocess.run([sys.executable, __file__, "--one", code, str(47921 + i)], capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "PYTHONUTF8": "1"})
        print(code, "截好了" if r.returncode == 0 else f"沒有截好：{(r.stdout + r.stderr)[-1500:]}", flush=True)
        return r.returncode
    with ThreadPoolExecutor(4) as pool:
        failed = max(pool.map(one, enumerate(codes or CODES)))
    if not failed and not codes:  # 全部的語言都截了才算跟上（release_check.py）
        import release_check
        release_check.record("readme")
    return failed


if sys.argv[1:2] == ["--readme"]:
    sys.exit(every_language(sys.argv[2:]))
out = PICS / LANG if LANG else repo / "docs" / "截圖"
DEMO = json.loads((repo / "docs" / "readme" / "text" / f"{LANG or 'zh-TW'}.json").read_text(encoding="utf-8"))["demo"]
out.mkdir(parents=True, exist_ok=True)
HOME = Path(tempfile.mkdtemp(prefix="kit-"))
os.environ["AI_CHROME_PROFILE"] = str(HOME / ".ai-chrome")
os.environ["AI_KIT_HOME"] = str(HOME / ".ai-image-kit")
os.environ["AI_KIT_NO_AUTO_UPDATE"] = "1"
(HOME / ".ai-chrome").mkdir()
(HOME / ".ai-chrome-2").mkdir()
sys.path.insert(0, str(repo / "tools"))

import app  # noqa: E402
import accounts  # noqa: E402
import i18n  # noqa: E402
import ocr  # noqa: E402
import transcript  # noqa: E402

ART = repo / "docs" / "設計稿" / "素材" / "圖"
SECRET = [os.environ.get("USERNAME", "") or "x" * 40, os.environ.get("USERPROFILE", "") or "x" * 40, "AppData", "\\Temp", "@"]
app.IMG = HOME / "img"
app._version = lambda: ""  # 截圖不寫版本號：不然每次發版圖都舊了；也不會跳出更新歷程（#9）
app.IMG.mkdir()
now = time.time()
go = threading.Event()


# ---------- 假的素材 ----------

def make_video(src: Path, dst: Path) -> None:
    import av
    from PIL import Image, ImageOps
    img = ImageOps.fit(Image.open(src).convert("RGB"), (1280, 720))
    with av.open(str(dst), "w") as c:
        s = c.add_stream("libx264", rate=24)
        s.width, s.height, s.pix_fmt = 1280, 720, "yuv420p"
        for _ in range(240):
            for p in s.encode(av.VideoFrame.from_image(img)):
                c.mux(p)
        for p in s.encode():
            c.mux(p)


def make_mp3(dst: Path, seconds: int) -> None:
    import av
    import numpy as np
    with av.open(str(dst), "w") as c:
        s = c.add_stream("libmp3lame", rate=24000, layout="mono")
        s.bit_rate = 64000
        n = 0
        while n < seconds * 24000:
            f = av.AudioFrame.from_ndarray(np.zeros((1, 1152), dtype=np.float32), format="fltp", layout="mono")
            f.sample_rate, f.pts = 24000, n
            for p in s.encode(f):
                c.mux(p)
            n += 1152
        for p in s.encode():
            c.mux(p)


def put(src: Path, name: str, age: float) -> Path:
    dst = app.IMG / name
    dst.write_bytes(src.read_bytes())
    os.utime(dst, (now - age, now - age))
    return dst


put(ART / "sample-cabin.webp", "muse-20261212-201530-1.webp", 8 * 86400)
put(ART / "sample-shiba.webp", "gemini-20261219-183012-1.jpg", 86400 + 3600)
make_video(ART / "sample-shiba.webp", app.IMG / "muse-20261220-083012-1.mp4")
os.utime(app.IMG / "muse-20261220-083012-1.mp4", (now - 2 * 3600, now - 2 * 3600))
put(ART / "sample-lighthouse.webp", "muse-20261220-093610-1.webp", 3600)

# ---------- 假的帳號和用量 ----------

accounts.set_name(1, DEMO["acct"])


def at(days: int, hour: int = 0) -> float:
    d = (datetime.now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return d.timestamp()


server, a = app.make_server(PORT)
a.refresh = lambda *args, **kw: None  # 不要去讀真的剩多少
a.live[(1, "muse")] = ({"status": "ok", "plan": "免費", "windows": [{"label": "每週", "remaining": 51, "resets_at": at(7)}]}, now)
a.live[(1, "gemini")] = ({"status": "ok", "plan": "Pro", "windows": [{"label": "5 小時", "remaining": 99, "resets_at": now + 3 * 3600},
                                                                    {"label": "每週", "remaining": 80, "resets_at": at(6)}]}, now)
a.live[(2, "muse")] = ({"status": "ok", "plan": "免費", "windows": [{"label": "每週", "remaining": 6, "resets_at": at(6)}]}, now)
a.live[(2, "gemini")] = ({"status": "ok", "plan": "免費", "windows": [{"label": "5 小時", "remaining": 100, "resets_at": now + 5 * 3600},
                                                                    {"label": "每週", "remaining": 72, "resets_at": at(6)}]}, now)
app.transcript.probe_duration = lambda p: 11460.0 if "週會" in p.name else 1310.0
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{PORT}/?t={a.token}"

# ---------- 假的 kit ----------

DRAWN = []
MEETING = """（說話的人是 NotebookLM 看文字猜的，名字也是，可能會標錯）
王經理：好，那我們開始。今天主要確認新版的上線時間，還有客服那邊回報的幾個問題。
陳小姐：上線時間我這邊沒問題，測試環境上週五已經全部跑過一次了。
王經理：客服回報的那三個問題，有誰可以先說明一下現在的狀況？
林工程師：第一個是登入之後畫面會閃一下，已經找到原因，是快取的設定。
陳小姐：第二個比較麻煩，要跟廠商確認，最快下週三會有回覆。
王經理：了解。那第三個呢？
林工程師：第三個是匯出報表的時候日期格式不對，這個今天就可以修好。
王經理：好，那我們把上線時間先訂在下個月第一個星期一，大家有問題嗎？
陳小姐：沒問題。我會在週會之前把測試報告整理好寄給大家。
說話者 4：客服那邊我會先跟他們說一聲，請他們準備說明文件。
王經理：好，謝謝。那廠商那邊的回覆出來，再麻煩陳小姐通知我。
陳小姐：好，我收到就轉給你。
林工程師：我修好日期格式之後，會再請客服幫忙測一次。
王經理：那今天就先這樣，辛苦大家。
"""
PAGES = """──── 第 1 頁 ────

估價單

客戶：好朋友咖啡有限公司　　日期：2026/12/18
估價單號：Q-2026-1218　　有效期限：30 天

品名\t規格\t數量\t單價\t小計
咖啡豆（耶加雪菲）\t1 公斤\t5\t1,280\t6,400
濾紙\t100 張\t20\t85\t1,700
手沖壺\t不鏽鋼 600ml\t2\t1,450\t2,900
合計\t\t\t\t11,000

備註：
1. 以上價格含稅，運費另計。
2. 訂購滿 10,000 元免運費。

──── 第 2 頁 ────

付款方式：匯款或月結 30 天
聯絡人：陳小姐　電話：(02) 2345-6789

〔圖片：公司大小章〕

──── 第 6 頁 ────

收據

日期：2026/12/19
品名\t數量\t金額
拿鐵（大杯）\t2\t260
檸檬塔\t1\t95
合計\t\t355
"""
files = HOME / "掃描"
files.mkdir()
docs = []
for name, size in (("估價單.pdf", 2_400_000), ("收據-1.jpg", 860_000), ("收據-2.jpg", 910_000)):
    f = files / name
    f.write_bytes(b"x" * size)
    docs.append(f)
rec = HOME / "會議錄音"
rec.mkdir()


def fake_kit(args, on_event, on_line, on_start=None):
    kind = args[0]
    if kind == "draw":
        stamp = "muse-20261220-101530"

        def made(i, acct):
            p = put(ART / f"sample-succulent-{i}.webp", f"{stamp}-{i}.webp", 0)
            DRAWN.append(p)
            on_event({"step": "ok", "account": acct, "via": "muse", "item": i, "files": [str(p)]})
            on_event({"say": f"第 {i} 張：畫好了（Muse 帳號 {acct}）"})
        on_event({"say": "一次畫 4 張，分給 2 個帳號同時畫…"})
        on_event({"step": "start", "account": 1, "via": "muse", "item": 1})
        on_event({"step": "start", "account": 2, "via": "muse", "item": 2})
        made(1, 1)
        made(2, 2)
        on_event({"step": "start", "account": 1, "via": "muse", "item": 3})
        on_event({"say": "第 3 張：Muse 帳號 1（公司的）畫圖中，大約要等一分鐘…"})
        on_event({"step": "start", "account": 2, "via": "muse", "item": 4})
        on_event({"say": "第 4 張：Muse 帳號 2 畫圖中，大約要等一分鐘…"})
        go.wait()
        go.clear()
        made(3, 1)
        made(4, 2)
        on_event({"done": 0, "files": [str(p) for p in DRAWN]})
        return 0
    if kind == "video":
        f = app.IMG / "muse-20261220-102210-1.mp4"
        shutil.copyfile(app.IMG / "muse-20261220-083012-1.mp4", f)
        on_event({"step": "start", "account": 1, "via": "muse"})
        on_event({"step": "ok", "account": 1, "via": "muse", "files": [str(f)]})
        on_event({"done": 0, "files": [str(f)]})
        return 0
    if kind == "transcribe":
        audio = Path(next(x for x in args if x.endswith(".m4a")))
        txt = audio.with_suffix(".txt")
        if "週會" in audio.name:  # 長的錄音：切成 10 段，轉到第 4 段的時候截圖
            on_event({"say": "錄音有 3 小時 11 分，整個一次轉會少一大段：切成 10 段，一段一段轉"})
            on_event({"parts": [{"start": i * 1146, "length": 1146} for i in range(10)], "duration": 11460})
            for i in range(1, 11):
                acct = 1 if i % 2 else 2
                on_event({"say": f"第 {i}/10 段（{transcript.hms((i - 1) * 1146)}～{transcript.hms(i * 1146)}）："})
                on_event({"step": "start", "account": acct, "via": "gemini", "item": i})
                on_event({"say": f"Gemini 帳號 {acct}{'（公司的）' if acct == 1 else ''} 轉逐字稿中…"})
                if i == 4:
                    go.wait()
                    go.clear()
                on_event({"step": "ok", "account": acct, "via": "gemini", "item": i})
                on_event({"part_done": i, "ok": True})
            txt.write_text("好，我們開始。\n", encoding="utf-8")
            on_event({"saved": str(txt)})
            on_event({"done": 0, "files": [str(txt)]})
            return 0
        on_event({"step": "start", "account": 1, "via": "notebooklm"})
        on_event({"say": "上傳好了，NotebookLM 正在聽…"})
        on_event({"step": "ok", "account": 1, "via": "notebooklm"})
        txt.write_text(re.sub(r"^.*?：", "", MEETING.split("\n", 1)[1], flags=re.M), encoding="utf-8")
        on_event({"saved": str(txt)})
        on_event({"stage": "speakers"})
        on_event({"say": "接著標出每一句是誰說的…"})
        on_event({"spk": 1, "of": 1})
        txt.write_text(MEETING, encoding="utf-8")
        on_event({"speakers": "ok", "names": ["王經理", "陳小姐", "林工程師"]})
        transcript.remember(txt, audio)
        on_event({"done": 0, "files": [str(txt)]})
        return 0
    if kind == "ocr":
        on_event({"parts": [{"first": 1, "last": 1}], "pages": 1} if LANG else {"parts": [{"first": 1, "last": 5}, {"first": 6, "last": 7}], "pages": 7})
        on_event({"say": "一共 7 頁，分成 2 段（一段最多 5 頁），轉成文字中…"})
        on_event({"step": "start", "account": 1, "via": "gemini", "item": 1})
        if not LANG:
            on_event({"step": "start", "account": 2, "via": "gemini", "item": 2})
            on_event({"step": "ok", "account": 2, "via": "gemini", "item": 2})
        on_event({"step": "ok", "account": 1, "via": "gemini", "item": 1})
        for k in (1,) if LANG else (1, 2):
            on_event({"part_done": k, "ok": True})
        docx, txt = files / f"{doc_name}.docx", files / f"{doc_name}.txt"
        docx.write_bytes(b"docx")
        txt.write_text(PAGES, encoding="utf-8-sig")
        ocr.remember(txt, docx, docs, 1 if LANG else 7, 0)
        on_event({"done": 0, "files": [str(docx), str(txt)]})
        return 0
    # speak
    on_event({"spoken": 0, "of": 23})
    on_event({"say": "文章切成 23 段（一段最多 150 字），唸好接成一個檔：第三課-春天的早晨.mp3"})
    for item, acct in ((1, 1), (2, 2), (3, 1)):
        on_event({"step": "start", "account": acct, "via": "muse", "item": item})
        on_event({"step": "ok", "account": acct, "via": "muse", "item": item})
    on_event({"spoken": 23, "of": 23})
    on_event({"stage": "join"})
    mp3 = app.IMG / f"{DEMO['story']}.mp3"
    make_mp3(mp3, 4 * 60 + 5)
    (app.IMG / f"{DEMO['story']}-段落").mkdir()
    on_event({"done": 0, "files": [str(mp3)]})
    return 0


app.stream_kit = fake_kit
doc_name = "估價單等3個"
if LANG:  # README：每種語言自己的假資料
    MEETING = "\n".join([MEETING.split("\n", 1)[0]] * (LANG == "zh-TW") + DEMO["meeting"]) + "\n"
    PAGES = "\n".join(DEMO["page"]) + "\n"
    docs = [files / DEMO["doc"]]
    docs[0].write_bytes(b"x" * 2_400_000)
    doc_name = Path(DEMO["doc"]).stem


def wait_job(kind: str, phases=("done", "failed", "stopped")) -> app.Job:
    for _ in range(300):
        job = a.jobs.get(kind)
        if job and job.phase in phases:
            return job
        time.sleep(0.1)
    raise SystemExit(f"{kind} 沒有做完")


# ---------- 截圖 ----------

from playwright.sync_api import sync_playwright  # noqa: E402


def shot(page, name: str) -> None:
    page.wait_for_timeout(1200)
    text = page.evaluate("document.body.innerText")
    # 整個字才算（印尼文的「Minggu」裡面有 Ming，不是使用者名稱）
    bad = [s for s in SECRET if s and re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])" if s.isalnum() else re.escape(s), text, re.I)]
    if bad:
        raise SystemExit(f"{name}：畫面上有不該出現的字 {bad}")
    page.screenshot(path=str(out / f"{name}.png"))
    print("截好", name)


def frame(page, front: Path, back: Path, dest: Path) -> None:
    """最上面的大圖：兩個視窗疊在一起，後面是懶人包的顏色"""
    import base64
    data = [base64.b64encode(p.read_bytes()).decode() for p in (front, back)]
    page.goto("about:blank")  # 離開視窗的網頁：它的安全設定不准用這裡的樣式和圖
    page.set_viewport_size({"width": 1600, "height": 860})
    page.set_content(f"""<style>body{{margin:0;height:860px;overflow:hidden;position:relative;
      background:radial-gradient(circle at 12% 15%,#FFD9C7,transparent 45%),radial-gradient(circle at 90% 85%,#BFE5DE,transparent 50%),#FBF3EA}}
      img{{position:absolute;width:1010px;border-radius:14px;box-shadow:0 24px 70px rgba(60,35,15,.28),0 2px 8px rgba(60,35,15,.15)}}</style>
      <img style="right:60px;top:50px" src="data:image/png;base64,{data[1]}"><img style="left:60px;top:150px" src="data:image/png;base64,{data[0]}">""")
    page.wait_for_function("[...document.images].every(i => i.complete && i.naturalWidth)")
    page.screenshot(path=str(dest))


def localized() -> None:
    """README 用的六張"""
    from PIL import Image
    i18n.choose(LANG)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1100, "height": 720}, locale=LANG)

        def grab(tab: str, name: str, wait: str) -> None:
            page.goto(f"{URL}#{tab}")
            page.wait_for_selector(wait)
            shot(page, name)
        a.start_job("draw", {"prompt": DEMO["prompt"], "count": 4})
        for _ in range(100):
            if len(DRAWN) >= 2:
                break
            time.sleep(0.1)
        for piece in a.jobs["draw"].pieces:
            if piece.get("state") == "now":
                piece["since"] -= 38
        grab("draw", "draw", ".acct")
        go.set()
        job = wait_job("draw")
        job.started = job.ended - 108
        grab("draw", "front", ".preview img")
        a.start_job("video", {"prompt": DEMO["video_prompt"]})
        job = wait_job("video")
        job.started = job.ended - 96
        grab("video", "video", ".preview video")
        meeting = rec / DEMO["rec"]
        meeting.write_bytes(b"x" * 9_800_000)
        a.set_audio(meeting)
        time.sleep(0.3)
        a.start_transcribe({})
        job = wait_job("transcribe")
        job.started = job.ended - 160
        grab("transcribe", "tr", ".doc-view .who")
        a.add_docs(docs)
        a.start_ocr({"note": ""})
        job = wait_job("ocr")
        job.started = job.ended - 62
        grab("ocr", "ocr", ".doc-view")
        a.start_speak({"text": (DEMO["text"] + "\n\n") * 12, "name": DEMO["story"], "speed": 85})
        job = wait_job("speak")
        job.started = job.ended - 245
        grab("speak", "sp", ".sound-card")
        frame(page, out / "front.png", out / "tr.png", out / "hero.png")
        browser.close()
    (out / "front.png").unlink()
    for png in out.glob("*.png"):
        Image.open(png).convert("RGB").save(png.with_suffix(".webp"), quality=86, method=6)
        png.unlink()


if LANG:
    localized()
    server.shutdown()
    shutil.rmtree(HOME, ignore_errors=True)
    sys.exit(0)

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1100, "height": 720}, locale="zh-TW")

    # 1. 換語言（英文、選單打開）
    i18n.choose("en")
    page.goto(URL + "#draw")
    page.wait_for_selector(".acct")
    page.click("button.lang")
    shot(page, "視窗-換語言")
    i18n.choose("zh-TW")

    # 2. 畫圖：寫好描述、選 4 張
    page.goto(URL + "#draw")
    page.wait_for_selector(".acct")
    page.fill("textarea.prompt", "一盆放在窗台上的小多肉植物，柔和的晨光，扁平插畫風格")
    page.get_by_role("radio", name="4 張", exact=True).click()
    shot(page, "視窗-畫圖")

    # 3. 同時畫：畫好 2 張、2 張畫圖中
    page.get_by_role("button", name="畫 4 張").click()
    for _ in range(100):
        if len(DRAWN) >= 2:
            break
        time.sleep(0.1)
    for piece in a.jobs["draw"].pieces:  # 畫了一陣子的樣子（「已經 38 秒」）
        if piece.get("state") == "now":
            piece["since"] -= 38
    shot(page, "視窗-同時畫")

    # 4. 畫好了
    go.set()
    job = wait_job("draw")
    job.started = job.ended - 108
    shot(page, "視窗-畫好了")

    # 5. 轉逐字稿：3 小時的會議切成 10 段，轉到第 4 段
    meeting = rec / "週會-1215.m4a"
    meeting.write_bytes(b"x" * 86_000_000)
    a.set_audio(meeting)
    time.sleep(0.3)
    a.start_transcribe({})
    page.goto(URL + "#transcribe")
    for _ in range(100):
        job = a.jobs.get("transcribe")
        if job and job.parts and len([p for p in job.parts if p["state"] == "ok"]) == 3:
            break
        time.sleep(0.1)
    for part in a.jobs["transcribe"].parts:
        if part.get("since") and part["state"] != "ok":
            part["since"] -= 52
    shot(page, "視窗-轉逐字稿")
    go.set()
    wait_job("transcribe")
    a.clear_job("transcribe")

    # 6. 逐字稿好了（NotebookLM，標好說話的人）、點名字改是誰說的
    short = rec / "產品會議-1218.m4a"
    short.write_bytes(b"x" * 9_800_000)
    a.set_audio(short)
    time.sleep(0.3)
    a.start_transcribe({})
    job = wait_job("transcribe")
    job.started = job.ended - 2 * 60 - 40
    page.goto(URL + "#transcribe")
    page.wait_for_selector(".doc-view .who")
    shot(page, "視窗-逐字稿好了")
    page.locator(".doc-view .who").nth(5).click()
    shot(page, "視窗-改說話的人")

    # 7. 轉文字好了
    a.add_docs(docs)
    a.start_ocr({"note": ""})
    job = wait_job("ocr")
    job.started = job.ended - (3 * 60 + 12)
    page.goto(URL + "#ocr")
    page.wait_for_selector(".doc-view")
    shot(page, "視窗-轉文字好了")

    # 8. 唸好了
    text = ("第三課　春天的早晨\n\n"
            "天剛亮，窗外的小鳥就開始唱歌了。小明揉揉眼睛，拉開窗簾，看見院子裡的桃花開得好熱鬧，"
            "粉紅色的花瓣在風裡輕輕搖著。媽媽在廚房煎蛋，香味飄滿了整個屋子。\n\n" * 12)
    a.start_speak({"text": text, "name": "第三課-春天的早晨", "speed": 85})
    job = wait_job("speak")
    job.started = job.ended - (4 * 60 + 5)
    page.goto(URL + "#speak")
    page.wait_for_selector(".sound-card")
    shot(page, "視窗-唸好了")
    browser.close()
server.shutdown()
shutil.rmtree(HOME, ignore_errors=True)
print("截好了：", out)

import release_check  # noqa: E402

release_check.record("guide")
