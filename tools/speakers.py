"""逐字稿裡「誰說的」（#1）：讀、標、改名字。只處理文字，不連網路；猜是誰說的在 notebooklm_worker.py。

逐字稿有兩種：
- NotebookLM 轉的：一句一行，沒有說話的人。先切成短句編號（pieces），請 NotebookLM 一句一句猜是誰說的，再寫回來（write_plain）。
- Gemini 轉的：有「說話者 1：」，但長錄音是一段一段編號的，不同段的「說話者 1」不一定是同一個人。
  Gemini 是聽聲音分的，比看文字猜的準，所以不重分，只把每一段的每個說話者對到整場的同一個人（groups、write_groups）。

標好的樣子都是「名字：說的話」。原本的字一個都不改，只在前面加名字；同一個人連續說的接在同一行，太長就換行再寫一次名字
（每一行都看得出是誰說的；說錯人時可以只改那一行）。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

UNKNOWN = "不確定"          # 它沒說是誰的
NAME_MAX = 20
LINE_MAX = 160              # 同一個人連續說的，接到大約這麼長就換行
NOTE_PLAIN = "（說話的人是 NotebookLM 看文字猜的，名字也是，可能會標錯）"
NOTE_GROUPS = "（每一段的說話的人是 NotebookLM 看文字對起來的，名字是猜的，可能會標錯）"
SUFFIX = "-說話的人"        # 另外存的檔名：會議-說話的人.txt

_CJK = r"　-ヿ㐀-䶿一-鿿豈-﫿＀-￯"
_PIECE = re.compile(rf"(?<=[{_CJK}]) +| +(?=[{_CJK}])")  # notebooklm_worker.tidy 把幾個短句接成一行時，中間留一個空格
_DIVIDER = re.compile(r"^─+\s*.+?\s*─+$")
_ASIDE = re.compile(r"^（[^（）]*）$")                     # 整行都在括號裡：說明、「（這一段沒轉出來）」，不是誰說的話
# 「[00:12:34] 說話者 1：」「王經理：」「John Smith：」（名字中間有空格的，只認全形冒號）。畫面上的 app.js 也有一份，要一起改
_LABEL = re.compile(r"^((?:\[[\d:]+\]\s*)?)([^\s：:\[\]（）]{1,20}(?:\s\d{1,2})?(?=[：:])|[^：:\[\]（）]{1,24}(?=：))[：:]\s*(.*)$")


@dataclass
class Line:
    kind: str          # blank／divider（分隔線）／aside（括號裡的說明）／speech
    raw: str
    part: int          # 第幾段（分隔線隔開的；沒有分隔線就都是 0）
    stamp: str = ""    # 「[00:12:34] 」
    who: str = ""
    text: str = ""


def parse(text: str) -> list[Line]:
    """一行一個 Line（行號跟 text.split("\\n") 一樣，畫面用行號指定要改哪一行）"""
    out, part = [], 0
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            out.append(Line("blank", raw, part))
        elif _DIVIDER.match(line):
            part += 1
            out.append(Line("divider", raw, part))
        elif _ASIDE.match(line):
            out.append(Line("aside", raw, part))
        else:
            m = _LABEL.match(line)
            out.append(Line("speech", raw, part, m[1], m[2].strip(), m[3]) if m else Line("speech", raw, part, text=line))
    said = [line for line in out if line.kind == "speech"]
    if sum(bool(line.who) for line in said) < max(1, len(said) * 0.3):  # 只有幾行剛好有冒號：這份沒有標說話的人
        for line in said:
            line.stamp, line.who, line.text = "", "", line.raw.strip()
    return out


def labelled(lines: list[Line]) -> bool:
    return any(line.who for line in lines)


def parts_of(lines: list[Line]) -> int:
    """有說話的人的段落有幾段（1＝整份的「說話者 1」都是同一個人）"""
    return len({line.part for line in lines if line.who})


def people(lines: list[Line]) -> list[dict]:
    """有哪些人：[{"name", "lines"（幾行）, "chars"（說了幾個字）}]，說最多的先"""
    found: dict[str, dict] = {}
    for line in lines:
        if line.who:
            p = found.setdefault(line.who, {"name": line.who, "lines": 0, "chars": 0})
            p["lines"] += 1
            p["chars"] += len(line.text)
    return sorted(found.values(), key=lambda p: -p["chars"])


# ---------- 請 NotebookLM 猜之前：切成短句、編號 ----------

def pieces(lines: list[Line]) -> list[list]:
    """沒有標說話的人的逐字稿切成短句：[第幾行, 這一句]（一行裡常常有兩個人：「是這個嗎， 對，沒錯。」）"""
    return [[i, p] for i, line in enumerate(lines) if line.kind == "speech" for p in _PIECE.split(line.text) if p]


def groups(lines: list[Line]) -> list[tuple[int, str]]:
    """每一段的每個說話者：[(第幾段, "說話者 1")]，照出現的順序"""
    return list(dict.fromkeys((line.part, line.who) for line in lines if line.who))


# ---------- 寫回來 ----------

def clean_name(name: str) -> str:
    """名字裡不能有冒號、括號、換行（會認不出哪裡是名字）；太長就切掉"""
    return re.sub(r"\s+", " ", re.sub(r"[：:\[\]（）()\r\n\t─]", " ", name or "")).strip()[:NAME_MAX].strip()


def final_names(who: list[str | None], names: dict[str, str]) -> dict[str, str]:
    """代號 → 寫進逐字稿的名字：有猜到名字就用，沒有就照出現的順序叫「說話者 1」「說話者 2」"""
    out: dict[str, str] = {}
    for code in who:
        if code and code not in out:
            out[code] = clean_name(names.get(code, "")) or f"說話者 {sum(v.startswith('說話者 ') for v in out.values()) + 1}"
    return out


def write_plain(lines: list[Line], who: list[str | None], names: dict[str, str]) -> str:
    """who[i]：pieces(lines) 的第 i 句是誰說的（代號；None＝不知道）"""
    titles = final_names(who, names)
    out, now, text, last = [], None, "", None

    def flush() -> None:
        nonlocal text
        if text:
            out.append(f"{now}：{text}")
        text = ""

    by_line: dict[int, list[tuple[str, str]]] = {}
    for (i, piece), code in zip(pieces(lines), who):
        by_line.setdefault(i, []).append((titles.get(code or "", UNKNOWN), piece))
    for i, line in enumerate(lines):
        if line.kind != "speech":
            if line.kind != "blank":
                flush()
                out.append(line.raw.strip())
                now = None
            continue
        for name, piece in by_line.get(i, []):
            if name != now or len(text) > LINE_MAX and last != i:
                flush()
                now = name
            # 同一行裡的短句中間本來就有一個空格；不同行的，句號後面直接接
            text += (" " if text and last == i or text and text[-1] not in "。？！" else "") + piece
            last = i
    flush()
    return "\n".join([NOTE_PLAIN, "", *out]) + "\n"


def write_groups(lines: list[Line], who: list[str | None], names: dict[str, str]) -> str:
    """who[i]：groups(lines) 的第 i 個是誰（None：對不出來，留原本的「說話者 1」）"""
    titles = final_names(who, names)
    to = {g: titles[code] for g, code in zip(groups(lines), who) if code in titles}
    body = [compose(line, to[line.part, line.who]) if (line.part, line.who) in to else line.raw for line in lines
            if line.raw.strip() not in (NOTE_PLAIN, NOTE_GROUPS)]
    return "\n".join([NOTE_GROUPS, "", *body]).rstrip() + "\n"


def compose(line: Line, name: str) -> str:
    return f"{line.stamp}{name}：{line.text}"


def strip_labels(lines: list[Line]) -> list[Line]:
    """拿掉標好的名字（要重新猜的時候）"""
    out = []
    for line in lines:
        if line.kind == "aside" and line.raw.strip() in (NOTE_PLAIN, NOTE_GROUPS):
            continue
        out.append(Line("speech", line.text, line.part, text=line.text) if line.who else line)
    return out


# ---------- 改名字、改錯字（視窗、kit speakers --rename） ----------

def rename(text: str, old: str, new: str, scope: str = "all", at: int | None = None) -> tuple[str, int]:
    """把 old 改成 new，回傳 (新的逐字稿, 改了幾行)。改成已經有的名字＝合在一起。
    scope：all 整份、part 這一段（第 at 行在的那段）、line 只有第 at 行。第 at 行現在不是 old 說的就不改（畫面上的是舊的）"""
    lines, name = parse(text), clean_name(new)
    if not name or scope not in ("all", "part", "line"):
        return text, 0
    if scope != "all" and not (isinstance(at, int) and 0 <= at < len(lines) and lines[at].who == old):
        return text, 0
    count = 0
    for i, line in enumerate(lines):
        if line.who == old and (scope == "all" or scope == "part" and line.part == lines[at].part or i == at):
            line.raw = compose(line, name)
            count += 1
    return "\n".join(line.raw for line in lines), count


def replace(text: str, find: str, to: str) -> tuple[str, int]:
    """把整份裡的 find 換成 to（同音字寫錯的：「信意經理」→「信義經理」），回傳 (新的, 換了幾個地方)"""
    if not find or find == to or "\n" in find or "\n" in to:
        return text, 0
    return text.replace(find, to), text.count(find)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="strict")


def write(path: Path, text: str) -> None:
    """寫回同一個檔案（先寫旁邊的暫存檔再換過去，寫到一半斷電也不會壞掉）"""
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8-sig")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
