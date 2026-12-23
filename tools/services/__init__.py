"""服務清單。加一個服務：在這個資料夾多一個檔案（照 base.py 的 Service 寫），再在下面 SERVICES 登記一行。
第一個是預設的服務（kit draw 用它、kit check 的結束代碼看它）。"""
from .base import Check, NotLoggedIn, NotReady, Result, Service, Unsupported
from .gemini import Gemini
from .muse import Muse
from .notebooklm import NotebookLM

SERVICES: list[Service] = [Muse(), Gemini()]
# 借用別的服務的登入、只做一件事的（不用另外登入，所以登入視窗、帳號卡片、kit check、kit status 都不列）
EXTRAS: list[Service] = [NotebookLM()]
ALL = SERVICES + EXTRAS


def transcribers(note: bool = False) -> list[Service]:
    """能轉逐字稿的服務，照該先試的順序。note：使用者有寫另外的要求 → 不看要求的排到會照做、又聽得了長錄音的後面"""
    def order(s: Service):
        late = note and not s.transcribe_note
        weak = not (s.transcribe_whole or s.transcribe_long)  # Muse：只能轉很短的，最後才用
        return weak, late, s.transcribe_rank
    return sorted((s for s in ALL if s.makes_transcript), key=order)


def labellers() -> list[Service]:
    """能標出說話的人的服務（現在只有 NotebookLM）"""
    return [s for s in ALL if s.makes_speakers]


def readers() -> list[Service]:
    """能把圖片、PDF 轉成文字（OCR）的服務，照該先試的順序（現在只有 Gemini）"""
    return [s for s in ALL if s.makes_ocr]


def speakers_tts() -> list[Service]:
    """能唸稿（文字轉語音）的服務（現在只有 Muse）"""
    return [s for s in ALL if s.makes_speech]


def logins(account: int, state: dict | None = None) -> list[tuple[str, str]]:
    """這個帳號登入的是誰：[("Google", 信箱)]（讀得到的服務才有；Muse 的網頁沒有寫是哪個帳號，所以沒有）"""
    from accounts import who_of
    out = []
    for s in SERVICES:
        who = who_of(s.key, account, state) if s.who_label else ""
        if who:
            out.append((s.who_label, who))
    return out


def get(key: str) -> Service:
    for s in ALL:
        if s.key == key:
            return s
    raise SystemExit(f"不認得的服務：{key}（可以用的：{'、'.join(s.key for s in ALL)}）")


__all__ = ["ALL", "EXTRAS", "SERVICES", "Check", "NotLoggedIn", "NotReady", "Result", "Service", "Unsupported", "get", "labellers", "logins",
           "readers", "speakers_tts", "transcribers"]
