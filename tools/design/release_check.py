"""發版前檢查（#9）：更新歷程寫了沒；視窗的畫面改了的話，README／官網的截圖、使用說明的截圖、設計稿有沒有跟上。
沒過，release.yml 就不發版。打 tag 之前先在本機跑一次。

  python tools/design/release_check.py                檢查
  python tools/design/release_check.py --boards       設計稿已經照現在的畫面改好了（或看過了，這次不用改）

截圖不用自己登記：readme_shots.py 全部截好就會記下來。官網的截圖跟 README 是同一份，推到 main 後自動發布。
怎麼知道畫面改了：把 tools/ui 裡決定畫面的檔案算成一個指紋，跟上次截圖、改設計稿時的比。更新歷程的內容不算。
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "tools" / "ui"
RECORD = Path(__file__).resolve().parent / "ui-sync.json"
NEED = {"readme": "README 和官網的截圖：uv run tools/design/readme_shots.py --readme",
        "guide": "使用說明的截圖：uv run tools/design/readme_shots.py",
        "boards": "設計稿：改 docs/設計稿/project 的稿子（add_board.py 登記），再執行 release_check.py --boards"}


def fingerprint() -> str:
    total = hashlib.sha256()
    for file in sorted([*UI.glob("*"), *(UI / "i18n").glob("*.json")], key=lambda p: p.relative_to(UI).as_posix()):
        if file.is_file() and file.name != "changelog.json":
            data = file.read_bytes()
            if file.suffix in (".js", ".css", ".html", ".json"):
                data = data.replace(b"\r\n", b"\n")  # Windows 和 GitHub 上的換行不一樣
            total.update(file.relative_to(UI).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
    return total.hexdigest()[:16]


def recorded() -> dict:
    try:
        return json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def record(what: str) -> None:
    """記下：這一種（readme、guide、boards）已經跟現在的畫面一樣了"""
    RECORD.write_text(json.dumps({**recorded(), what: fingerprint()}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def stale() -> list[str]:
    now, was = fingerprint(), recorded()
    return [f"視窗的畫面改了，還沒跟上：{text}" for what, text in NEED.items() if was.get(what) != now]


def main(args: list[str]) -> int:
    if args[:1] == ["--boards"]:
        record("boards")
        return 0
    import build_changelog
    found = build_changelog.problems() + stale()
    print("\n".join(found) or "可以發版")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
