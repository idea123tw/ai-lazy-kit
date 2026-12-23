"""別的專案叫懶人包畫的圖，放進 img/<專案名稱>/（#10）；也準備一段給別的專案貼的使用說明（kit howto）。

專案名稱照這個順序決定：指令寫的 --project、kit.ps1 記下的「從哪個資料夾執行」（AI_KIT_FROM）。
從懶人包自己的資料夾執行、視窗裡畫的、看不出是哪個專案（桌面、使用者資料夾、磁碟最外層、暫存資料夾）：照舊放在 img/。
"""
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "img"
PARTS = "-段落"  # 唸稿放每一段語音檔的資料夾（kit speak --text），不是專案
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)$", re.I)


def clean(name: str) -> str:
    """可以當資料夾名稱的專案名稱；不能用的字換成 -，整個不能用就空字串"""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", str(name or "")).strip(" .-")[:60].strip(" .-")
    if name.endswith(PARTS):
        name = name[:-len(PARTS)]
    return f"{name}-1" if _RESERVED.match(name) else name


def detect(folder: str | os.PathLike | None) -> str:
    """這個資料夾是哪個專案：往上找到 .git 的那一層（沒有就是它自己）的名稱。看不出來是空字串"""
    if not folder:
        return ""
    try:
        here = Path(folder).resolve()
        if not here.is_dir():
            return ""
        top = next((p for p in (here, *here.parents) if (p / ".git").exists()), here)
        home, temp = Path.home().resolve(), Path(tempfile.gettempdir()).resolve()
    except OSError:
        return ""
    windows = Path(os.environ.get("SystemRoot") or r"C:\Windows")
    if top in (ROOT, home, home.parent, Path(top.anchor)) or ROOT in here.parents or here == ROOT:
        return ""
    if top.parent == home and top.name.lower() in ("desktop", "documents", "downloads", "onedrive"):
        return ""
    if any(base == p for base in (temp, windows) for p in (top, *top.parents)):
        return ""
    return clean(top.name)


def folder(name: str = "", img: Path = IMG) -> Path:
    """這個專案的圖放哪裡；沒有專案就是 img/"""
    name = clean(name)
    return img / name if name else img


def in_img(path: Path, img: Path = IMG) -> bool:
    """是不是 img/ 或 img/<專案>/"""
    return path == img or path.parent == img


def take(args: list[str], default_from: str | None = None) -> tuple[str, list[str]]:
    """拿出 --project 名稱。回傳 (專案名稱, 其他參數)；沒寫就看是從哪個資料夾執行的"""
    name, rest, i = None, [], 0
    while i < len(args):
        if args[i] == "--project" and i + 1 < len(args):
            name, i = args[i + 1], i + 2
        elif args[i].startswith("--project="):
            name, i = args[i].split("=", 1)[1], i + 1
        else:
            rest.append(args[i])
            i += 1
    return (detect(default_from) if name is None else clean(name)), rest


def walk(kinds, img: Path = IMG) -> list[tuple[float, str]]:
    """img/ 和每個專案資料夾裡，副檔名在 kinds 裡的檔案：[(修改時間, 「檔名」或「專案/檔名」)]"""
    found = []

    def scan(where: Path, prefix: str) -> None:
        try:
            with os.scandir(where) as it:
                for e in it:
                    if e.name.startswith("."):
                        continue
                    if e.is_file():
                        if Path(e.name).suffix.lower() in kinds:
                            found.append((e.stat().st_mtime, prefix + e.name))
                    elif not prefix and e.is_dir() and not e.name.endswith(PARTS):
                        scan(Path(e.path), e.name + "/")
        except OSError:
            pass
    scan(img, "")
    return found


def howto(name: str = "") -> str:
    """可以貼到別的專案的 CLAUDE.md／AGENTS.md 的說明"""
    name = clean(name) or "這個專案的名稱"
    kit = f'powershell -NoProfile -ExecutionPolicy Bypass -File "{ROOT / "tools" / "kit.ps1"}"'
    out = ROOT / "img" / name
    return f"""## 用「AI 懶人包」畫圖、做影片、唸稿

這台電腦裝了「AI 懶人包」，用使用者自己的 Muse、Gemini 帳號，不用 API 金鑰。帳號輪流用、額度用完換下一個，它會自己處理。

有 `ai-lazy-kit` 的 MCP 工具（`draw_image`、`make_video`、`speak_text`…）就用工具，`project` 填「{name}」。
沒有的話，直接執行下面的指令（在哪個資料夾執行都可以；路徑一律寫完整路徑）：

```
{kit} draw --project "{name}" "描述"
{kit} draw --project "{name}" --count 4 "同一個描述畫 4 張"
{kit} draw --project "{name}" "描述 1" --and "描述 2"
{kit} draw --project "{name}" --image "參考圖的完整路徑" "描述"
{kit} gemini --project "{name}" "描述"
{kit} video --project "{name}" "描述"
{kit} speak --project "{name}" --text "文章的完整路徑.txt" --name "檔名"
{kit} status --cached
```

- 做好的檔案在 `{out}`，指令最後會印出每個檔案的完整路徑。要用的再**複製**到這個專案，不要搬走或刪掉原本的。
- 先用 `draw`（Muse）；沒畫出來再用 `gemini`。
- 要等多久：一張圖 20～60 秒（逾時給 6 分鐘），好幾張給 15 分鐘，影片給 10 分鐘，唸稿給 15 分鐘。
- 要好幾張就用 `--count` 或 `--and`，一次最多 10 張。**不要自己同時下好幾個指令**：同一個帳號一次只做一件事，只會排隊。
- 印出「正在做別的，等它做完…」是正常的，不要重下指令。
- 描述用中文就可以，寫清楚主角、場景、風格、比例（橫式 16:9、直式 9:16、方形 1:1）；不要字就加「畫面裡不要有文字和商標」。
- 不畫真實人物和品牌商標。
- Muse 的圖是 `.webp`，Gemini 的是 `.jpg`。
- 說沒有登入、裝不起來：請使用者到 `{ROOT}` 跟那裡的 AI 說「幫我檢查」。不要改那個資料夾裡的程式。
"""
