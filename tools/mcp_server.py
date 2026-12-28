# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""懶人包的 MCP 服務：讓「別的專案」裡的 AI（Claude Code、OpenCode…）也能叫懶人包畫圖、做影片、轉逐字稿、查剩多少。

接上去：kit mcp setup（幫 Claude Code、OpenCode 登記）；其他支援 MCP 的 AI 看 kit mcp 印出來的設定。
它們會用這個指令開這支（stdio，一行一個 JSON-RPC 訊息）：
  uv run -q --script <懶人包>/tools/mcp_server.py

做法：
- 畫圖、做影片、轉逐字稿跑的是 kit.py draw|video|transcribe（AI_KIT_EVENTS=1）：挑帳號、換帳號、記用完、自動更新都跟在懶人包裡下指令一樣。
  圖存在懶人包的 img/、逐字稿存在錄音旁邊；給了 save_dir 就再複製一份過去（例如那個專案的 assets 資料夾）。
- 各家 AI 等一個工具的時間不一樣（OpenCode 1.x 預設 30 秒、有的 60 秒），所以每個工具最多等 25 秒（AI_KIT_MCP_WAIT 可以改）：
  還沒畫好就先回「還在畫」和工作編號，AI 再用 check_job 查。有 progressToken 的話邊做邊送進度。
- 「自動」：先用 Muse，每個帳號都沒畫出來，再換有人登入的 Gemini（跟視窗、AGENTS.md 一樣）。
- 只用 Python 標準函式庫；stdout 只放協定訊息，其他都寫到 stderr。
"""
import base64
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from accounts import enabled_accounts, last_login  # noqa: E402
import projects  # noqa: E402
from kitrun import ROOT, run_kit, stream_kit  # noqa: E402
from services import get, readers, speakers_tts, transcribers  # noqa: E402
from prompting import MAX_PROMPT, SHAPES, shape_prompt  # noqa: E402

NAME = "ai-lazy-kit"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # 新的在前
WAIT = float(os.environ.get("AI_KIT_MCP_WAIT") or 25)
IMG = ROOT / "img"
SERVICE_NAMES = {"muse": "Muse", "gemini": "Gemini", "notebooklm": "NotebookLM"}
MAKERS = {"draw": ["muse", "gemini"], "video": ["muse", "gemini"], "transcribe": [s.key for s in transcribers()],
          "ocr": [s.key for s in readers()], "speak": [s.key for s in speakers_tts()]}
MAX_COUNT = 10  # 一次最多畫幾張（跟 kit draw --count 一樣）
IMAGE_TYPES = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif"}
WORDS = {"draw": {"doing": "還在畫", "made": "畫好了", "fail": "沒有畫出來", "out": "畫出來", "what": "圖"},
         "video": {"doing": "影片還在做", "made": "影片做好了", "fail": "沒有做出影片", "out": "做出影片", "what": "影片"},
         "transcribe": {"doing": "還在轉逐字稿", "made": "逐字稿好了", "fail": "沒有轉出逐字稿", "out": "轉出逐字稿",
                        "what": "逐字稿"},
         "speakers": {"doing": "還在標說話的人", "made": "標好說話的人了", "fail": "沒有標出說話的人", "out": "標出說話的人",
                      "what": "說話的人"},
         "ocr": {"doing": "還在轉文字", "made": "轉好了", "fail": "沒有轉出文字", "out": "轉出文字", "what": "文字"},
         "speak": {"doing": "還在唸", "made": "唸好了", "fail": "沒有唸出來", "out": "唸出來", "what": "語音檔"}}
AUDIO_EXT = (".m4a", ".mp3", ".wav", ".aac", ".ogg", ".oga", ".opus", ".flac", ".wma", ".amr", ".webm", ".mp4", ".mov")
DOC_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic", ".heif", ".pdf")  # 跟 ocr.KINDS 一樣
MAX_DOCS = 50          # 一次最多幾個檔案（跟 ocr.MAX_FILES 一樣）
MAX_SPEAK = 100_000    # 唸稿一次最多幾個字
SHORT_SPEAK = 500      # 比這長（或有換行）的字寫成暫存的文字檔交給 kit speak --text（跟 speech.MAX_LINE 一樣）

INSTRUCTIONS = (
    "AI 懶人包：用使用者自己的 Muse、Gemini 帳號畫圖、做影片（不用 API 金鑰），有好幾個帳號時會自己輪流用、用完換下一個。\n"
    "- 畫圖用 draw_image（20～60 秒），做影片用 make_video（1～3 分鐘），錄音轉逐字稿用 transcribe_audio"
    "（先用 NotebookLM 整個錄音一次轉，一小時的錄音大約一兩分鐘，轉好再請它看文字猜每一句是誰說的，2 小時的會議多 6 分鐘左右；"
    "說話的人可能標錯）。開始前先跟使用者說大約要等多久。已經有的逐字稿要標說話的人：label_speakers。\n"
    "- 圖片、掃描的 PDF 轉成文字（OCR）用 ocr_document：好幾個檔案照順序接成一份，存成 Word 和 .txt（表格會留著）；"
    "5 頁大約一兩分鐘，好幾段分給不同帳號同時轉。只有 Gemini 能轉。\n"
    "- 文字唸成語音檔用 speak_text：短的一個 mp3；長的文章自動切段、分給不同帳號同時唸，再接成一個 mp3"
    "（一千字大約幾分鐘）。只有 Muse 能唸，中文聲音是中國大陸口音；破音字唸錯時，把那個字換成同音、只有一個讀音的字再唸。\n"
    "- 參考圖：draw_image 給 reference_images（圖檔的絕對路徑），會照著參考圖畫。\n"
    "- 同一個描述要好幾張：draw_image 給 count（最多 10），會分給不同帳號同時畫。不要同時呼叫好幾次 draw_image，"
    "同一個帳號一次只畫一張，只會排隊。\n"
    "- 工具最多等 25 秒；回「還在畫」時，接著用 check_job 查（它也會等一下），直到畫好或失敗。不要重送同一張，會多花額度。\n"
    "- 描述照使用者說的寫，中文可以；沒說的補上風格。比例用 shape 選；系統會自己補「畫面裡不要有文字和商標」（使用者要字就寫在描述裡）。\n"
    "- 不畫真實的人物（明星、政治人物）和品牌商標：會被拒絕，也有法律問題，建議使用者改成一般的描述。\n"
    "- 要放進專案就給 save_dir（絕對路徑），圖會複製一份過去；原本的留在懶人包的 img/<專案名稱>/（project 沒給就用現在這個專案的資料夾名稱）。\n"
    "- 說沒有登入、找不到 uv、或這台電腦被鎖住：請使用者到懶人包的資料夾，跟那裡的 AI 說「幫我設定」或「幫我檢查這台電腦」。")

_SHAPE = {"type": "string", "enum": list(SHAPES), "description": "比例：16:9 橫的、9:16 直的、1:1 方形。沒給就不指定"}
_SERVICE = {"type": "string", "enum": ["auto", *MAKERS["draw"]], "default": "auto",
            "description": "auto＝先用 Muse，都沒畫出來再換 Gemini；或指定一個"}
_PROJECT = {"type": "string", "maxLength": 60,
            "description": "專案名稱：檔案放進懶人包的 img/<專案名稱>/。沒給就用你現在這個專案的資料夾名稱"}
_SAVE = {"type": "string", "description": "再複製一份到這個資料夾（絕對路徑，例如專案的 assets）；沒給就只存在懶人包的 img"}
TOOLS = [
    {"name": "draw_image", "title": "畫圖",
     "description": ("用使用者的 Muse／Gemini 帳號畫圖（一張 20～60 秒；count 張會分給不同帳號同時畫）。"
                     "最多等 25 秒，還沒好會回工作編號，再用 check_job 查。"),
     "inputSchema": {"type": "object", "properties": {
         "prompt": {"type": "string", "description": "要畫什麼（中文可以）：主角、場景、風格", "maxLength": MAX_PROMPT},
         "shape": _SHAPE, "service": _SERVICE, "save_dir": _SAVE, "project": _PROJECT,
         "count": {"type": "integer", "minimum": 1, "maximum": MAX_COUNT, "default": 1,
                   "description": "同一個描述畫幾張（有好幾個帳號時分給不同帳號同時畫，帳號不夠就排隊）"},
         "preview": {"type": "boolean", "default": False, "description": "true＝結果裡附上圖片本身（讓你看得到畫成怎樣；最多 4 張）"},
         "reference_images": {"type": "array", "items": {"type": "string"}, "maxItems": 4,
                              "description": "參考圖（圖檔的絕對路徑，最多 4 張）：照著它的樣子、風格畫"}},
         "required": ["prompt"], "additionalProperties": False},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}},
    {"name": "make_video", "title": "做一段影片",
     "description": "用使用者的帳號做一段影片（大約 10 秒、有聲音，要 1～3 分鐘）。最多等 25 秒，還沒好會回工作編號，再用 check_job 查。",
     "inputSchema": {"type": "object", "properties": {
         "prompt": {"type": "string", "description": "主角在做什麼、場景、鏡頭（例如慢慢推近）、風格", "maxLength": MAX_PROMPT},
         "shape": {**_SHAPE, "enum": ["16:9", "9:16"], "description": "比例：16:9 橫的、9:16 直的"},
         "service": _SERVICE, "save_dir": _SAVE, "project": _PROJECT},
         "required": ["prompt"], "additionalProperties": False},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}},
    {"name": "transcribe_audio", "title": "錄音轉逐字稿",
     "description": ("把一個錄音檔（m4a、mp3、wav…，最多 500 MB）轉成逐字稿，存成錄音旁邊同名的 .txt。"
                     "NotebookLM 最快、從頭到尾都有，轉好再請它看文字猜每一句是誰說的（speakers，預設要）；"
                     "Gemini 聽聲音分說話的人，長的錄音切成 20 分鐘一段轉，再把每一段的說話者對起來。"
                     "錄音越長要等越久；最多等 25 秒，還沒好會回工作編號，再用 check_job 查。"),
     "inputSchema": {"type": "object", "properties": {
         "audio_path": {"type": "string", "description": "錄音檔的絕對路徑"},
         "note": {"type": "string", "maxLength": MAX_PROMPT,
                  "description": "另外的要求（例如說話的人是誰、專有名詞怎麼寫），沒有就不用給。說話的人是誰會給 NotebookLM 猜名字參考；"
                                 "speakers 是 false 又有給的話，auto 會先用 Gemini（NotebookLM 轉文字時不看要求）"},
         "speakers": {"type": "boolean", "default": True,
                      "description": "轉好之後標出每一句是誰說的（看文字猜的，可能標錯；2 小時的會議多 6 分鐘左右）"},
         "service": {**_SERVICE, "enum": ["auto", *MAKERS["transcribe"]],
                     "description": "auto＝先用 NotebookLM，不行再換 Gemini，最後才是 Muse（只能轉幾分鐘內的短錄音）；或指定一個"},
         "save_dir": {"type": "string", "description": "再複製一份逐字稿到這個資料夾（絕對路徑）；沒給就只存在錄音旁邊"}},
         "required": ["audio_path"], "additionalProperties": False},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}},
    {"name": "label_speakers", "title": "標出逐字稿裡是誰說的",
     "description": ("請 NotebookLM 看逐字稿的文字，猜每一句是誰說的，直接寫回同一個 .txt（字不改，只在前面加名字；標過的會重新猜）。"
                     "2 小時的會議大約 6 分鐘；最多等 25 秒，還沒好會回工作編號，再用 check_job 查。"),
     "inputSchema": {"type": "object", "properties": {
         "transcript_path": {"type": "string", "description": "逐字稿（.txt）的絕對路徑"},
         "note": {"type": "string", "maxLength": MAX_PROMPT, "description": "說話的人是誰（例如：說話的是王經理和陳小姐），沒有就不用給"}},
         "required": ["transcript_path"], "additionalProperties": False},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}},
    {"name": "ocr_document", "title": "圖片、PDF 轉成文字",
     "description": ("把圖片（手機拍的、截圖）或掃描的 PDF 轉成文字（OCR）：照原本的版面，標題、條列、表格都留著，"
                     "好幾個檔案照順序接成一份，存成 Word（.docx）和純文字（.txt，表格的欄用 Tab 隔開），放在第一個檔案旁邊。"
                     "每 5 頁一段，好幾段分給不同帳號同時轉，5 頁大約一兩分鐘；最多等 25 秒，還沒好會回工作編號，再用 check_job 查。"),
     "inputSchema": {"type": "object", "properties": {
         "files": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MAX_DOCS,
                   "description": "圖片或 PDF 的絕對路徑（png、jpg、webp、heic、pdf…），照這個順序接成一份"},
         "note": {"type": "string", "maxLength": MAX_PROMPT, "description": "另外的要求（例如：表格照原本的欄位、只要第二頁的表格），沒有就不用給"},
         "service": {**_SERVICE, "enum": ["auto", *MAKERS["ocr"]], "description": "auto＝用能轉的服務（現在只有 Gemini）"},
         "save_dir": {"type": "string", "description": "再複製一份 Word 和 .txt 到這個資料夾（絕對路徑）；沒給就只存在第一個檔案旁邊"}},
         "required": ["files"], "additionalProperties": False},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}},
    {"name": "speak_text", "title": "文字唸成語音檔",
     "description": ("把文字唸成 mp3（文字轉語音）。短的一個檔；長的文章（或 text_path 給文字檔）自動照段落、句子切開，"
                     "分給不同帳號同時唸，再接成一個 mp3，每一段的語音檔留在「<名字>-段落」資料夾"
                     "（再唸一次同樣的名字，只重唸沒唸好、或字改過的段落）。存在懶人包的 img/<專案名稱>/。"
                     "一千字大約幾分鐘；最多等 25 秒，還沒好會回工作編號，再用 check_job 查。"),
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string", "maxLength": MAX_SPEAK, "description": "要唸的字（照字一字不改地唸）。跟 text_path 給一個"},
         "text_path": {"type": "string", "description": "要唸的文字檔（.txt，UTF-8）的絕對路徑。跟 text 給一個"},
         "name": {"type": "string", "maxLength": 60, "description": "檔名（不含副檔名）；沒給就用文字檔的名字或時間"},
         "voice": {"type": "string", "maxLength": 60, "description": "聲音的名字（例如 Snug Balcony）；沒給就讓服務挑"},
         "speed": {"type": "integer", "minimum": 20, "maximum": 200, "description": "語速，平常的幾 %（100＝平常，85＝慢一點）"},
         "project": _PROJECT,
         "style": {"type": "string", "maxLength": 200, "description": "其他要求（例如：親切、像老師唸給小朋友聽）"},
         "service": {**_SERVICE, "enum": ["auto", *MAKERS["speak"]], "description": "auto＝用能唸的服務（現在只有 Muse）"},
         "save_dir": {"type": "string", "description": "再複製一份 mp3 到這個資料夾（絕對路徑，例如專案的 assets）"}},
         "additionalProperties": False},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}},
    {"name": "check_job", "title": "查畫好了沒",
     "description": ("查 draw_image／make_video／transcribe_audio／label_speakers／ocr_document／speak_text 回的工作："
                     "做好了回檔案，還在做就最多再等 25 秒。"),
     "inputSchema": {"type": "object", "properties": {
         "job": {"type": "string", "description": "工作編號（例如 draw-1）"},
         "preview": {"type": "boolean", "default": False, "description": "true＝結果裡附上圖片本身"}},
         "required": ["job"], "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "check_quota", "title": "查還剩多少",
     "description": "每個帳號、每個服務還剩多少、什麼時候恢復（Muse 每週恢復，每週用完後會用額外符元；Gemini 有 5 小時和每週兩種）。"
                    "預設看上次記下的數字（馬上回）；refresh=true 重新讀（一個帳號大約 15 秒）。",
     "inputSchema": {"type": "object", "properties": {"refresh": {"type": "boolean", "default": False}},
                     "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": True}},
    {"name": "list_accounts", "title": "列出帳號",
     "description": "懶人包裡有哪些帳號（編號、名字、上次檢查有沒有登入、有沒有停用、登入的 Muse、Google 信箱）。",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
]

_out = sys.stdout
_out_lock = threading.Lock()


def log(*parts) -> None:
    print(*parts, file=sys.stderr, flush=True)


def send(msg: dict) -> None:
    line = json.dumps(msg, ensure_ascii=True)  # 只用 ASCII：不管主控台是什麼編碼都不會壞
    with _out_lock:
        _out.write(line + "\n")
        _out.flush()


# ---------- 畫圖、做影片 ----------

class Job:
    def __init__(self, job_id: str, kind: str, prompt: str, shape: str | None, service: str, save_dir: Path | None,
                 count: int = 1):
        self.id, self.kind, self.prompt, self.service, self.save_dir = job_id, kind, prompt, service, save_dir
        self.count = count      # 要畫幾張
        self.missing: dict[int, str] = {}  # 這一輪沒畫出來的：第幾張 → 原因
        self.sent = shape_prompt(prompt, shape)
        self.started, self.ended = time.time(), 0.0
        self.lines: list[str] = []
        self.files: list[Path] = []
        self.copies: list[Path] = []
        self.copy_error = ""
        self.winner = ""
        self.winners: list[str] = []  # 「Muse 帳號 1」…（好幾張時可能有好幾個）
        self.made = 0           # 畫好幾張了（算張數，不算檔案：Muse 有時一張會多給別的檔案）
        self.final = ""         # 為什麼沒做出來：failed／none／disabled／unsupported／crash
        self.tail: list[str] = []
        self.notices: list[str] = []
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.on_line = None     # 有新進度時呼叫（送 progress 用）
        self.files_in: list[Path] = []  # 參考圖（draw）或錄音（transcribe）
        self.after: list[str] = []      # 做好了以後的提醒（例如逐字稿可能不完整）
        self.label = True               # 逐字稿：轉好之後標出說話的人
        self.speak_args: list[str] = []  # 唸稿：交給 kit speak 的參數
        self.project = ""              # 畫圖、影片、唸稿：放進 img/<專案>/
        self.cleanup: Path | None = None  # 做完要刪掉的暫存檔（唸稿的長文字）


JOBS: dict[str, Job] = {}
_jobs_lock = threading.Lock()
_count = {"draw": 0, "video": 0, "transcribe": 0, "speakers": 0, "ocr": 0, "speak": 0}


def may_use(service: str) -> bool:
    """有沒有帳號可能用得了這個服務（有一個沒停用、而且上次檢查不是「沒登入」的帳號）"""
    for n in enabled_accounts():
        last = last_login(get(service).login_key or service, n)
        if not last or last.get("ok"):
            return True
    return False


def _event(job: Job, event: dict) -> None:
    if "say" in event:
        for part in str(event["say"]).split("\n"):
            text = part.strip()
            if not text or text in ("畫好了：", "影片做好了：", "逐字稿好了：", "標好說話的人了：", "轉好了：", "唸好了：") or \
                    (Path(text).is_absolute() and Path(text).exists()):
                continue
            if any(w in text for w in ("可能少了後面", "逐字稿少了", "說話者的編號", "說話的人：", "說話的人沒有標出來",
                                       "沒轉出來", "Word 檔沒做出來", "每一段的語音檔在")):  # 可能不完整：做好了也要告訴 AI
                job.after.append(text[:300])
            job.lines.append(text[:300])
            if job.on_line:
                job.on_line(text[:300])
    elif "step" in event:
        kind, n, via = event.get("step"), event.get("account"), str(event.get("via") or "")
        if kind == "ok" and isinstance(n, int):
            job.winner = f"{SERVICE_NAMES.get(via, via)} 帳號 {n}"
            job.made += 1
            if job.winner not in job.winners:
                job.winners.append(job.winner)
            if job.kind not in ("ocr", "speak"):  # 轉文字、唸長文章：一段一段的是中間的檔案，最後的 done 才是結果
                _add_files(job, event.get("files") or [])
        elif kind == "gave_up" and isinstance(event.get("item"), int):
            job.missing[event["item"]] = str(event.get("why") or "")
        elif kind in ("failed", "none", "busy", "disabled", "unsupported"):
            job.final = kind
    elif "notice" in event:
        job.notices.append(str(event["notice"]))
    elif "done" in event:
        _add_files(job, event.get("files") or [])


def _add_files(job: Job, files: list) -> None:
    for item in files:
        path = Path(str(item))
        if path.is_file() and path not in job.files:
            job.files.append(path)


def _copy_out(job: Job) -> None:
    if not job.save_dir or not job.files:
        return
    try:
        job.save_dir.mkdir(parents=True, exist_ok=True)
        for src in job.files:
            dest, i = job.save_dir / src.name, 1
            while dest.exists():
                dest, i = job.save_dir / f"{src.stem}-{i}{src.suffix}", i + 1
            shutil.copy2(src, dest)
            job.copies.append(dest)
    except OSError as e:
        job.copy_error = f"沒有複製到 {job.save_dir}：{e}"


def run_job(job: Job) -> None:
    try:
        order = ([job.service] if job.service != "auto" else
                 [s.key for s in transcribers(bool(job.sent) and not job.label)] if job.kind == "transcribe" else
                 ["notebooklm"] if job.kind == "speakers" else MAKERS[job.kind])
        if job.kind in ("ocr", "speak"):  # 一個服務做完整份（沒轉出來的段落 kit 會自己換下一個服務）
            order = order[:1]
        for i, via in enumerate(order):
            need = job.count - job.made
            if need <= 0:
                break
            if i:
                if job.final == "disabled" or not may_use(via):
                    break
                if job.made:  # 好幾張只畫好一部分：剩下的改用下一個服務
                    job.lines.append(f"{SERVICE_NAMES[order[i - 1]]} 有 {need} 張沒{WORDS[job.kind]['out']}，改用 {SERVICE_NAMES[via]} 畫…")
                else:
                    job.lines.append(f"{SERVICE_NAMES[order[i - 1]]} 都沒有{WORDS[job.kind]['out']}，改用 {SERVICE_NAMES[via]} 試試…")
            job.final = ""
            job.missing = {}
            done = {"seen": False}

            def on_event(event: dict, done=done) -> None:
                with job.lock:
                    _event(job, event)
                done["seen"] = done["seen"] or "done" in event

            if job.kind == "speakers":
                code = stream_kit(["speakers", str(job.files_in[0]), *([job.sent] if job.sent else [])], on_event, job.tail.append)
                if (code is None or not done["seen"]) and not job.final:
                    job.final = "crash"
                break
            if job.kind == "transcribe":
                args = [*([] if job.label else ["--no-speakers"]), str(job.files_in[0]), *([job.sent] if job.sent else [])]
            elif job.kind == "ocr":
                args = [*(str(f) for f in job.files_in), *([job.sent] if job.sent else [])]
                via = "" if job.service == "auto" else via
            elif job.kind == "speak":
                args = job.speak_args
            else:
                count = ["--count", str(need)] if need > 1 else []
                images = [w for f in job.files_in for w in ("--image", str(f))]
                args = [*images, *count, job.sent]
            where = ["--project", job.project] if job.project else []
            code = stream_kit([job.kind, *(["--via", via] if via else []), *where, *args], on_event, job.tail.append)
            if (code is None or not done["seen"]) and not job.final:
                job.final = "crash"
        _copy_out(job)
    except Exception as e:  # noqa: BLE001  回給 AI 說出錯了就好，服務不要停
        job.final = "crash"
        job.tail.append(f"{type(e).__name__}: {e}")
    finally:
        if job.cleanup:
            job.cleanup.unlink(missing_ok=True)
        job.ended = time.time()
        job.done.set()


def _paths(raw, kinds: tuple[str, ...], what: str, limit: int) -> list[Path] | str:
    """AI 給的檔案路徑（一個字串或一串）→ 確定存在的絕對路徑；不對就回錯誤訊息"""
    items = [raw] if isinstance(raw, str) else list(raw or [])
    if len(items) > limit:
        return f"{what}最多 {limit} 個"
    found = []
    for item in items:
        f = Path(str(item)).expanduser()
        if not f.is_absolute():
            f = Path.cwd() / f
        if not f.is_file():
            return f"找不到{what}：{item}（要給絕對路徑）"
        if f.suffix.lower() not in kinds:
            return f"{what}要是 {'、'.join(kinds)}：{item}"
        found.append(f.resolve())
    return found


def start_transcribe(args: dict) -> Job | str:
    audio = _paths(str(args.get("audio_path") or ""), AUDIO_EXT, "錄音檔", 1) if args.get("audio_path") else "audio_path 是空的：要給錄音檔的絕對路徑"
    if isinstance(audio, str):
        return audio
    note = " ".join(str(args.get("note") or "").split())
    if len(note) > MAX_PROMPT:
        return f"note 太長了：最多 {MAX_PROMPT} 個字"
    service = str(args.get("service") or "auto")
    if service != "auto" and service not in MAKERS["transcribe"]:
        return f"service 只能是 auto、{'、'.join(MAKERS['transcribe'])}"
    save_dir = None
    if args.get("save_dir"):
        save_dir = Path(str(args["save_dir"])).expanduser()
        if not save_dir.is_absolute():
            save_dir = Path.cwd() / save_dir
    with _jobs_lock:
        _count["transcribe"] += 1
        job = Job(f"transcribe-{_count['transcribe']}", "transcribe", note, None, service, save_dir)
        job.sent, job.files_in = note, audio
        job.label = args.get("speakers") is not False
        JOBS[job.id] = job
    threading.Thread(target=run_job, args=(job,), daemon=True).start()
    return job


def start_label(args: dict) -> Job | str:
    path = _paths(str(args.get("transcript_path") or ""), (".txt",), "逐字稿", 1) if args.get("transcript_path") else \
        "transcript_path 是空的：要給逐字稿（.txt）的絕對路徑"
    if isinstance(path, str):
        return path
    note = " ".join(str(args.get("note") or "").split())
    if len(note) > MAX_PROMPT:
        return f"note 太長了：最多 {MAX_PROMPT} 個字"
    with _jobs_lock:
        _count["speakers"] += 1
        job = Job(f"speakers-{_count['speakers']}", "speakers", note, None, "auto", None)
        job.sent, job.files_in = note, path
        JOBS[job.id] = job
    threading.Thread(target=run_job, args=(job,), daemon=True).start()
    return job


def _save_dir(args: dict) -> Path | None:
    if not args.get("save_dir"):
        return None
    save_dir = Path(str(args["save_dir"])).expanduser()
    return save_dir if save_dir.is_absolute() else Path.cwd() / save_dir


def _project(args: dict) -> str:
    """檔案放進哪個專案的資料夾：AI 給的，不然就是這個服務是在哪個專案開的（Claude Code、OpenCode 都在專案資料夾開它）"""
    return projects.clean(str(args["project"])) if args.get("project") else projects.detect(Path.cwd())


def start_ocr(args: dict) -> Job | str:
    raw = args.get("files")
    if isinstance(raw, str):
        raw = [raw]
    if not raw:
        return "files 是空的：要給圖片或 PDF 的絕對路徑"
    files = _paths(raw, DOC_EXT, "圖片或 PDF ", MAX_DOCS)
    if isinstance(files, str):
        return files
    note = " ".join(str(args.get("note") or "").split())
    if len(note) > MAX_PROMPT:
        return f"note 太長了：最多 {MAX_PROMPT} 個字"
    if note and note.lower().endswith(DOC_EXT):
        note += "。"  # 不然 kit ocr 會把它當成檔案
    service = str(args.get("service") or "auto")
    if service != "auto" and service not in MAKERS["ocr"]:
        return f"service 只能是 auto、{'、'.join(MAKERS['ocr'])}"
    with _jobs_lock:
        _count["ocr"] += 1
        job = Job(f"ocr-{_count['ocr']}", "ocr", note, None, service, _save_dir(args))
        job.sent, job.files_in = note, files
        JOBS[job.id] = job
    threading.Thread(target=run_job, args=(job,), daemon=True).start()
    return job


def start_speak(args: dict) -> Job | str:
    text = str(args.get("text") or "").strip()
    path = None
    if args.get("text_path"):
        found = _paths(str(args["text_path"]), (".txt", ".md"), "文字檔", 1)
        if isinstance(found, str):
            return found
        path = found[0]
    if bool(text) == bool(path):
        return "text 和 text_path 給一個：要唸的字，或文字檔的絕對路徑"
    if len(text) > MAX_SPEAK:
        return f"text 太長了：最多 {MAX_SPEAK} 個字（更長的分幾次，或存成文字檔給 text_path）"
    service = str(args.get("service") or "auto")
    if service != "auto" and service not in MAKERS["speak"]:
        return f"service 只能是 auto、{'、'.join(MAKERS['speak'])}"
    extra: list[str] = []
    for key in ("name", "voice", "style"):
        value = " ".join(str(args.get(key) or "").split())
        if value:
            extra += [f"--{key}", value]
    if args.get("speed") is not None:
        try:
            speed = int(args["speed"])
        except (TypeError, ValueError):
            speed = 0
        if not 20 <= speed <= 200:
            return "speed 是平常的幾 %：20 到 200（100＝平常）"
        extra += ["--speed", str(speed)]
    cleanup = None
    if path is None and (len(text) > SHORT_SPEAK or "\n" in text or text.startswith("-")):  # 長的字寫成暫存檔（指令列有長度限制；- 開頭會被當成選項）
        import tempfile
        fd, name = tempfile.mkstemp(prefix="ai-kit-speak-", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        cleanup = path = Path(name)
        if not args.get("name"):
            extra += ["--name", time.strftime("speak-%Y%m%d-%H%M%S")]
    with _jobs_lock:
        _count["speak"] += 1
        job = Job(f"speak-{_count['speak']}", "speak", text[:200], None, service, _save_dir(args))
        job.speak_args = [*(["--text", str(path)] if path else []), *extra, *([] if path else [text])]
        job.cleanup = cleanup
        job.project = _project(args)
        JOBS[job.id] = job
    threading.Thread(target=run_job, args=(job,), daemon=True).start()
    return job


def start_job(kind: str, args: dict) -> Job | str:
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        return "prompt 是空的：要說畫什麼"
    if len(prompt) > MAX_PROMPT:
        return f"描述太長了：最多 {MAX_PROMPT} 個字"
    shape = args.get("shape")
    if shape is not None and (shape not in SHAPES or (kind == "video" and shape == "1:1")):
        return f"shape 只能是 {'、'.join(s for s in SHAPES if kind == 'draw' or s != '1:1')}"
    service = str(args.get("service") or "auto")
    if service != "auto" and service not in MAKERS[kind]:
        return f"service 只能是 auto、{'、'.join(MAKERS[kind])}"
    count = 1
    if kind == "draw" and args.get("count") is not None:
        try:
            count = int(args["count"])
        except (TypeError, ValueError):
            count = 0
        if not 1 <= count <= MAX_COUNT:
            return f"count 要是 1 到 {MAX_COUNT}"
    images: list[Path] = []
    if kind == "draw" and args.get("reference_images"):
        images = _paths(args["reference_images"], tuple(IMAGE_TYPES) + (".heic", ".bmp"), "參考圖", 4)
        if isinstance(images, str):
            return images
    save_dir = None
    if args.get("save_dir"):
        save_dir = Path(str(args["save_dir"])).expanduser()
        if not save_dir.is_absolute():
            save_dir = Path.cwd() / save_dir
    with _jobs_lock:
        _count[kind] += 1
        job = Job(f"{kind}-{_count[kind]}", kind, prompt, shape, service, save_dir, count)
        job.files_in = images
        JOBS[job.id] = job
    job.project = _project(args)
    threading.Thread(target=run_job, args=(job,), daemon=True).start()
    return job


def job_result(job: Job, preview: bool) -> dict:
    w = WORDS[job.kind]
    took = int((job.ended or time.time()) - job.started)
    data = {"job": job.id, "status": "running", "seconds": took}
    if not job.done.is_set():
        last = job.lines[-1] if job.lines else ""
        text = (f"{w['doing']}（已經 {took} 秒{('：' + last) if last else ''}）。"
                f"接著用 check_job 查（job = {job.id}），不要重送，會多花額度。")
        return {"content": [{"type": "text", "text": text}], "structuredContent": data, "isError": False}
    notes = [f"（自動更新：{n}）" for n in job.notices]
    if job.files:
        by = "、".join(job.winners) or job.winner
        data.update(status="done", files=[str(p) for p in job.files], copies=[str(p) for p in job.copies], by=by,
                    count=job.count)
        made = min(job.made or len(job.files), job.count)
        head = w["made"] if job.count <= 1 else (f"{job.count} 張都畫好了" if made >= job.count
                                                 else f"畫好了 {made} 張（共 {job.count} 張）")
        lines = [f"{head}（{by + '，' if by else ''}用了 {took} 秒）："]
        lines += [f"- {p}" for p in job.files]
        if job.copies:
            lines.append("也複製了一份到：")
            lines += [f"- {p}" for p in job.copies]
        if job.copy_error:
            lines.append(job.copy_error)
        if job.count > 1 and made < job.count:
            data["missing"] = job.count - made
            lines.append(f"有 {job.count - made} 張沒畫出來" + (
                "：" + "；".join(f"第 {k} 張：{why}" for k, why in sorted(job.missing.items())) if job.missing else "") +
                "。要補的話再呼叫一次 draw_image（count 給沒畫出來的張數）。")
        if any(p.suffix.lower() == ".webp" for p in job.files):
            lines.append("（.webp 放不進舊版 PowerPoint 的話，要轉成 .png）")
        lines += job.after
        content = [{"type": "text", "text": "\n".join(notes + lines)}]
        if preview:
            for p in job.files[:4]:
                mime = IMAGE_TYPES.get(p.suffix.lower())
                if mime and p.stat().st_size <= 5 * 1024 * 1024:
                    content.append({"type": "image", "data": base64.b64encode(p.read_bytes()).decode("ascii"), "mimeType": mime})
        return {"content": content, "structuredContent": data, "isError": False}
    reason = {
        "none": "沒有可以用的帳號：每個帳號都沒有登入。",
        "busy": "帳號現在暫時不能用（原因看下面），不是登入過期，不要叫使用者重新登入："
                "說視窗還開著的，請使用者把那個 Chrome 視窗關掉；其他的等一兩分鐘再試一次。",
        "disabled": "每個帳號都停用了。",
        "unsupported": "這個服務不能做這件事。",
        "crash": "程式沒有跑完。",
    }.get(job.final, f"每個帳號都試過了，都沒有給{w['what']}：" + (
        "可能是額度用完了，或錄音太長、格式不支援。" if job.kind == "transcribe" else
        "可能是額度用完了，或逐字稿太短、只有一個人說話。" if job.kind == "speakers" else
        "可能是額度用完了，或圖片裡看不到字、檔案的格式不支援。" if job.kind == "ocr" else
        "可能是額度用完了。長的文章有唸好的段落會留著，再呼叫一次 speak_text（同樣的 name）只會補沒唸好的。"
        if job.kind == "speak" else
        "可能是額度用完了，或描述被拒絕（真實的人、品牌商標）。"))
    data.update(status="failed", reason=job.final or "failed")
    lines = [f"{w['fail']}：{reason}"]
    if job.lines:
        lines.append("過程：")
        lines += [f"- {x}" for x in job.lines[-12:]]
    if job.final == "crash" and job.tail:
        lines.append("最後的訊息：")
        lines += [f"  {x}" for x in job.tail[-6:]]
    lines.append("要知道每個帳號還剩多少，用 check_quota。")
    return {"content": [{"type": "text", "text": "\n".join(notes + lines)}], "structuredContent": data, "isError": True}


def wait_for(job: Job, progress) -> None:
    """最多等 WAIT 秒；有新進度、或每 10 秒，送一次 progress（有的 AI 收到進度會繼續等）"""
    if progress:
        job.on_line = progress
    deadline = time.time() + WAIT
    while not job.done.is_set() and time.time() < deadline:
        job.done.wait(min(10.0, max(0.1, deadline - time.time())))
        if progress and not job.done.is_set():
            progress(f"{WORDS[job.kind]['doing']}（已經 {int(time.time() - job.started)} 秒）")
    job.on_line = None


# ---------- 剩多少、帳號 ----------

_refresh = {"thread": None}


def quota(args: dict) -> dict:
    note = ""
    if args.get("refresh"):
        t = _refresh["thread"]
        if not t or not t.is_alive():
            t = threading.Thread(target=run_kit, args=(["status", "--json"], 900), daemon=True)
            _refresh["thread"] = t
            t.start()
        t.join(WAIT)
        if t.is_alive():
            note = "\n（還在重新讀，上面是上次記下的數字；等一下再用 check_quota 查一次，不用加 refresh）"
    _, out, err = run_kit(["status", "--cached"], timeout=60)
    text = (out.strip() or err.strip() or "讀不到") + note
    return {"content": [{"type": "text", "text": text}], "isError": not out.strip()}


def account_list() -> dict:
    _, out, err = run_kit(["accounts"], timeout=60)
    text = out.strip() or err.strip() or "讀不到"
    return {"content": [{"type": "text", "text": text}], "isError": not out.strip()}


# ---------- 協定 ----------

def call_tool(name: str, args: dict, progress) -> dict:
    if name in ("draw_image", "make_video", "transcribe_audio", "label_speakers", "ocr_document", "speak_text"):
        if name == "transcribe_audio":
            job = start_transcribe(args)
        elif name == "label_speakers":
            job = start_label(args)
        elif name == "ocr_document":
            job = start_ocr(args)
        elif name == "speak_text":
            job = start_speak(args)
        else:
            job = start_job("draw" if name == "draw_image" else "video", args)
        if isinstance(job, str):
            return {"content": [{"type": "text", "text": job}], "isError": True}
        wait_for(job, progress)
        return job_result(job, bool(args.get("preview")))
    if name == "check_job":
        job = JOBS.get(str(args.get("job") or ""))
        if not job:
            return {"content": [{"type": "text", "text": "沒有這個工作（服務重開過的話，工作編號就不見了；圖還是在懶人包的 img 資料夾）"}],
                    "isError": True}
        wait_for(job, progress)
        return job_result(job, bool(args.get("preview")))
    if name == "check_quota":
        return quota(args)
    if name == "list_accounts":
        return account_list()
    return {"content": [{"type": "text", "text": f"沒有這個工具：{name}"}], "isError": True}


def _version() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "0"


def handle(msg: dict) -> None:
    method, mid = msg.get("method"), msg.get("id")
    params = msg.get("params") or {}
    if mid is None:  # 通知：initialized、cancelled…都不用回
        return
    if method == "initialize":
        asked = params.get("protocolVersion")
        send({"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": NAME, "title": "AI 懶人包", "version": _version()},
            "instructions": INSTRUCTIONS}})
    elif method == "ping":
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        token = (params.get("_meta") or {}).get("progressToken")
        sent = {"n": 0}

        def progress(text: str) -> None:  # progress 一定要越來越大
            sent["n"] += 1
            send({"jsonrpc": "2.0", "method": "notifications/progress",
                  "params": {"progressToken": token, "progress": sent["n"], "message": text}})

        def work():
            try:
                result = call_tool(str(params.get("name")), params.get("arguments") or {}, progress if token is not None else None)
            except Exception as e:  # noqa: BLE001
                log("tools/call", type(e).__name__, e)
                result = {"content": [{"type": "text", "text": f"出錯了：{type(e).__name__}: {e}"}], "isError": True}
            send({"jsonrpc": "2.0", "id": mid, "result": result})
        threading.Thread(target=work, daemon=True).start()  # 畫圖要等很久：不要擋住其他訊息（ping）
    elif method in ("resources/list", "prompts/list"):
        send({"jsonrpc": "2.0", "id": mid, "result": {method.split("/")[0]: []}})
    else:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}})


def main() -> int:
    sys.stdout = sys.stderr  # 協定訊息走 _out（原本的 stdout）；不小心 print 的東西改到 stderr，不要弄壞協定
    stdin = sys.stdin.buffer
    for raw in stdin:
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue
        for one in msg if isinstance(msg, list) else [msg]:
            if isinstance(one, dict):
                handle(one)
    # 用戶端關掉了：還在畫的等它畫完（檔案照樣存進 img），最多等 5 分鐘
    for job in list(JOBS.values()):
        job.done.wait(300)
    return 0


if __name__ == "__main__":
    sys.exit(main())
