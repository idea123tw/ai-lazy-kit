"""產生 14 種語言的 README：README.md（繁體中文）和 README.<語言>.md（#12）。

文字在 docs/readme/text/<語言>.json，版面在這支程式。**README*.md 是產生的，不要手改**。
圖在 docs/readme/圖/<語言>/，用 readme_shots.py 截（視窗改了就重截）。

用法：
  python tools/design/build_readme.py               產生全部的 README
  python tools/design/build_readme.py --check       只檢查：是不是最新、每種語言的字都在、中文改了別的語言有沒有跟上、連結和圖片都在
  python tools/design/build_readme.py --synced en ja    這幾種語言已經照現在的中文改好了（不寫語言＝全部）

改字的時候：先改 zh-TW.json，再改其他語言同一個 key，執行 --synced，最後產生。
忘了改別的語言，--check（tests/test_readme.py 會跑）會說是哪一種語言的哪一句。
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT = ROOT / "docs" / "readme" / "text"
SYNC = ROOT / "docs" / "readme" / "synced.json"  # 每種語言的每一句，是照哪一版的中文翻的
REPO = "https://github.com/idea123tw/ai-lazy-kit"
BLOB = f"{REPO}/blob/main/"  # 說明檔用完整網址：發版的 zip 不帶 docs/，在電腦上打開 README 也連得到
SHIELD = "https://img.shields.io"
SITE = "https://ai-lazy-kit.idea123.com.tw/"

sys.path.insert(0, str(ROOT / "tools"))
from i18n import LANGS  # noqa: E402

CODES = [code for code, _ in LANGS]
BASE = "zh-TW"


def readme(code: str) -> str:
    return "README.md" if code == BASE else f"README.{code}.md"


def load(code: str) -> dict:
    return json.loads((TEXT / f"{code}.json").read_text(encoding="utf-8"))


def links(code: str) -> dict:
    zh = code == BASE
    return {"zip": f"{REPO}/releases/latest/download/ai-lazy-kit.zip", "win": f"{REPO}/releases/latest/download/ai-lazy-kit-windows.zip",
            "sign": BLOB + ("docs/隱私和簽章.md" if zh else "docs/code-signing.md"), "issues": f"{REPO}/issues", "license": f"{BLOB}LICENSE",
            "guide": BLOB + ("docs/使用說明.md" if zh else "docs/guide.en.md"),
            "faq": BLOB + ("docs/常見問題.md" if zh else "docs/faq.en.md"),
            "log": BLOB + ("CHANGELOG.md" if code.startswith("zh") else "CHANGELOG.en.md"),
            "how": BLOB + ("docs/程式說明.md" if zh else "docs/how-it-works.en.md")}


def build(code: str) -> str:
    raw, url = load(code), links(code)
    t = {k: re.sub(r"\{(\w+)\}", lambda m: url[m[1]], v) for k, v in raw.items() if isinstance(v, str)}
    title = json.loads((ROOT / "tools" / "ui" / "i18n" / f"{code}.json").read_text(encoding="utf-8"))["app.title"]
    langs = " · ".join(f"<b>{name}</b>" if c == code else f'<a href="{BLOB}{readme(c)}">{name}</a>' for c, name in LANGS)

    def badge(path: str, alt: str, href: str) -> str:
        return f'<a href="{href}"><img src="{SHIELD}/{path}" alt="{alt}"></a>'
    badges = "\n  ".join([
        badge("github/v/release/idea123tw/ai-lazy-kit?color=C4502C", "Version", f"{REPO}/releases/latest"),
        badge("github/downloads/idea123tw/ai-lazy-kit/total?color=1E7770", "Downloads", f"{REPO}/releases"),
        badge("badge/license-MIT-2E9A58", "MIT License", url["license"]),
        badge("badge/Windows-10%20%7C%2011-0078D4", "Windows 10 | 11", f"{REPO}/releases/latest"),
        badge("github/stars/idea123tw/ai-lazy-kit?color=D69A00", "Stars", f"{REPO}/stargazers"),
        badge("badge/website-online-6E6359", "Website", SITE)])

    def pic(name: str, alt: str) -> str:
        return f'<p align="center"><img src="docs/readme/圖/{code}/{name}.webp" alt="{alt}" width="820"></p>'
    out = [f"<!-- 這份是 tools/design/build_readme.py 產生的，文字在 docs/readme/text/{code}.json，不要直接改這裡 -->",
           f"""<p align="center"><img src="docs/readme/圖/icon.webp" alt="" width="96"></p>
<h1 align="center">{title}</h1>
<p align="center">{t["tagline"]}</p>
<p align="center">{langs}</p>
<p align="center">
  {badges}
</p>""", f'<p align="center"><img src="docs/readme/圖/{code}/hero.webp" alt="{title}"></p>',
           f"## {t['q_h']}", "\n".join(f"{i}. {t[f'q{i}']}" for i in (1, 2, 3)), t["q_after"],
           t["q_ai"], f"```text\n{t['q_ai_say']}\n```", f"## {t['f_h']}"]
    for key in ("draw", "video", "tr", "ocr", "sp"):
        out += [f"### {t[key + '_h']}", t[key], pic(key, t[key + "_h"])]
    out += [f"## {t['say_h']}", t["say_intro"], "\n".join(f"- {t[f'say{i}']}" for i in range(1, 7)),
            f"## {t['why_h']}", "\n".join(f"- {t[f'why{i}']}" for i in range(1, 7)),
            f"## {t['more_h']}", "\n".join(f"- {t[k]}" for k in ("more_guide", "more_faq", "more_log", "more_how", "more_sign")),
            f"## {t['help_h']}", t["help"], f"## {t['lic_h']}", t["lic1"], t["lic2"]]
    return "\n\n".join(out) + "\n"


# ---------- 檢查 ----------

def flat(code: str) -> dict:
    """README 上的每一句（截圖用的假資料 demo 不比：每種語言本來就不一樣）"""
    return {k: v for k, v in load(code).items() if k != "demo"}


def mark(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]


def anchors(text: str) -> set[str]:
    """GitHub 標題的錨點"""
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in re.findall(r"^#{1,6} (.+)$", text, re.M)}


def dead_links(path: Path) -> list[str]:
    """這份說明裡打不開的連結和圖片（指到這個 repo 的檔案；外面的網站不試）"""
    text, bad = path.read_text(encoding="utf-8"), []
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    for raw in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text):
        local = raw.startswith(BLOB)
        target, _, anchor = (raw[len(BLOB):] if local else raw).partition("#")
        if re.match(r"\w+:", target):
            continue
        file = path if not target else (ROOT if local else path.parent) / target
        if not file.exists():
            bad.append(raw)
        elif anchor and anchor.lower() not in anchors(file.read_text(encoding="utf-8")):
            bad.append(raw)
    return bad


def problems() -> list[str]:
    found, zh = [], flat(BASE)
    synced = json.loads(SYNC.read_text(encoding="utf-8")) if SYNC.exists() else {}
    for code in CODES:
        if not (TEXT / f"{code}.json").exists():
            found.append(f"{code}：沒有 docs/readme/text/{code}.json")
            continue
        mine = flat(code)
        if set(mine) != set(zh):
            found.append(f"{code}：跟中文的句子對不起來：{sorted(set(mine) ^ set(zh))}")
            continue
        for key, text in mine.items():
            if re.findall(r"\{\w+\}", text) != re.findall(r"\{\w+\}", zh[key]):
                found.append(f"{code}：「{key}」的連結跟中文不一樣")
            if code != BASE and synced.get(code, {}).get(key) != mark(zh[key]):
                found.append(f"{code}：「{key}」的中文改過了，這個語言還沒跟著改（改好執行 build_readme.py --synced {code}）")
        file = ROOT / readme(code)
        if not file.exists() or file.read_text(encoding="utf-8") != build(code):
            found.append(f"{readme(code)} 不是最新的：執行 python tools/design/build_readme.py")
            continue
        found += [f"{readme(code)}：打不開 {x}" for x in dead_links(file)]
    for doc in sorted((ROOT / "docs").glob("*.md")):
        found += [f"docs/{doc.name}：打不開 {x}" for x in dead_links(doc)]
    return found


def main(args: list[str]) -> int:
    if args[:1] == ["--check"]:
        found = problems()
        print("\n".join(found) or f"README：{len(CODES)} 種語言都是最新的")
        return 1 if found else 0
    if args[:1] == ["--synced"]:
        synced = json.loads(SYNC.read_text(encoding="utf-8")) if SYNC.exists() else {}
        for code in args[1:] or CODES:
            if code != BASE:
                synced[code] = {k: mark(v) for k, v in flat(BASE).items()}
        SYNC.write_text(json.dumps(synced, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return 0
    for code in CODES:
        (ROOT / readme(code)).write_text(build(code), encoding="utf-8", newline="\n")
    print(f"寫好 {len(CODES)} 份 README")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
