"""從 tools/ui/changelog.json 產生 CHANGELOG.md（繁體中文）、CHANGELOG.en.md，和 GitHub Releases 的說明（#9）。

用法：
  python tools/design/build_changelog.py                  產生兩份 CHANGELOG（不要手改）
  python tools/design/build_changelog.py --check          只檢查：現在的版本有沒有寫、每種語言都在、CHANGELOG 是不是最新的
  python tools/design/build_changelog.py --notes 1.11.0   印出這一版的發版說明（release.yml 用）
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import changelog  # noqa: E402
from i18n import CODES  # noqa: E402

RELEASES = "https://github.com/idea123tw/ai-lazy-kit/releases"
ALL_LANGS_SINCE = (1, 10, 2)  # 這一版起，14 種語言都要寫
FILES = {"zh-TW": ("CHANGELOG.md", "更新歷程", f"每一版改了什麼。已經裝好的懶人包會自己更新，不用另外下載。[所有版本]({RELEASES})・[English](CHANGELOG.en.md)"),
         "en": ("CHANGELOG.en.md", "What's new", f"What changed in each version. Installed copies update themselves. [All releases]({RELEASES}) · [繁體中文](CHANGELOG.md)")}


def page(code: str) -> str:
    _, title, intro = FILES[code]
    out = ["<!-- 這份是 tools/design/build_changelog.py 產生的，內容在 tools/ui/changelog.json，不要直接改這裡 -->", f"# {title}", intro]
    for e in changelog.entries(code):
        out += [f"## {e['version']}（{e['date']}）" if code == "zh-TW" else f"## {e['version']} ({e['date']})", "\n".join(f"- {x}" for x in e["items"])]
    return "\n\n".join(out) + "\n"


def notes(version: str) -> str:
    zh, en = ([e for e in changelog.entries(code) if e["version"] == version] for code in ("zh-TW", "en"))
    if not zh:
        raise SystemExit(f"tools/ui/changelog.json 沒有寫 {version} 改了什麼")
    return "\n".join(f"- {x}" for x in zh[0]["items"]) + "\n\n**What's new**\n\n" + "\n".join(f"- {x}" for x in en[0]["items"])


def problems() -> list[str]:
    log, bad = changelog.load(), []
    now = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not log or log[0]["version"] != now:
        bad.append(f"tools/ui/changelog.json 最上面要是現在的版本 {now}：先寫這一版改了什麼")
    order = [changelog.number(e["version"]) for e in log]
    if order != sorted(set(order), reverse=True):
        bad.append("更新歷程的版本要從新到舊、不能重複")
    for e in log:
        want = CODES if changelog.number(e["version"]) >= ALL_LANGS_SINCE else ("zh-TW", "en")
        for code in want:
            items = e["text"].get(code) or []
            if len(items) != len(e["text"].get("zh-TW") or [0]) or not all(isinstance(x, str) and x.strip() for x in items):
                bad.append(f"更新歷程 {e['version']}：{code} 沒寫，或句數跟中文不一樣")
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", e["date"]):
            bad.append(f"更新歷程 {e['version']}：日期要寫成 2026-12-28 這樣")
    for code, (name, *_) in FILES.items():
        file = ROOT / name
        if not file.exists() or file.read_text(encoding="utf-8") != page(code):
            bad.append(f"{name} 不是最新的：執行 python tools/design/build_changelog.py")
    return bad


def main(args: list[str]) -> int:
    if args[:1] == ["--notes"]:
        print(notes(args[1]))
        return 0
    if args[:1] == ["--check"]:
        found = problems()
        print("\n".join(found) or "更新歷程是最新的")
        return 1 if found else 0
    for code, (name, *_) in FILES.items():
        (ROOT / name).write_text(page(code), encoding="utf-8", newline="\n")
    print("寫好 CHANGELOG.md、CHANGELOG.en.md")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
