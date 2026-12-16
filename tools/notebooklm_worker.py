# /// script
# requires-python = ">=3.10"
# dependencies = ["notebooklm-py>=0.8.7,<0.9"]
# ///
"""把一個錄音丟進 NotebookLM，拿回它轉好的文字（透過開源的 notebooklm-py，非 Google 官方）。

NotebookLM 匯入錄音時，會先把整個錄音轉成文字存起來（Google 的說明這樣寫）。這裡只拿那份文字，不跟它聊天：
不會被摘要、也不會自己編結尾。2026-12 實測：2 小時 11 分、63 MB 的會議整個丟一次，大約 3 分鐘轉好，從頭到尾都有。
它不分說話的人、沒有時間、同音字會寫錯。

這支不靠 Windows、Chrome、懶人包的其他程式（之後可以放到 NAS 這類沒有畫面的機器上跑）：登入狀態從 stdin 給，不寫進檔案。
懶人包裡由 services/notebooklm.py 呼叫（uv run 會自己準備 notebooklm-py，不跟其他套件混在一起）。

用法：uv run -q tools/notebooklm_worker.py 錄音檔 輸出的文字檔   （stdin：Playwright storage state 的 JSON）
進度一行一個 JSON：{"version": 版本}、{"upload": 0～100}、{"stage": "listening"}、最後 {"ok": true, "chars": 字數}
或 {"error": 種類, "detail": 說明}。種類：login（沒登入）、limit（額度用完）、too_big、rejected（轉不了這個錄音）、timeout、tool（其他）
"""
import asyncio
import datetime
import json
import os
import re
import sys
import time
from pathlib import Path

TITLE = "AI 懶人包轉逐字稿用（可以刪除）"  # 暫時的筆記本；轉完就刪掉
LEFTOVER = 3 * 3600    # 上次中途被關掉、沒刪到的筆記本：超過這麼久才刪（別台機器可能正在用同一個帳號）
MAX_WAIT = 40 * 60     # 上傳後最多等它轉多久
ERROR_GRACE = 90       # 轉錄音的途中 NotebookLM 偶爾會短暫回報「失敗」：連續這麼久才當真
POLL = 4

# 中日文的字和標點（不含韓文：韓文的空格要留著）
_CJK = r"\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef"
_GAP = re.compile(rf"(?<=[{_CJK}]) | (?=[{_CJK}])")
_STOP = "。？！?!."


def emit(**event) -> None:
    print(json.dumps(event), flush=True)


def tidy(raw: str) -> str:
    """NotebookLM 給的文字每個中文字中間都有空格、整份只有一行，一句和一句中間是兩個以上的空格：
    拿掉中文字中間的空格，一句說完（有句號、問號）就換行。不改字。"""
    lines, now = [], ""
    for piece in re.split(r"\s{2,}|\n", raw or ""):
        piece = _GAP.sub("", piece.strip())
        if not piece:
            continue
        now = f"{now} {piece}" if now else piece
        if now[-1] in _STOP:
            lines.append(now)
            now = ""
    if now:
        lines.append(now)
    return "\n".join(lines)


async def clean_leftovers(client) -> None:
    now = datetime.datetime.now(datetime.timezone.utc)
    for nb in await client.notebooks.list():
        made = nb.created_at
        if nb.title == TITLE and nb.is_owner and made:
            made = made if made.tzinfo else made.replace(tzinfo=datetime.timezone.utc)
            if (now - made).total_seconds() > LEFTOVER:
                await client.notebooks.delete(nb.id)


async def wait_ready(client, notebook: str, source: str) -> str:
    """等它轉好。回傳 ""＝好了、"rejected"＝轉不了、"timeout"＝等太久"""
    from notebooklm import NetworkError, SourceStatus
    deadline, bad_since = time.monotonic() + MAX_WAIT, None
    while time.monotonic() < deadline:
        try:
            src = await client.sources.get_or_none(notebook, source)
        except NetworkError:  # 網路斷一下：等一下再看
            await asyncio.sleep(POLL * 2)
            continue
        status = src.status if src else None
        if status == SourceStatus.READY:
            return ""
        if status == SourceStatus.ERROR:
            bad_since = bad_since or time.monotonic()
            if time.monotonic() - bad_since > ERROR_GRACE:
                return "rejected"
        else:
            bad_since = None
        await asyncio.sleep(POLL)
    return "timeout"


async def run(audio: Path, out: Path) -> dict:
    from notebooklm import NotebookLMClient
    async with NotebookLMClient.from_storage() as client:
        try:
            await clean_leftovers(client)
        except Exception:  # noqa: BLE001  清不掉不影響這次
            pass
        notebook = await client.notebooks.create(TITLE)
        try:
            shown = [-100]

            def progress(sent: int, total: int) -> None:
                percent = int(100 * sent / total) if total else 100
                if percent >= shown[0] + 10:
                    shown[0] = percent
                    emit(upload=percent)

            source = await client.sources.add_file(notebook.id, audio, on_progress=progress)
            emit(stage="listening")
            problem = await wait_ready(client, notebook.id, source.id)
            if problem:
                return {"error": problem, "detail": ""}
            text = tidy((await client.sources.get_fulltext(notebook.id, source.id)).content)
            if not text:
                return {"error": "rejected", "detail": "empty"}
            out.write_text(text + "\n", encoding="utf-8")
            return {"ok": True, "chars": len(text)}
        finally:
            try:
                await client.notebooks.delete(notebook.id)
            except Exception:  # noqa: BLE001  下次 clean_leftovers 再刪
                pass


def explain(e: BaseException) -> dict:
    """例外 → 種類。detail 只放例外的名字和前面一小段（不放登入資料）"""
    import notebooklm as n
    kind = "tool"
    if isinstance(e, (n.RateLimitError, n.NotebookLimitError)):
        kind = "limit"
    elif isinstance(e, (n.AuthError, n.AuthExtractionError)) or (isinstance(e, ValueError) and "login" in str(e).lower()):
        kind = "login"
    elif isinstance(e, n.NetworkError):
        kind = "network"
    return {"error": kind, "detail": f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}"}


def main() -> int:
    audio, out = Path(sys.argv[1]), Path(sys.argv[2])
    os.environ["NOTEBOOKLM_AUTH_JSON"] = sys.stdin.read()  # 只放在這個程式的記憶體裡
    import importlib.metadata
    emit(version=importlib.metadata.version("notebooklm-py"))
    try:
        result = asyncio.run(run(audio, out))
    except Exception as e:  # noqa: BLE001  種類交給呼叫的人處理
        result = explain(e)
    emit(**result)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
