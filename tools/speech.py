"""唸稿（文字轉語音）共用的部分：稿子怎麼讀、怎麼分批、怎麼請服務唸、唸好的檔案怎麼對回每一句。

一句一個檔：每句有一個「名字」（檔名，不含副檔名），唸好存成 <名字>.mp3（服務給 wav、m4a 就照它的）。
稿子檔（kit speak --lines 檔案）一行一句，可以寫「名字｜要唸的字」；沒寫名字的照順序叫 001、002…
好幾句一起交給服務（一批一次要求），一批幾句用 --batch 改；好幾批會分給不同帳號同時唸（runner.make_many）。

長的文章（kit speak --text 文章.txt）：自動切成一段一段（split_text，一段最多 SEG_LIMIT 字），每一段唸成 001.mp3、002.mp3…
放在「<名字>-段落」資料夾，唸好再照順序接成一個 <名字>.mp3（join_audio，用 audio_split.py --join）。
資料夾裡留一份「稿子.txt」（跟 --lines 的格式一樣）：同一個名字再唸一次時，字沒改的段落不用重唸。
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

AUDIO_EXT = (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac", ".opus")
SEP = "｜"
DEFAULT_BATCH = 20
MAX_BATCH = 40
MAX_LINE = 500  # 一句最多幾個字（太長的服務常常唸到一半就停）

_BAD_NAME = re.compile(r'[\\/:*?"<>|｜\s]')


class SpeechError(ValueError):
    """稿子有問題。訊息就是要給使用者看的那句話"""


def check_name(name: str) -> str:
    name = name.strip()
    if not name or _BAD_NAME.search(name) or name.startswith(".") or len(name) > 80:
        raise SpeechError(f"檔名「{name}」不能用：不能空白、不能有 \\ / : * ? \" < > | 和空格，最多 80 個字")
    return name


def parse_lines(text: str) -> list[tuple[str, str]]:
    """稿子 → [(名字, 要唸的字)]。空行、# 開頭的行不算。名字重複、太長都說清楚是哪一行"""
    rows, plain = [], 0
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        if SEP in line:
            name, words = line.split(SEP, 1)
            try:
                name = check_name(name)
            except SpeechError as e:
                raise SpeechError(f"第 {no} 行：{e}") from None
        else:
            plain += 1
            name, words = None, line
        words = words.strip()
        if not words:
            raise SpeechError(f"第 {no} 行：「{SEP}」後面沒有要唸的字")
        if len(words) > MAX_LINE:
            raise SpeechError(f"第 {no} 行太長了（{len(words)} 個字，一句最多 {MAX_LINE} 個字）：拆成幾句")
        rows.append([name, words])
    width = max(3, len(str(len(rows))))
    k = 0
    for row in rows:
        if row[0] is None:
            k += 1
            row[0] = str(k).zfill(width)
    seen = set()
    for name, _ in rows:
        if name.lower() in seen:
            raise SpeechError(f"檔名「{name}」重複了：每一句的名字要不一樣")
        seen.add(name.lower())
    return [(n, w) for n, w in rows]


def chunks(lines: list[tuple[str, str]], size: int = DEFAULT_BATCH) -> list[list[tuple[str, str]]]:
    if not 1 <= size <= MAX_BATCH:
        raise SpeechError(f"一批要是 1 到 {MAX_BATCH} 句")
    return [lines[i:i + size] for i in range(0, len(lines), size)]


def pack(lines: list[tuple[str, str]], voice: str = "", style: str = "") -> str:
    """一批交給 runner（它只傳字串）：JSON"""
    return json.dumps({"lines": [list(x) for x in lines], "voice": voice, "style": style}, ensure_ascii=False)


def unpack(prompt: str) -> tuple[list[tuple[str, str]], str, str]:
    d = json.loads(prompt)
    return [(str(n), str(w)) for n, w in d["lines"]], d.get("voice") or "", d.get("style") or ""


def request_text(lines: list[tuple[str, str]], voice: str = "", style: str = "") -> str:
    """請服務唸稿的那段話（Muse 這種會自己用工具的 AI 助手看得懂）"""
    first = lines[0][0]
    parts = [f"請用語音合成（text to speech）把下面每一行唸成一個語音檔（mp3），一行一個檔，"
             f"檔名用「{SEP}」前面的名字（例如 {first}.mp3），不要影片、不要圖片。"]
    if voice:
        parts.append(f"聲音用：{voice}。")
    if style:
        parts.append(f"怎麼唸：{style}。")
    parts.append(f"每一行只唸「{SEP}」後面的字，一字不改（看起來像錯字的也照念，是故意的），"
                 "不要唸檔名、不要加開場白或結尾，標點照著停頓。")
    parts.append("有哪一行唸不出來（例如語音合成不支援那些字），就跳過那一行、其他行照做，最後說哪幾行沒唸；"
                 "不要停下來問，也不要自己改字。")
    body = "\n".join(f"{name}{SEP}{words}" for name, words in lines)
    return "\n".join(parts) + "\n\n" + body


MAX_UNZIP = 200 * 1024 * 1024  # 壓縮檔裡的語音檔加起來最多多大（解開前先看）


def unzip_audio(archive: Path, folder: Path) -> list[Path]:
    """Muse 常把一批語音檔打包成 zip：只取出裡面的語音檔（不管放在哪一層，只用檔名），放進 folder"""
    out = []
    try:
        with zipfile.ZipFile(archive) as z:
            members = [m for m in z.infolist() if not m.is_dir() and Path(m.filename).suffix.lower() in AUDIO_EXT]
            if sum(m.file_size for m in members) > MAX_UNZIP:
                return []
            for m in members:
                dest = folder / Path(m.filename.replace("\\", "/")).name
                if dest.exists() or not dest.name or dest.name.startswith("."):
                    continue
                with z.open(m) as src, open(dest, "wb") as f:
                    shutil.copyfileobj(src, f)
                out.append(dest)
    except (zipfile.BadZipFile, OSError):
        return []
    return out


def collect(files: list[Path], lines: list[tuple[str, str]], out_dir: Path) -> tuple[list[Path], list[str]]:
    """服務給的檔案對回每一句（檔名一樣的，大小寫不算），改名成 <名字><副檔名> 放進 out_dir（同名的蓋掉：重唸那一句）。
    給的是 zip 的話先解開（unzip_audio）。只有一句、也只給一個語音檔時，不管它叫什麼都算。回傳 (放好的檔案, 沒拿到的名字)"""
    work = Path(tempfile.mkdtemp(prefix=".unzip-", dir=out_dir))
    try:
        return _collect(files + [x for f in files if f.suffix.lower() == ".zip" for x in unzip_audio(f, work)],
                        lines, out_dir)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _collect(files: list[Path], lines: list[tuple[str, str]], out_dir: Path) -> tuple[list[Path], list[str]]:
    audio = [f for f in files if f.suffix.lower() in AUDIO_EXT]
    by_stem = {}
    for f in audio:
        by_stem.setdefault(f.stem.lower(), f)
    if len(lines) == 1 and len(audio) == 1 and lines[0][0].lower() not in by_stem:
        by_stem[lines[0][0].lower()] = audio[0]
    done, missing = [], []
    for name, _ in lines:
        src = by_stem.get(name.lower())
        if src is None:
            missing.append(name)
            continue
        dest = out_dir / f"{name}{src.suffix.lower()}"
        for old in (out_dir / f"{name}{ext}" for ext in AUDIO_EXT):  # 重唸：舊的（可能是別的格式）拿掉
            if old != src and old.exists():
                old.unlink()
        if src != dest:
            src.replace(dest)
        done.append(dest)
    return done, missing


def missing_in(out_dir: Path, lines: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """out_dir 裡還沒有語音檔的那幾句"""
    have = {p.stem.lower() for p in out_dir.iterdir() if p.suffix.lower() in AUDIO_EXT} if out_dir.is_dir() else set()
    return [(n, w) for n, w in lines if n.lower() not in have]


# ---------- 長的文章：自動切段、唸好接成一個檔 ----------

SEG_LIMIT = 150           # 一段最多幾個字（大約半分鐘；太長的服務常常唸到一半就停）
MERGE_BATCH = 10          # 一批幾段（比一句一句的稿子少：分給更多帳號同時唸）
GAP = 0.4                 # 接起來時，段落之間停幾秒
MANIFEST = "稿子.txt"     # 段落資料夾裡記下每一段唸的是什麼
_END = re.compile(r"([。！？!?；;…]+|\.(?=\s|$))([」』）)\"'”’]*)(\s*)")
_COMMA = re.compile(r"([，、,：:])(\s*)")
_CJK = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]")


def speakable(text: str) -> bool:
    """有要唸的字（不是只有標點、符號）"""
    return any(ch.isalnum() for ch in text)


def _cut(text: str, pattern: re.Pattern) -> list[str]:
    out, pos = [], 0
    for m in pattern.finditer(text):
        out.append(text[pos:m.end()])
        pos = m.end()
    if pos < len(text):
        out.append(text[pos:])
    return [x for x in out if x.strip()]


def _fit(sentence: str, limit: int) -> list[str]:
    """太長的句子：先照逗號切，還是太長就切在空白（英文不會切在一個字的中間），沒有空白才硬切"""
    if len(sentence) <= limit:
        return [sentence]
    out = []
    for piece in _cut(sentence, _COMMA):
        while len(piece) > limit:
            at = piece.rfind(" ", 0, limit + 1)
            at = at + 1 if at > limit // 2 else limit
            out.append(piece[:at])
            piece = piece[at:]
        out.append(piece)
    return out


def _paragraphs(text: str) -> list[str]:
    """空行分段；段落裡的換行接起來（中文直接接、英文空一格）。短短一行、沒有句號的（標題）自己一段"""
    out = []
    for block in re.split(r"\n\s*\n", (text or "").replace("\r", "")):
        cur = ""
        for raw in block.split("\n"):
            line = " ".join(raw.split())
            if not line:
                continue
            heading = len(line) <= 25 and not _END.search(line) and not _COMMA.search(line[-1:])
            if heading:
                if cur:
                    out.append(cur)
                out.append(line)
                cur = ""
                continue
            if cur and not (_CJK.match(cur[-1]) or _CJK.match(line[0])):
                cur += " "
            cur += line
        if cur:
            out.append(cur)
    return out


def split_text(text: str, limit: int = SEG_LIMIT) -> list[str]:
    """一篇文章 → 一段一段（照段落、句子切，一段最多 limit 字；短的句子併在一起）。字一個都不改，只拿掉多的空白"""
    segs = []
    for para in _paragraphs(text):
        cur = ""
        for sentence in _cut(para, _END):
            for piece in _fit(sentence, limit):
                if cur and len(cur) + len(piece) > limit:
                    segs.append(cur)
                    cur = piece
                else:
                    cur += piece
        if cur:
            segs.append(cur)
    return [x.strip() for x in segs if speakable(x)]


def read_text(path: Path) -> str:
    """讀文字檔：UTF-8（有沒有 BOM 都可以）；不是的話照這台電腦的編碼讀（台灣的 Windows 是 Big5，記事本舊的「ANSI」）"""
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        import locale
        return raw.decode(locale.getpreferredencoding(False) or "cp950", errors="replace")


def numbered(segments: list[str]) -> list[tuple[str, str]]:
    width = max(3, len(str(len(segments))))
    return [(str(k).zfill(width), s) for k, s in enumerate(segments, 1)]


def prepare_parts(folder: Path, todo: list[tuple[str, str]]) -> int:
    """段落資料夾：字改過（或多出來）的段落，舊的語音檔拿掉，再寫下這次的稿子。回傳拿掉了幾段"""
    folder.mkdir(parents=True, exist_ok=True)
    old = {}
    try:
        old = dict(parse_lines((folder / MANIFEST).read_text(encoding="utf-8-sig")))
    except (OSError, SpeechError):
        pass
    want = dict(todo)
    removed = 0
    for f in list(folder.iterdir()):
        if f.suffix.lower() in AUDIO_EXT and (f.stem not in want or old.get(f.stem) != want[f.stem]):
            f.unlink(missing_ok=True)
            removed += 1
    (folder / MANIFEST).write_text("".join(f"{n}{SEP}{w}\n" for n, w in todo), encoding="utf-8-sig")
    return removed


def audio_of(folder: Path, name: str) -> Path | None:
    for ext in AUDIO_EXT:
        if (folder / f"{name}{ext}").is_file():
            return folder / f"{name}{ext}"
    return None


JOINER = Path(__file__).with_name("audio_split.py")


def join_audio(files: list[Path], out: Path, gap: float = GAP, timeout: float = 900) -> str:
    """照順序接成一個 mp3（audio_split.py --join，用 uv run 跑：第一次要先下載 PyAV）。成功回空字串，不然回原因"""
    from updater import find_uv  # 用到才載入（updater 很大）
    uv = find_uv()
    if not uv:
        return "找不到 uv"
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    cmd = [uv, "run", "-q", str(JOINER), "--join", str(out), "--gap", str(gap), *[str(f) for f in files]]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           env=env, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return "接太久了"
    except OSError as e:
        return f"執行不了 uv（{e}）"
    lines = [line for line in (r.stdout or "").splitlines() if line.strip().startswith("{")]
    try:
        data = json.loads(lines[-1])
    except (IndexError, ValueError):
        why = (r.stderr or "").strip().splitlines()[-1:] or ["沒有回應"]
        return f"接語音檔的工具出錯了（{why[0][:200]}）"
    if data.get("error"):
        return str(data["error"])[:200]
    return "" if out.is_file() else "沒有檔案"
