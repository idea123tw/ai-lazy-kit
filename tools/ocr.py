"""OCR（圖片、掃描的 PDF 轉成文字）共用的部分：怎麼請服務辨識、怎麼看寫完了沒、接起來、Markdown 轉成純文字、存檔。

做法（kit ocr，kit.py 的 cmd_ocr）：
- 每張圖算一頁；PDF 一頁轉成一張圖（doc_tools.py --render：直接附 PDF 的話，Gemini 有時自己寫程式去轉，
  程式碼混進回覆裡，讀出來的字也比較不準）。照順序每 PAGES_PER_PART 頁一段，一段一次要求，
  好幾段分給不同帳號同時轉（runner.make_many，跟一次畫好幾張同一套）。
- 請它照原本的版面寫成 Markdown（標題、條列、表格），每一頁開頭寫「=== 第 N 頁 ===」，寫完最後一行寫 END；
  一次寫不完就在同一個對話請它接著寫（跟逐字稿一樣，最多 MAX_ROUNDS 次）。
- 全部接起來以後存兩份：Word（.docx，doc_tools.py 用 python-docx 做，標題、條列、表格都留著）和純文字（.txt，
  表格的欄用 Tab 隔開，貼到 Excel 會自己分欄）。存在第一個檔案旁邊（那裡不能寫就存在 img）。
"""
import json
import os
import re
import time
from pathlib import Path

END = "（文件結束）"
MAX_ROUNDS = 10            # 一段最多分幾次寫（第一次加上接著寫的次數）
LONG = 20000               # 一次回覆有這麼長（字），多半是寫到上限被切掉了（跟逐字稿一樣）
PAGES_PER_PART = 5         # 一段幾頁（Gemini 一則訊息最多附 10 個檔案；5 頁的字一次寫得完）
MAX_PAGES = 300            # 一次最多幾頁
MAX_FILES = 50             # 一次最多幾個檔案
MAX_SIZE = 100 * 1024 * 1024  # 一個檔案最多多大（Gemini 網頁版收的上限）
IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic", ".heif")
PDF = ".pdf"
KINDS = IMAGES + (PDF,)
NOT_DONE = "（這幾頁沒轉出來）"
NO_TEXT = "（這一頁沒有文字）"
UNCLEAR = "（看不清楚）"

PAGE = re.compile(r"^\s*[=＝]{2,}\s*第\s*(\d+)\s*頁\s*[=＝]{2,}\s*$")
_CITE = re.compile(r"\s*\[cite(?:_start|_end)?(?::[^\]]*)?\]")  # Gemini 有時候加的引用標記，例如 [cite: 1]
_FENCE = re.compile(r"^\s*```")
_INTRO = re.compile(r"^(好的|好|沒問題|以下是|這是|這裡是|here is|here's|sure)[^\n]{0,60}[：:]\s*$", re.I)
_CODE = re.compile(r"^\s*(```|import |from \S+ import |print\(|\[\]\s*$|Page count|Saved )")  # 它自己寫程式時留下的
_REFUSE = ("無法", "沒有看到", "看不到", "沒有附", "抱歉", "不能", "cannot", "can't", "unable", "sorry")


# ---------- 一段：交給 runner 的字串（它只傳字串） ----------

def pack(files: list[Path], first: int, last: int, name: str, note: str = "") -> str:
    return json.dumps({"files": [str(f) for f in files], "first": first, "last": last, "name": name, "note": note},
                      ensure_ascii=False)


def unpack(prompt: str) -> dict:
    d = json.loads(prompt)
    return {"files": [Path(f) for f in d["files"]], "first": int(d["first"]), "last": int(d["last"]),
            "name": str(d["name"]), "note": str(d.get("note") or "")}


def pages_text(first: int, last: int) -> str:
    return f"第 {first} 頁" if first == last else f"第 {first} 到第 {last} 頁"


def first_prompt(part: dict) -> str:
    first, last = part["first"], part["last"]
    count = len(part["files"])
    where = (f"附件是 {count} 張圖片，照順序是文件的{pages_text(first, last)}（一張一頁）。" if count > 1
             else f"附件的圖片是文件的{pages_text(first, last)}。")
    lines = [
        "請把附件圖片裡的文字完整辨識出來（OCR），照原本的版面寫成 Markdown：",
        f"- {where}直接看圖片寫，不要寫程式、不要用其他工具。",
        "- 一字不改地照抄原文（原本是什麼語言就寫什麼語言），不要翻譯、不要摘要、不要省略，也不要加開場白或自己的說明。",
        "- 標題用 #、##；條列用 - 或 1.；表格一定要寫成 Markdown 表格（| 欄 | 欄 |），欄位照原本的順序，"
        "合併的儲存格把內容寫在第一格，空的格子留空。",
        f"- 看不清楚的字寫{UNCLEAR}；照片、圖案、印章、簽名這類沒有字的東西寫成〔圖片：簡短說明〕。",
        f"- 每一頁開頭單獨一行寫「=== 第 N 頁 ===」（N 是文件的頁碼）；那一頁沒有字就寫{NO_TEXT}。",
        f"- 全部寫完時，最後一行寫「{END}」；一次寫不完沒關係，寫到哪裡停在哪裡，我會請你接著寫。",
    ]
    if part["note"].strip():
        lines.append(f"另外：{part['note'].strip()}")
    return "\n".join(lines)


def more_prompt(text_so_far: str) -> str:
    pages = [int(m.group(1)) for line in (text_so_far or "").splitlines() if (m := PAGE.match(line))]
    last = _last_line(text_so_far)[-60:]
    where = "、".join(x for x in (f"寫到第 {pages[-1]} 頁" if pages else "", f"最後一句是「{last}」" if last else "") if x)
    return (f"還沒寫完。請從上次停下的地方接著寫（{where or '上一則回覆的最後一句'}，從它的下一句開始，不要重複已經寫過的），"
            f"格式跟前面一樣，直接寫內容、不要加說明。全部寫完時，最後一行寫「{END}」。")


def _last_line(text: str) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip() and END not in line]
    return lines[-1] if lines else ""


def finished(text: str) -> bool:
    """寫完了沒：最後幾行有 END；或是沒寫 END，但回覆不長（LONG 以下：沒寫到上限）"""
    tail = [line.strip() for line in (text or "").strip().splitlines()[-3:]]
    if any(END in line for line in tail):
        return True
    t = (text or "").strip()
    return bool(t) and len(t) < LONG


_DONE_WORDS = ("已經寫完", "已經全部", "都寫完", "寫完了", "已完成", "沒有更多", "沒有其他內容", "沒有剩下", "沒有後續",
               "already", "no more", "nothing more", "nothing left", "complete")


def nothing_more(reply: str) -> bool:
    """請它接著寫，回的是「已經寫完了」這類話（沒有新的內容）。
    文件的字什麼都有可能（最後一頁可能只有一行），所以要真的說「寫完了」才算，不能只看長短"""
    t = _CITE.sub("", reply or "").replace(END, "").strip()
    if not t:
        return True
    return (len(t) < 80 and not any(PAGE.match(line) for line in t.splitlines()) and "|" not in t
            and any(w in t.lower() for w in _DONE_WORDS))


def not_a_document(reply: str) -> bool:
    """第一次回的不是辨識出來的字：很短、沒有頁碼，而且像是說看不到附件、拒絕"""
    t = _CITE.sub("", reply or "").replace(END, "").strip()
    if not t or any(PAGE.match(line) for line in t.splitlines()):
        return not t
    return len(t) < 200 and any(w in t.lower() for w in _REFUSE)


def clean(part: str) -> list[str]:
    """一次回覆 → 一行一行：拿掉 END 和它後面的客套話、包住整段的 ```、開場白、引用標記"""
    lines = [_CITE.sub("", line).rstrip() for line in (part or "").splitlines()]
    for i, line in enumerate(lines):
        if END in line:
            before = line.split(END, 1)[0].rstrip()
            lines = lines[:i] + ([before] if before.strip() else [])
            break
    first_page = next((i for i, line in enumerate(lines) if PAGE.match(line)), None)
    if first_page and any(_CODE.match(line) for line in lines[:first_page]):  # 頁碼前面是它寫的程式和執行結果
        lines = lines[first_page:]
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and _INTRO.match(lines[0].strip()):
        lines.pop(0)
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and _FENCE.match(lines[0]):  # 整段包在 ```markdown … ``` 裡
        lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and _FENCE.match(lines[-1]):
            lines.pop()
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and _FENCE.match(lines[-1]) and sum(1 for line in lines if _FENCE.match(line)) % 2:  # 落單的 ```（開頭那個跟程式一起拿掉了）
        lines.pop()
        while lines and not lines[-1].strip():
            lines.pop()
    return lines


def join(parts: list[str]) -> str:
    """一段的每次回覆接起來：接著寫常常從前一次的最後一兩行開始，重複的拿掉"""
    out: list[str] = []
    for part in parts:
        lines = clean(part)
        recent = {line.strip() for line in out[-10:] if line.strip()}
        while lines and (not lines[0].strip() or lines[0].strip() in recent):
            lines.pop(0)
        if out and lines:
            out.append("")
        out += lines
    return "\n".join(out).strip() + "\n"


def assemble(parts: list[tuple[int, int]], texts: list[str | None]) -> str:
    """每一段接成整份 Markdown；沒轉出來的段落寫「第 6 到第 10 頁沒轉出來」（每一頁都還是有頁碼）"""
    out: list[str] = []
    for (first, last), text in zip(parts, texts):
        if text and text.strip():
            body = text.strip()
            if not any(PAGE.match(line) for line in body.splitlines()):  # 它沒寫頁碼：補上這一段的第一頁
                body = f"=== 第 {first} 頁 ===\n\n{body}"
            out.append(body)
        else:
            out.append(f"=== 第 {first} 頁 ===\n\n{NOT_DONE}（{pages_text(first, last)}）")
    return "\n\n".join(out).strip() + "\n"


def missing_pages(parts: list[tuple[int, int]], texts: list[str | None]) -> list[tuple[int, int]]:
    return [p for p, t in zip(parts, texts) if not (t and t.strip())]


# ---------- Markdown → 一塊一塊（Word、純文字共用） ----------
# 只認 OCR 會用到的：頁碼、標題、條列、表格、分隔線、一般的段落（段落裡的換行留著：地址、表單常常一行一行的）。

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^(\s*)([-*+•●▪]|\d{1,3}[.)、])\s+(.*)$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_ROW = re.compile(r"^\s*\|.*\|\s*$")
_SEP_CELL = re.compile(r"^\s*:?-{2,}:?\s*$")


def _cells(line: str) -> list[str]:
    inner = line.strip()[1:-1]
    cells, cur, i = [], "", 0
    while i < len(inner):
        ch = inner[i]
        if ch == "\\" and i + 1 < len(inner) and inner[i + 1] == "|":
            cur += "|"
            i += 2
            continue
        if ch == "|":
            cells.append(cur.strip())
            cur = ""
        else:
            cur += ch
        i += 1
    cells.append(cur.strip())
    return [re.sub(r"<br\s*/?>", "\n", c, flags=re.I) for c in cells]


def blocks(md: str) -> list[dict]:
    """[{type: page／heading／item／table／rule／para, …}]"""
    out: list[dict] = []
    para: list[str] = []

    def flush():
        if para:
            out.append({"type": "para", "lines": list(para)})
            para.clear()

    lines = (md or "").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s or _FENCE.match(line):
            flush()
            i += 1
            continue
        m = PAGE.match(line)
        if m:
            flush()
            out.append({"type": "page", "page": int(m.group(1))})
            i += 1
            continue
        if _ROW.match(line):
            flush()
            rows = []
            while i < len(lines) and _ROW.match(lines[i]):
                cells = _cells(lines[i])
                if not all(_SEP_CELL.match(c) for c in cells if c.strip()) or not any(c.strip() for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                width = max(len(r) for r in rows)
                out.append({"type": "table", "rows": [r + [""] * (width - len(r)) for r in rows]})
            continue
        m = _HEADING.match(s)
        if m:
            flush()
            out.append({"type": "heading", "level": len(m.group(1)), "text": m.group(2)})
            i += 1
            continue
        if _RULE.match(line):
            flush()
            out.append({"type": "rule"})
            i += 1
            continue
        m = _ITEM.match(line)
        if m:
            flush()
            marker = m.group(2)
            numbered = marker[0].isdigit()
            out.append({"type": "item", "level": min(3, len(m.group(1).expandtabs(4)) // 2),
                        "numbered": numbered, "marker": marker if numbered else "-", "text": m.group(3)})
            i += 1
            continue
        para.append(s)
        i += 1
    flush()
    return out


_INLINE = re.compile(r"(\*\*\*|___|\*\*|__|\*|_|`)(.+?)\1")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~])")


def runs(text: str) -> list[tuple[str, bool, bool]]:
    """一行字裡的粗體、斜體：[(字, 粗體, 斜體)]。底線只有包住整個詞的才算（檔名、網址裡的 _ 不算）"""
    kept: list[str] = []  # 跳脫的字（\*）先換成記號，才不會被當成粗體、斜體的開頭

    def keep(m: re.Match) -> str:
        kept.append(m.group(1))
        return f"\x00{len(kept) - 1}\x00"

    def back(t: str) -> str:
        return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], t)

    text = _ESCAPED.sub(keep, text)
    out: list[tuple[str, bool, bool]] = []
    pos = 0
    for m in _INLINE.finditer(text):
        mark = m.group(1)
        if mark in ("_", "__", "___"):
            before = text[m.start() - 1:m.start()]
            after = text[m.end():m.end() + 1]
            if (before and before.isalnum()) or (after and after.isalnum()):
                continue
        if m.start() > pos:
            out.append((text[pos:m.start()], False, False))
        bold = mark in ("**", "__", "***", "___")
        italic = mark in ("*", "_", "***", "___")
        out.append((m.group(2), bold, italic))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], False, False))
    return [(back(t), b, i) for t, b, i in out if t]


def plain(text: str) -> str:
    return "".join(t for t, _, _ in runs(text))


def to_text(md: str) -> str:
    """純文字：頁碼寫成「──── 第 3 頁 ────」，表格一列一行、欄用 Tab 隔開（貼到 Excel 會自己分欄）"""
    out: list[str] = []

    def gap():
        if out and out[-1] != "":
            out.append("")

    for b in blocks(md):
        kind = b["type"]
        if kind == "page":
            gap()
            out.append(f"──── 第 {b['page']} 頁 ────")
            out.append("")
        elif kind == "heading":
            gap()
            out.append(plain(b["text"]))
            out.append("")
        elif kind == "item":
            prefix = "  " * b["level"] + (b["marker"] if b["numbered"] else "•")
            out.append(f"{prefix} {plain(b['text'])}")
        elif kind == "table":
            gap()
            for row in b["rows"]:
                out.append("\t".join(plain(c).replace("\n", " ") for c in row))
            out.append("")
        elif kind == "rule":
            gap()
        else:
            if out and out[-1] != "" and not out[-1].startswith("──── "):
                out.append("")
            out += [plain(line) for line in b["lines"]]
            out.append("")
    while out and out[-1] == "":
        out.pop()
    while out and out[0] == "":
        out.pop(0)
    return "\n".join(out) + "\n"


# ---------- 切 PDF、做 Word（doc_tools.py，用 uv run 跑：第一次要先下載 pypdf、python-docx） ----------

TOOL = Path(__file__).with_name("doc_tools.py")
TOOL_TIMEOUT = 600


def run_tool(args: list[str], timeout: float = TOOL_TIMEOUT) -> dict:
    """跑 doc_tools.py，回傳它最後印的那行 JSON；跑不起來回 {"error": 原因}"""
    import subprocess
    from updater import find_uv  # 用到才載入（updater 很大）
    uv = find_uv()
    if not uv:
        return {"error": "找不到 uv"}
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        r = subprocess.run([uv, "run", "-q", str(TOOL), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=env, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return {"error": "等太久了"}
    except OSError as e:
        return {"error": f"執行不了 uv（{e}）"}
    lines = [line for line in (r.stdout or "").splitlines() if line.strip().startswith("{")]
    try:
        data = json.loads(lines[-1])
    except (IndexError, ValueError):
        why = (r.stderr or "").strip().splitlines()[-1:] or ["沒有回應"]
        return {"error": f"工具出錯了（{why[0][:200]}）"}
    return data if isinstance(data, dict) else {"error": "工具回的東西看不懂"}


# ---------- 存檔 ----------

def targets(stem: str, out_dir: Path) -> tuple[Path, Path]:
    """這次要存的 Word 和純文字：同一個名字；已經有了就加 -2、-3（兩個一起換，不蓋掉別的檔案）"""
    k = 1
    while True:
        name = stem if k == 1 else f"{stem}-{k}"
        docx, txt = out_dir / f"{name}.docx", out_dir / f"{name}.txt"
        if not docx.exists() and not txt.exists():
            return docx, txt
        k += 1


def name_for(files: list[Path]) -> str:
    """存檔的名字：第一個檔案的名字（好幾個檔案時加「等 N 個」）"""
    stem = files[0].stem
    return stem if len(files) == 1 else f"{stem}等{len(files)}個"


# ---------- 最近轉好的文件（視窗的「最近轉好的」用） ----------

HOME = Path(os.environ.get("AI_KIT_HOME") or Path.home() / ".ai-image-kit")
HISTORY = HOME / "documents.json"
HISTORY_MAX = 30


def load_history() -> list[dict]:
    try:
        items = json.loads(HISTORY.read_text(encoding="utf-8")).get("items")
        return [i for i in items if isinstance(i, dict) and isinstance(i.get("txt"), str)] if isinstance(items, list) else []
    except (OSError, ValueError, AttributeError):
        return []


def remember(txt: Path, docx: Path | None, sources: list[Path], pages: int, missing: int = 0) -> None:
    """記下一份轉好的文件（只有路徑、時間、頁數、字數，沒有內容）"""
    from locks import file_lock
    try:
        chars = len(txt.read_text(encoding="utf-8-sig", errors="replace"))
    except OSError:
        chars = 0
    entry = {"txt": str(txt), "docx": str(docx) if docx else "", "sources": [str(s) for s in sources],
             "at": time.time(), "pages": pages, "missing": missing, "chars": chars}
    with file_lock(HISTORY.with_suffix(".lock"), wait=5):
        items = [i for i in load_history() if i["txt"].lower() != str(txt).lower()]
        items.insert(0, entry)
        HOME.mkdir(parents=True, exist_ok=True)
        tmp = HISTORY.with_name(HISTORY.name + ".tmp")
        tmp.write_text(json.dumps({"items": items[:HISTORY_MAX]}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, HISTORY)
