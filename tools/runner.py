"""換帳號、記錄誰用完了、印共同的訊息。服務（services/）自己只管「用第 n 個帳號做一次」。

say 是印訊息的函式：指令列用 print，視窗程式可以換成自己的（把訊息顯示在畫面上）。
step 是給程式看的進度（視窗程式用來標出正在用哪個帳號、最後是哪一種失敗）：
  step("start", n)、step("ok"／"limit"／"fail"／"skip", n)：用第 n 個帳號開始做、做的結果
  step("failed")：每個帳號都試過了；step("none")：沒有可以用的帳號；step("disabled")：每個帳號都停用了；
  step("busy")：帳號只是暫時不能用（正在忙、Chrome 沒回應、登入視窗還開著），不是沒登入；
  step("unsupported")：這個服務不能做這件事
job 是要做的事：draw（畫圖）、video（做影片）、speak（唸稿，speech.py：prompt 是包好的一批稿子）、transcribe（逐字稿，#23：files 是錄音、prompt 是另外的要求）、
speakers（標出逐字稿裡是誰說的：files 是逐字稿、prompt 是另外的說明）、ocr（圖片、PDF 轉成文字，ocr.py：prompt 是包好的一段）。
畫圖時 files 是參考圖（#24），沒有就是 None。
一次畫好幾張（make_many）時，跟某一張有關的 step 多一個 item（第幾張，從 1 算）：step("start", n, 2)；
  step("ok", n, 2, files=[檔案])：第 2 張畫好了（已經搬進 img）；
  step("gave_up", None, 2, why=原因)：第 2 張每個帳號都試過了、沒畫出來（其他張可能有畫好）
"""
import contextlib
import math
import re
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from accounts import (account_groups, accounts, disabled, display, enabled_accounts, forget_login, last_usage_try, load_state,
                      in_use, login_hint, mark_spent, mark_used, note_limit, note_login, note_usage_failed, profile, record_login,
                      removed, renumber, same_as, save_usage, update_state)
from locks import file_lock
from projects import in_img
from services import ALL, SERVICES, NotLoggedIn, NotReady, Result, Service, transcribers
from services.base import move_into
import updater

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "img"
USAGE_MAX_AGE = 24 * 3600  # 一個帳號的用量一天最多為了挑帳號讀一次（讀到、讀不到、沒登入都算讀過）
MAX_BATCH = 10  # 一次最多畫幾張（免得一不小心用掉太多額度）


def login_key(svc: Service) -> str:
    """這個服務的登入紀錄記在誰名下（NotebookLM 跟 Gemini 共用）"""
    return getattr(svc, "login_key", "") or svc.key


def refresh_usage(svc: Service, account: int) -> bool:
    """重新讀這個帳號的剩餘額度並記下來；讀不到（沒登入、服務不支援、網站改版）就算了，不影響畫圖。
    讀不到也記下時間（沒登入的記成「沒登入」），一天內不再為了挑帳號去讀它。"""
    try:
        save_usage(svc.key, account, svc.usage(account))
    except NotLoggedIn:
        record_login(svc.key, account, False)
        return False
    except Exception:  # noqa: BLE001  NotReady（視窗開著）、Unsupported、網站改版…
        note_usage_failed(svc.key, account)
        return False
    record_login(svc.key, account, True)
    return True


def refresh_stale(svc: Service, say=print) -> None:
    """有兩個以上帳號時，挑帳號要靠剩餘額度：記下的數字太舊（或沒有）就先查一次。只有一個帳號不用挑，不查。
    確定沒登入、或讀不到用量的帳號，上次試過不到一天就不再試（不然每張圖都要多等）。"""
    found = enabled_accounts()
    if len(found) < 2 or not getattr(svc, "has_usage", True):
        return
    now, state = time.time(), load_state()
    stale = [n for n in found if now - last_usage_try(svc.key, n, state) > USAGE_MAX_AGE]
    if not stale:
        return
    say(f"先看一下每個 {svc.name} 帳號還剩多少，好挑要用哪個（一天最多一次，大約 {len(stale) * 8} 秒）…")
    for n in stale:
        refresh_usage(svc, n)


def _no_step(kind: str, account: int | None = None, item: int | None = None, **extra) -> None:
    pass


# 同一個服務的同一個帳號，一次只做一件事：另一個 kit 指令、視窗、別的專案的 AI（MCP）同時要畫時排隊。
# Muse 同時收到兩句話會併成一輪回覆，圖會混在一起（#18）；chrome_login.py 的鎖只管讀登入狀態那幾秒，不夠。
# 鎖檔在帳號的專用 Chrome 身分旁邊（.ai-chrome-2.muse.lock），程式結束 Windows 會自己放開。
SETTLE_AFTER = 60  # 移除帳號多久之後，才整理編號（settle_numbers）
WAIT_OTHER = 15 * 60  # 最多等別人多久（做影片最久大約 10 分鐘）；等不到也照做，不要整個卡住


def _account_lock(svc: Service, n: int) -> Path:
    folder = profile(n)
    return folder.with_name(f"{folder.name}.{svc.key}.lock")


def busy_elsewhere(svc: Service, n: int) -> bool:
    """別的程式現在正在用這個服務的這個帳號嗎"""
    with file_lock(_account_lock(svc, n), wait=0) as got:
        return not got


@contextlib.contextmanager
def _working(svc: Service, n: int, say):
    """用這個帳號做事的這段時間鎖住它；別的程式正在用就等它做完"""
    def queued():
        say(f"{svc.label(n)} 正在做別的（另一個指令、視窗或別的專案正在用它），等它做完…")
    with file_lock(_account_lock(svc, n), wait=WAIT_OTHER, on_wait=queued):
        yield


def _free_first(svc: Service, numbers: list[int]) -> list[int]:
    """別的程式正在用的帳號排到後面（先用空著的，都不行才排隊等它）"""
    busy = [n for n in numbers if busy_elsewhere(svc, n)]
    return [n for n in numbers if n not in busy] + busy


BUSY_TEXT = ("{name} 的帳號現在暫時不能用（原因看上面），不是登入過期，不用重新登入："
             "上面說視窗還開著的，把那個 Chrome 視窗關掉；其他的等一兩分鐘再試一次就好。")


def _give_up(svc: Service, job: str, tried: bool, say, step, held: bool = False) -> None:
    """一個帳號都沒做出來：說清楚是沒有帳號、都停用了、暫時不能用、還是每個帳號都試過了。
    held：有帳號被跳過，但不是因為沒登入（這時不能叫使用者重新登入）"""
    if not tried and accounts() and not enabled_accounts():
        step("disabled")
        say("\n每個帳號都停用了：要恢復的話執行 kit accounts enable <編號>")
    elif not tried and held:
        step("busy")
        say("\n" + BUSY_TEXT.format(name=svc.name))
    elif not tried:
        step("none")
        say("\n" + svc.no_account_text())
    else:
        step("failed")
        text = {"video": "all_failed_video_text", "transcribe": "all_failed_transcript_text",
                "speakers": "all_failed_speakers_text", "speak": "all_failed_speech_text",
                "ocr": "all_failed_ocr_text"}.get(job, "all_failed_text")
        say("\n" + getattr(svc, text)())


def _unsupported(svc: Service, job: str, say, step) -> bool:
    """這個服務不能做這件事：說可以做的有哪些，回 True"""
    if job == "video" and not svc.makes_video:
        say(f"{svc.name} 不能做影片（可以做影片的：{'、'.join(s.name for s in SERVICES if s.makes_video)}）")
    elif job == "transcribe" and not svc.makes_transcript:
        say(f"{svc.name} 不能轉逐字稿（可以的：{'、'.join(s.name for s in transcribers())}）")
    elif job == "speakers" and not svc.makes_speakers:
        say(f"{svc.name} 不能標出說話的人（可以的：{'、'.join(s.name for s in ALL if s.makes_speakers)}）")
    elif job == "speak" and not svc.makes_speech:
        say(f"{svc.name} 不能唸稿（可以的：{'、'.join(s.name for s in ALL if s.makes_speech)}）")
    elif job == "ocr" and not svc.makes_ocr:
        say(f"{svc.name} 不能把圖片、PDF 轉成文字（可以的：{'、'.join(s.name for s in ALL if s.makes_ocr)}）")
    elif job == "draw" and not getattr(svc, "makes_image", True):
        say(f"{svc.name} 不能畫圖（可以畫圖的：{'、'.join(s.name for s in SERVICES)}）")
    else:
        return False
    step("unsupported")
    return True


def _do(svc: Service, job: str, n: int, prompt: str, out_dir: Path, say, files: list[Path] | None) -> Result:
    """用第 n 個帳號做一次"""
    if job == "video":
        return svc.video(n, prompt, out_dir, say)
    if job == "transcribe":
        return svc.transcribe(n, files[0], prompt, out_dir, say)
    if job == "speakers":
        return svc.speakers(n, files[0], prompt, say)
    if job == "speak":
        return svc.speak(n, prompt, out_dir, say)
    if job == "ocr":
        return svc.ocr(n, prompt, out_dir, say)
    if files:
        return svc.draw(n, prompt, out_dir, say, images=files)
    return svc.draw(n, prompt, out_dir, say)


def _again_args(svc: Service, job: str, prompts: list[str], files: list[Path] | None, out_dir: Path = IMG) -> list[str]:
    """用新版重跑同一個指令（updater.rerun）的參數"""
    if job == "transcribe":
        return [job, "--via", svc.key, str(files[0]), *[p for p in prompts[:1] if p]]
    if job == "speakers":
        return [job, str(files[0]), *[p for p in prompts[:1] if p]]
    project = ["--project", out_dir.name] if out_dir != IMG else []  # 同一個專案資料夾
    if job == "speak":  # 唸稿：每一批原封不動交回去（kit speak --packed）
        return [job, "--via", svc.key, *project, *[w for p in prompts for w in ("--packed", p)]]
    images = [w for f in files or [] for w in ("--image", str(f))]
    return [job, "--via", svc.key, *project, *images, *[w for p in prompts for w in ("--and", p)][1:]]


DONE_TEXT = {"draw": "畫好了：", "video": "影片做好了：", "transcribe": "逐字稿好了：", "speakers": "標好說話的人了：",
             "speak": "唸好了：", "ocr": "轉好了："}


def make(svc: Service, prompt: str, say=print, out_dir: Path = IMG, retry: bool = True,
         job: str = "draw", step=_no_step, files: list[Path] | None = None,
         announce: bool = True) -> tuple[int, list[Path]]:
    """照 accounts.account_order 的順序試帳號（有剩的輪流用；job="video" 是做影片），失敗就換下一個，成功就停。
    別的程式正在用的帳號先跳過，空著的都不行才排隊等它（_working）。
    回傳 (結束代碼, 新檔案)。announce=False：做好了不印「畫好了：檔案」（長錄音的一段，最後才一起說）。
    全部失敗、而且有帳號不是因為額度用完（可能是網站改版、工具要更新）：先看工具有沒有新版，換好就再做一次（retry）。
    影片的次數跟畫圖分開算：影片用完不會讓這個帳號不能畫圖（用完的紀錄記在「服務:video」）。
    逐字稿跟畫圖用同一份額度（Muse 每週、Gemini 整體的用量），算在服務本身。"""
    video = job == "video"
    if _unsupported(svc, job, say, step):
        return 1, []
    spent_key = f"{svc.key}:video" if video else svc.key
    out_dir.mkdir(parents=True, exist_ok=True)
    refresh_stale(svc, say)
    tried = failed = held = False
    first, last = account_groups(svc.key, spent_key, login_key(svc))
    for n in _free_first(svc, first) + _free_first(svc, last):
        step("start", n)
        try:
            with _working(svc, n, say):
                result = _do(svc, job, n, prompt, out_dir, say, files)
        except NotReady as e:
            if isinstance(e, NotLoggedIn):  # 記下來：下次排到最後，不再先試它
                record_login(login_key(svc), n, False)
            else:
                held = True
            say(f"{svc.label(n)}：跳過，{e}")
            step("skip", n)
            continue
        tried = True
        # 逐字稿做好了、但要提醒（寫了很多次還沒寫完）：給程式看的進度也標出來（視窗用）
        step(result.status, n, **({"incomplete": True} if job in ("transcribe", "ocr") and result.status == "ok" and result.message else {}))
        if job == "speakers" and result.status == "ok":  # 寫回同一個檔案，不用說檔名
            mark_used(svc.key, n)
            record_login(login_key(svc), n, True)
            if announce and result.message:
                say(result.message)
            return 0, result.files
        if result.status == "ok":
            mark_used(svc.key, n, spent_key)
            if login_key(svc) != svc.key:
                record_login(login_key(svc), n, True)
            if announce:
                say("\n" + DONE_TEXT.get(job, DONE_TEXT["draw"]))
                for path in result.files:
                    say(f"  {path}")
            if result.message:  # 做好了但要提醒的（例如逐字稿可能不完整）
                say(result.message)
            return 0, result.files
        if result.status == "limit":
            if getattr(svc, "has_usage", True):
                refresh_usage(svc, n)  # 讀一下真正的用量，才知道什麼時候恢復
            note_limit(spent_key, n, result.said)
            mark_spent(spent_key, n)
        elif not result.final:
            failed = True
        if result.message:
            say(result.message)
        if result.final:  # 換別的帳號也一樣
            break
    if failed and retry:
        tool = updater.after_failure(svc.key, say)
        if tool:
            say("用新版再做一次…")
            if not tool.restart:
                return make(svc, prompt, say, out_dir, retry=False, job=job, step=step, files=files, announce=announce)
            if in_img(out_dir, IMG) or job in ("transcribe", "speakers"):  # 新版的 Python 套件要重開程式才會載入：用新版重跑一次同一個指令
                before = set(out_dir.iterdir())
                code = updater.rerun(_again_args(svc, job, [prompt], files, out_dir))
                return code, sorted(set(out_dir.iterdir()) - before)
    _give_up(svc, job, tried, say, step, held)
    return 1, []


@dataclass
class Piece:
    """一次畫好幾張裡的一張"""
    index: int                                    # 第幾張（從 1 算）
    prompt: str
    files: list[Path] = field(default_factory=list)
    tried: set[int] = field(default_factory=set)  # 這張試過、沒給圖的帳號（這張不再給它畫，別張照樣可以）
    held: bool = False                            # 有帳號只是暫時不能用（不是沒登入）
    why: str = ""                                 # 沒畫出來的原因（最後一個帳號的訊息）
    tool_trouble: bool = False                    # 有帳號不是因為額度用完而失敗（可能是網站改版、工具要更新）


def _reason(message: str) -> str:
    """「Muse 帳號 2：沒有收到圖，換下一個帳號試試」→「Muse 帳號 2：沒有收到圖」（最後說沒畫出來的原因時用）"""
    return re.sub(r"，換下一個帳號.*$", "", message or "")


def make_many(svc: Service, prompts: list[str], say=print, out_dir: Path = IMG, retry: bool = True,
              job: str = "draw", step=_no_step, files: list[Path] | None = None,
              announce: bool = True) -> tuple[int, list[Path]]:
    """一次畫好幾張（kit draw --count、--and）：分給不同帳號同時畫，每個帳號一次一張，帳號不夠就排隊。
    - 挑帳號跟畫一張一樣（accounts.account_groups）：有剩的輪流；用完的、沒登入的不拿來同時畫，
      某一張在每個可以先用的帳號都沒畫出來，才拿它們試。
    - 一個帳號額度用完、沒登入、視窗開著：這次不再用它，它手上那張交給別的帳號。
    - 一個帳號沒給圖（例如描述被拒絕）：那一張換別的帳號畫，這個帳號照樣畫別張。
    - 每張畫在自己的暫存資料夾（img 裡的 .drawing-…），畫好才搬進 img：同時畫的檔案不會被算到別張去。
    回傳 (結束代碼, 新檔案)：0＝全部畫好、2＝畫好一部分、1＝一張都沒有。只有一張就跟 make 一樣。
    announce=False：做好了不列出檔案（OCR 的每一段是暫存的，最後接成一份才說）"""
    if len(prompts) == 1 or job in ("transcribe", "speakers"):
        return make(svc, prompts[0], say, out_dir, retry, job, step, files, announce=announce)
    video = job == "video"
    if _unsupported(svc, job, say, step):
        return 1, []
    spent_key = f"{svc.key}:video" if video else svc.key
    unit, made, missed = {"video": ("支", "做好了", "沒做出來"), "speak": ("批", "唸好了", "沒唸出來"),
                          "ocr": ("段", "轉好了", "沒轉出來")}.get(job, ("張", "畫好了", "沒畫出來"))
    verb = {"video": "做", "speak": "唸", "ocr": "轉"}.get(job, "畫")
    out_dir.mkdir(parents=True, exist_ok=True)
    talk = threading.Lock()  # 好幾個帳號同時在畫：一次印一行，不會混在一起

    def say_(msg: str) -> None:
        with talk:
            say(msg)

    def step_(kind: str, n: int | None = None, item: int | None = None, **extra) -> None:
        with talk:
            step(kind, n, item, **extra)

    refresh_stale(svc, say)
    pieces = [Piece(i + 1, p) for i, p in enumerate(prompts)]
    first, last = account_groups(svc.key, spent_key)
    hands = min(len(pieces), len(first) or (1 if last else 0))
    if hands:
        rounds = math.ceil(len(pieces) / hands) * {"video": 2, "speak": 5, "ocr": 2}.get(job, 1)
        say(f"一次{verb} {len(pieces)} {unit}：分給 {hands} 個帳號同時{verb}，"
            f"每個帳號一次一{unit}（大約要等 {rounds} 分鐘）…")
    tried_any = False
    quiet, svc.quiet = svc.quiet, True  # 工具的原始回覆不印（好幾個帳號同時在畫，印出來會混在一起）
    try:
        tried_any = _schedule(svc, pieces, out_dir, job, spent_key, say_, step_, files)
        failed = [p for p in pieces if not p.files]
        if failed and retry and any(p.tool_trouble for p in failed):
            tool = updater.after_failure(svc.key, say)
            if tool and not tool.restart:
                say(f"用新版再{verb}一次{missed}的…")
                for p in failed:
                    p.tried.clear()
                    p.tool_trouble = False
                _schedule(svc, failed, out_dir, job, spent_key, say_, step_, files)
            elif tool and in_img(out_dir, IMG):  # 新版的 Python 套件要重開程式才會載入：用新版重跑沒畫好的那幾張
                say(f"用新版再{verb}一次{missed}的…")
                before = set(out_dir.iterdir())
                code = updater.rerun(_again_args(svc, job, [p.prompt for p in failed], files, out_dir))
                extra = sorted(set(out_dir.iterdir()) - before)
                done = [f for p in pieces for f in p.files] + extra
                return (0 if code == 0 else 2 if done else 1), done
    finally:
        svc.quiet = quiet
    made_files = [f for p in pieces for f in p.files]
    failed = [p for p in pieces if not p.files]
    if made_files and announce:
        say(f"\n{len(pieces)} {unit}都{made}：" if not failed else
            f"\n{made} {len(pieces) - len(failed)} {unit}（共 {len(pieces)} {unit}）：")
        for path in made_files:
            say(f"  {path}")
    for p in failed:
        say(f"第 {p.index} {unit}{missed}：{p.why or '沒有帳號可以用'}")
    if not made_files:
        _give_up(svc, job, tried_any, say, step, any(p.held for p in pieces))
        return 1, []
    return (2 if failed else 0), made_files


def _schedule(svc: Service, pieces: list[Piece], out_dir: Path, job: str, spent_key: str, say, step,
              files: list[Path] | None = None) -> bool:
    """把 pieces 分給帳號畫（每個帳號一次一張），全部畫好或放棄才回來。有用到哪個帳號就回 True。
    files：每一張都附上的參考圖"""
    video = job == "video"
    unit = {"video": "支", "speak": "批", "ocr": "段"}.get(job, "張")
    noun = {"video": "影片", "speak": "語音檔", "ocr": "文字"}.get(job, "圖")
    verb = {"video": "做", "speak": "唸", "ocr": "轉"}.get(job, "畫")
    cond = threading.Condition()
    busy: set[int] = set()   # 正在畫的帳號
    dead: set[int] = set()   # 這次不再用的帳號：額度用完、沒登入、視窗開著
    waiting = list(pieces)   # 還沒畫好、也還沒放棄的（照第幾張排）
    running = 0
    tried_any = False

    def choose(piece: Piece) -> int | None:
        """這張現在交給哪個帳號：帳號編號；None＝等有帳號空下來；0＝沒有帳號可以試了（放棄這張）"""
        for group in account_groups(svc.key, spent_key):
            left = [n for n in group if n not in dead and n not in piece.tried]
            if left:  # 可以先用的帳號還有沒試過的：等它們空下來，不先拿用完的、沒登入的同時畫
                free = [n for n in left if n not in busy]
                if not free:
                    return None
                return next((n for n in free if not busy_elsewhere(svc, n)), free[0])  # 都被別的程式用著：排隊等
        return 0

    def work(piece: Piece, n: int) -> None:
        nonlocal running, tried_any
        tag, label = f"第 {piece.index} {unit}：", svc.label(n)
        outcome, result, why = "fail", None, ""
        tmp = None
        try:
            tmp = Path(tempfile.mkdtemp(prefix=".drawing-", dir=out_dir))
            step("start", n, piece.index)
            try:
                with _working(svc, n, lambda msg: say(tag + msg)):
                    result = _do(svc, job, n, piece.prompt, tmp, lambda msg: say(tag + msg), files)
            except NotReady as e:
                if isinstance(e, NotLoggedIn):
                    record_login(svc.key, n, False)
                else:
                    piece.held = True
                outcome, why = "skip", f"{label}：{e}"
                say(f"{tag}{label}：跳過，{e}")
                step("skip", n, piece.index)
            except Exception as e:  # noqa: BLE001  一張出錯不要讓其他張停下來
                result = Result("fail", message=f"{label}：出錯了（{type(e).__name__}: {e}）")
            if result is not None:
                outcome, why = result.status, _reason(result.message)
                if outcome != "ok":  # 做好的等搬進 img 再說（可能只有之前就有的檔案）
                    step(outcome, n, piece.index)
                if outcome == "limit":
                    refresh_usage(svc, n)  # 讀一下真正的用量，才知道什麼時候恢復
                    note_limit(spent_key, n, result.said)
                    mark_spent(spent_key, n)
                elif outcome == "ok":
                    mark_used(svc.key, n, spent_key)
                if result.message and (outcome != "ok" or job == "ocr"):  # OCR 轉好了但可能沒寫完：也要說
                    say(tag + result.message)
        except Exception as e:  # noqa: BLE001  暫存資料夾開不起來這類
            outcome, why = "fail", f"{label}：出錯了（{type(e).__name__}: {e}）"
        finally:
            with cond:
                busy.discard(n)
                running -= 1
                tried_any = tried_any or outcome != "skip"
                if outcome == "ok" and result is not None:
                    piece.files = move_into(result.files, out_dir)
                    if piece.files:
                        step("ok", n, piece.index, files=[str(f) for f in piece.files],
                             **({"incomplete": True} if job == "ocr" and result.message else {}))
                    else:
                        step("fail", n, piece.index)
                    if not piece.files:  # 只有之前就有的檔案：等於沒給新的圖
                        why = f"{label}：沒有收到新的{noun}"
                        say(tag + why + "，換下一個帳號試試")
                if piece.files:
                    say(f"{tag}{verb}好了（{label}）")
                else:
                    piece.why = why or piece.why
                    if outcome in ("limit", "skip"):
                        dead.add(n)
                    else:
                        piece.tried.add(n)
                        piece.tool_trouble = True
                    waiting.append(piece)
                    waiting.sort(key=lambda p: p.index)
                if tmp:  # 這張的暫存資料夾（不是這張的檔案也一起清掉）
                    shutil.rmtree(tmp, ignore_errors=True)
                cond.notify_all()

    with cond:
        while waiting or running:
            for piece in list(waiting):
                n = choose(piece)
                if n is None:
                    continue
                waiting.remove(piece)
                if n == 0:
                    step("gave_up", None, piece.index, why=piece.why or "沒有帳號可以用")
                    continue
                busy.add(n)
                running += 1
                threading.Thread(target=work, args=(piece, n), daemon=True).start()
            if waiting or running:
                cond.wait(timeout=5)
    return tried_any


def _renumber_idle(n: int, new: int) -> bool:
    """帳號 n 改叫帳號 new。有人正在用它（畫圖、讀登入、登入視窗開著）就不改，回 False"""
    import login_pending
    folder = profile(n)
    with contextlib.ExitStack() as held:
        locks = [folder.with_name(folder.name + ".lock"), *(_account_lock(s, n) for s in ALL)]
        if not all([held.enter_context(file_lock(p, wait=0)) for p in locks]) or in_use(n) or not renumber(n, new):
            return False
        login_pending.move(n, new)
    note_login("kit", new, f"從帳號 {n} 改叫帳號 {new}")
    return True


def settle_numbers() -> list[tuple[int, int]]:
    """整理帳號的編號（#2）：名字、用量、登入都跟著走。回傳改了哪些 [(原本的編號, 新的)]；現在不能改的下次再改。
    - 只剩一個帳號：它就是帳號 1。
    - 1.9.0 以前，移除了、資料夾刪不掉的編號不能再用，重新登入的四個帳號會變成 5～8：往前補到那些編號（只做一次）。
    剛移除帳號的一分鐘內先不改：同一個「移除帳號 1」如果又送了一次，不能變成移除別的帳號"""
    state = load_state()
    if time.time() - float(state.get("last_remove") or 0) < SETTLE_AFTER:
        return []
    found = accounts(state)
    moved = []
    if not state.get("numbers_ok"):
        skipped = False
        have, gone = set(found), sorted(removed(state))
        for n in found:
            new = next((k for k in gone if k < n and k not in have), None)
            if new is None:
                continue
            if not _renumber_idle(n, new):
                skipped = True
                break  # 後面的先不要補上來，帳號的順序才不會變
            have = (have - {n}) | {new}
            moved.append((n, new))
        if not skipped:
            update_state(lambda s: s.__setitem__("numbers_ok", True))
        found = sorted(have)
    if len(found) == 1 and found[0] != 1 and _renumber_idle(found[0], 1):
        moved.append((found[0], 1))
    return moved


def same_text(svc: Service, n: int) -> str:
    """重複登入時的說明（沒有重複就空字串）"""
    other = same_as(svc.key, n)
    return (f"{svc.label(n)}：跟{display(other)} 是同一個 {svc.name}（重複登入），只會用{display(other)}。"
            f"要換成另一個：kit accounts logout {n} {svc.key}，再 kit login {n}") if other else ""


def sign_out(svc: Service, n: int) -> str | None:
    """只登出第 n 個帳號的這個服務，別的登入留著。None＝登出了；"busy"＝正在用它做事；"open"＝專用 Chrome 視窗還開著；
    "failed"＝沒清乾淨（Chrome 開不起來這類）"""
    from chrome_login import LoginError, WindowOpen
    from chrome_login import sign_out as clear
    import login_pending
    shared = [s for s in ALL if s.login_key == svc.key]  # NotebookLM 用 Gemini 的登入
    with contextlib.ExitStack() as held:
        # 正在畫圖的話不能登出：做完會把換發的登入存回去，等於沒有登出
        if not all([held.enter_context(file_lock(_account_lock(s, n), wait=3)) for s in (svc, *shared)]):
            return "busy"
        try:
            if svc.key == "muse":
                login_pending.drop(n)  # 還沒存回去的新登入也不要了
            clear(n, svc.login_sites, svc.login_origins)
        except WindowOpen:
            return "open"
        except (LoginError, OSError):
            return "failed"
        forget_login(n, svc.key, tuple(s.key for s in shared))
        note_login(svc.key, n, "使用者登出了")
    return None


def check(svc: Service, say=print) -> int:
    """每個帳號一行：登入成功／沒有登入／沒有成功。有一個能用就回 0"""
    found = accounts()
    if not found:
        say(f"{svc.name}：沒有登入（{login_hint()}）")
        return 1
    off = disabled()
    ok = 0
    for n in found:
        if n in off:
            say(f"{svc.label(n)}：已停用，跳過（要恢復：kit accounts enable {n}）")
            continue
        c = svc.check(n, say)
        if c.status != "fail":
            record_login(svc.key, n, c.status == "ok")
        if c.status == "ok":
            ok += 1
            say(f"{svc.label(n)}：登入成功")
            if same_text(svc, n):
                say(f"  {same_text(svc, n)}")
        elif c.status == "no_login":
            say(f"{svc.label(n)}：沒有登入（{c.detail}）")
        else:
            say(f"{svc.label(n)}：沒有成功（{c.detail}）")
    return 0 if ok else 1
