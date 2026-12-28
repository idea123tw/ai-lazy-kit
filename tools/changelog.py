"""更新歷程（#9）：每一版改了什麼，只寫在 tools/ui/changelog.json 一個地方（新的在最上面）。

視窗的「更新歷程」、CHANGELOG.md、介紹網站、GitHub Releases 的說明都從它產生。
一筆：{"version": "1.11.0", "date": "2026-12-28", "text": {"zh-TW": ["一句", …], "en": […], …}}
寫給使用者看的：說他會看到什麼不一樣，不寫程式怎麼改的。中文和英文一定要有；1.10.2 起 14 種語言都要有，
更早的沒有翻的語言看英文（簡體中文看繁體中文）。
"""
import json
from pathlib import Path

FILE = Path(__file__).resolve().parent / "ui" / "changelog.json"
SOURCE, OTHER = "zh-TW", "en"


def number(version: str) -> tuple[int, ...]:
    """"1.10.2" → (1, 10, 2)，比大小用；看不懂的是 ()"""
    try:
        return tuple(int(x) for x in version.strip().split("."))
    except ValueError:
        return ()


def load() -> list[dict]:
    """檔案壞了或沒有，視窗照樣要打得開：回空的"""
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def entries(code: str, log: list[dict] | None = None) -> list[dict]:
    """這個語言看到的：[{"version", "date", "items": [一句, …]}]"""
    back = SOURCE if code.startswith("zh") else OTHER
    return [{"version": e["version"], "date": e["date"], "items": e["text"].get(code) or e["text"].get(back) or e["text"][SOURCE]}
            for e in (load() if log is None else log)]


def newer(code: str, seen: str, now: str, log: list[dict] | None = None) -> list[dict]:
    """上次看過 seen、現在是 now：這中間改了什麼。沒有紀錄（seen 是空的）只給現在這一版"""
    found = [e for e in entries(code, log) if number(e["version"]) <= number(now)]
    if not seen:
        return [e for e in found if e["version"] == now]
    return [e for e in found if number(e["version"]) > number(seen)]
