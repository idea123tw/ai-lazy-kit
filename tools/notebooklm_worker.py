# /// script
# requires-python = ">=3.10"
# dependencies = ["notebooklm-py>=0.8.7,<0.9"]
# ///
"""把一個錄音丟進 NotebookLM，拿回它轉好的文字（透過開源的 notebooklm-py，非 Google 官方）。

NotebookLM 匯入錄音時，會先把整個錄音轉成文字存起來（Google 的說明這樣寫）。這裡只拿那份文字，不跟它聊天：
不會被摘要、也不會自己編結尾。2026-12 實測：2 小時 11 分、63 MB 的會議整個丟一次，大約 3 分鐘轉好，從頭到尾都有。
它不分說話的人、沒有時間、同音字會寫錯。

說話的人另外猜（--speakers）：把逐字稿切成短句編號、當成文字來源放進去，先請它列出有哪些人（名字、特徵），再每 STEP 句問一次是誰說的。
它是看文字猜的，不是聽聲音。實測 2 小時 11 分的會議（1,700 多句）大約 5 分鐘，每一句都有標、從頭到尾同一組人。

這支不靠 Windows、Chrome、懶人包的其他程式（之後可以放到 NAS 這類沒有畫面的機器上跑）：登入狀態從 stdin 給，不寫進檔案。
懶人包裡由 services/notebooklm.py 呼叫（uv run 會自己準備 notebooklm-py，不跟其他套件混在一起）。

用法：uv run -q tools/notebooklm_worker.py 錄音檔 輸出的文字檔   （stdin：Playwright storage state 的 JSON）
      uv run -q tools/notebooklm_worker.py --speakers 工作檔   （工作檔的格式見 label；做到一半的也寫回同一個檔，換帳號可以接著做）
進度一行一個 JSON：{"version": 版本}、{"upload": 0～100}、{"stage": "listening"}、{"people": 幾個人}、{"asked": 問到第幾次, "of": 共幾次}、
最後 {"ok": true, "chars": 字數}（--speakers 是 {"ok": true, "labelled": 有標的句數}）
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

STEP = 250             # 一次問幾句是誰說的
GROUP_STEP = 60        # 一次問幾個「第幾段的說話者幾」是誰
CHAT_RETRY = (5, 20)   # 問的時候網路斷掉、它沒回：等幾秒再問
GOOD = 0.9             # 一次問的至少要有這麼多有標，不然漏掉的再問一次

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


# ---------- 猜每一句是誰說的 ----------

_MARK = re.compile(r"\s*\[\d+(?:\s*[,，-]\s*\d+)*\]")   # 它在句子後面加的引用標記 [1]、[2, 3]
_ROSTER = re.compile(r"^\W*([A-Z])\s*[|｜]\s*([^|｜]*)(?:[|｜]\s*(.*))?$")
_RANGE = re.compile(r"(\d+)\s*】?\s*(?:[-–—~～至到]\s*【?\s*(\d+)\s*】?)?\s*[:：]\s*(?:講者|說話者)?\s*\**([A-Z])\b")
_NO_NAME = ("", "?", "？", "無", "未知", "不明", "不確定", "不知道", "沒有", "未提及", "none", "unknown", "n/a")


def roster_prompt(names: str, grouped: bool) -> str:
    """names：使用者另外的說明（「說話的是王經理和陳小姐」），沒有就是空的"""
    lines = ["這是一場對話的逐字稿，每一句前面有編號。"]
    if grouped:
        lines.append("句子前面的【數字】是聽聲音分出來的說話的人，但錄音是切成一段一段分的：同一個【數字】一定是同一個人，"
                     "不同的【數字】也可能是同一個人。")
    lines.append("請依照對話的內容，推測總共有幾位主要的說話者（只算真的有說話的人，不算被提到的人；分不出來的不要硬分）。")
    if names.strip():
        lines.append(f"使用者另外說明（可能有說話的人是誰）：{names.strip()}\n說明裡有提到的人，名字照說明寫；對話裡還有別人才另外加。")
    lines += ["每一位一行，格式是「代號|名字|特徵」，代號依序用 A、B、C…；",
              "名字寫別人怎麼叫他（例如 A|王經理|客戶的主管，一直在問報表），對話裡看不出名字就寫 ?，例如 B|?|負責示範系統操作的工程師；",
              "特徵要寫得出怎麼分辨他（角色、公司、常說的話、負責什麼）。",
              "只輸出這幾行，不要寫其他說明。可以推測，不用跟我確認。"]
    return "\n".join(lines)


def ask_prompt(roster: dict, spans: list[tuple[int, int]], grouped: bool) -> str:
    people = "\n".join(f"{code}|{p.get('name') or '?'}|{p.get('about') or ''}" for code, p in roster.items())
    where = "、".join(f"{a} 到 {b}" if a != b else f"{a}" for a, b in spans)
    a = spans[0][0]
    if grouped:
        return (f"說話的人有：\n{people}\n\n請推測【數字】{where} 各是上面的哪一位。同一段錄音裡不同的【數字】多半是不同的人。\n"
                f"只輸出結果，一個【數字】一行，格式是「數字:代號」，例如「{a}:A」。每一個都要有，不要寫其他說明。")
    return (f"說話的人有：\n{people}\n\n請依照前後文推測第 {where} 句各是誰說的（注意一問一答、換人說話的地方）。連續同一個人的合成一個範圍。\n"
            f"只輸出結果，一行一個，格式是「起始編號-結束編號:代號」，例如「{a}-{a + 2}:A」。每一句都要有，不能跳號，不要寫其他說明。")


def parse_roster(answer: str) -> dict:
    """{"A": {"name": 名字（看不出來是空的）, "about": 特徵}}"""
    out = {}
    for line in _MARK.sub("", answer or "").splitlines():
        m = _ROSTER.match(line.strip().replace("**", ""))
        if m and m[1] not in out:
            name = re.sub(r"[（(].*?[）)]", "", m[2]).strip()
            out[m[1]] = {"name": "" if name.lower() in _NO_NAME else name, "about": (m[3] or "").strip(" |｜")[:120]}
    return out


def parse_ranges(answer: str, codes, total: int) -> dict[int, str]:
    """「12-15:A」→ {12: "A", …}（從 1 算；不認得的代號、超出範圍的不要）"""
    out = {}
    for m in _RANGE.finditer(_MARK.sub("", answer or "")):
        a, b = int(m[1]), int(m[2] or m[1])
        if m[3] in codes and 1 <= a <= b <= total:
            out.update(dict.fromkeys(range(a, b + 1), m[3]))
    return out


def spans_of(numbers: list[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for k in numbers:
        if out and out[-1][1] == k - 1:
            out[-1] = (out[-1][0], k)
        else:
            out.append((k, k))
    return out


async def ask(client, notebook: str, question: str, source: str) -> str:
    """問一句。網路斷掉、它沒回答：等一下再問；額度用完、沒登入照樣丟出去"""
    import notebooklm as n
    for wait in (*CHAT_RETRY, None):
        try:
            answer = (await client.chat.ask(notebook, question, source_ids=[source])).answer
            if answer.strip() or wait is None:
                return answer
        except (n.RateLimitError, n.AuthError, n.AuthExtractionError):
            raise
        except (n.NetworkError, n.ServerError, n.ChatError, n.RPCTimeoutError):
            if wait is None:
                raise
        await asyncio.sleep(wait)
    return ""


async def label(job: Path) -> dict:
    """工作檔（JSON）：{"lines": [每一句], "groups": [每一句是第幾個【數字】]（沒有就是一句一句猜）, "names": 已經知道的人}。
    結果寫回同一個檔：{"roster": {"A": {"name", "about"}}, "who": [代號或 null]}（有 groups 的話，who 是每個【數字】的）"""
    from notebooklm import NotebookLMClient
    data = json.loads(job.read_text(encoding="utf-8"))
    lines, tags = data["lines"], data.get("groups")
    total = max(tags) if tags else len(lines)
    who: list = data.get("who") or [None] * total
    roster: dict = data.get("roster") or {}

    def keep() -> None:
        job.write_text(json.dumps({**data, "roster": roster, "who": who}, ensure_ascii=False), encoding="utf-8")

    async with NotebookLMClient.from_storage() as client:
        try:
            await clean_leftovers(client)
        except Exception:  # noqa: BLE001
            pass
        notebook = await client.notebooks.create(TITLE)
        try:
            text = "\n".join(f"{i}. {f'【{tags[i - 1]}】' if tags else ''}{line}" for i, line in enumerate(lines, 1))
            source = await client.sources.add_text(notebook.id, "逐字稿", text)
            problem = await wait_ready(client, notebook.id, source.id)
            if problem:
                return {"error": problem, "detail": "text"}
            if not roster:
                for _ in range(2):
                    roster = parse_roster(await ask(client, notebook.id, roster_prompt(data.get("names") or "", bool(tags)), source.id))
                    if roster:
                        break
                if not roster:
                    return {"error": "unclear", "detail": "roster"}
                keep()
            emit(people=len(roster))
            step = GROUP_STEP if tags else STEP
            chunks = [range(a, min(a + step, total + 1)) for a in range(1, total + 1, step)]
            for k, chunk in enumerate(chunks, 1):
                for _ in range(2):  # 漏掉的再問一次
                    left = [i for i in chunk if not who[i - 1]]
                    if not left or len(left) <= len(chunk) * (1 - GOOD) and _:
                        break
                    answer = await ask(client, notebook.id, ask_prompt(roster, spans_of(left), bool(tags)), source.id)
                    for i, code in parse_ranges(answer, roster, total).items():
                        if i in chunk and not who[i - 1]:
                            who[i - 1] = code
                keep()
                emit(asked=k, of=len(chunks))
            done = sum(bool(w) for w in who)
            if done < total * 0.5:
                return {"error": "unclear", "detail": f"{done}/{total}"}
            return {"ok": True, "labelled": done}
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
    speakers = sys.argv[1] == "--speakers"
    os.environ["NOTEBOOKLM_AUTH_JSON"] = sys.stdin.read()  # 只放在這個程式的記憶體裡
    import importlib.metadata
    emit(version=importlib.metadata.version("notebooklm-py"))
    try:
        result = asyncio.run(label(Path(sys.argv[2])) if speakers else run(Path(sys.argv[1]), Path(sys.argv[2])))
    except Exception as e:  # noqa: BLE001  種類交給呼叫的人處理
        result = explain(e)
    emit(**result)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
