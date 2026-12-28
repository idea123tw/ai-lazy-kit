"""產生介紹網站（https://ai-lazy-kit.idea123.com.tw，#8），14 種語言各一頁。

版面在 docs/site/page.html、site.css、site.js；字在 docs/site/text/<語言>.json。
功能說明、示範內容、截圖跟 README 共用（docs/readme），「更新了什麼」是更新歷程（tools/ui/changelog.json）最新的三版，分頁和按鈕的名字跟視窗共用（tools/ui/i18n），所以那邊改了網站會跟著改。

用法：
  python tools/design/build_site.py --out <資料夾>     組出整個網站（不用裝別的東西；推到 main 後 Actions 會跑）
  python tools/design/build_site.py --check           只檢查：每種語言的字都在、中文改了別的語言有沒有跟上、標題字型有沒有缺字
  python tools/design/build_site.py --synced          其他語言都照現在的中文改好了
  uv run -q --with fonttools --with brotli tools/design/build_site.py --fonts <放 ttf 的資料夾>
                                                     標題的字改了：重做只留用到的字的字型（需要哪些 ttf 看 FONTS）
"""
import argparse
import hashlib
import html
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "site"
README = ROOT / "docs" / "readme"
SYNC = SRC / "synced.json"  # 每一句翻譯照的是哪一版中文
BASE = "https://ai-lazy-kit.idea123.com.tw/"
COMPANY = "https://idea123.com.tw/"
MB = 89
SHOTS = ("draw", "video", "tr", "ocr", "sp")
TABS = {"t_draw": "tab.draw", "t_video": "tab.video", "t_tr": "tab.transcribe", "t_ocr": "tab.ocr", "t_sp": "tab.speak", "st3_btn": "acct.add",
        "foot_kit": "app.title", "left_much": "left.lots", "left_half": "left.half", "left_low": "left.little"}
#: 標題字型（都是 SIL OFL，授權文字在 docs/site/asset/font-licenses.txt）
FONTS = {"zh-TW": "huninn.ttf", "zh-CN": "marker.ttf", "ja": "mplus.ttf", "ko": "jua.ttf", "th": "mitr.ttf"}
LATIN = "nunito.ttf"

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(ROOT / "tools"))
import build_readme  # noqa: E402
import changelog  # noqa: E402

CODES, ZH = build_readme.CODES, build_readme.BASE
NAMES = dict(build_readme.LANGS)


def load(code: str) -> dict:
    return json.loads((SRC / "text" / f"{code}.json").read_text(encoding="utf-8"))


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def bold(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(text))


def path(code: str) -> str:
    return "" if code == ZH else f"{code}/"


def render(code: str) -> str:
    text, rd, url, zh = load(code), build_readme.load(code), build_readme.links(code), code.startswith("zh")
    ui = json.loads((ROOT / "tools" / "ui" / "i18n" / f"{code}.json").read_text(encoding="utf-8"))
    demo, up = rd["demo"], "" if code == ZH else "../"
    text |= {k: ui[v] for k, v in TABS.items()} | {"ai_h": rd["q_ai"], "ai_say": rd["q_ai_say"].replace("{zip}", url["zip"]),
                                                  "foot_co": "創意123" if zh else "Idea123", "company": "創意一二三有限公司" if zh else "Idea123",
                                                  "acct1": text["acct"].replace("{n}", "1"), "acct2": text["acct"].replace("{n}", "2")}
    t = {k: html.escape(v.replace("{mb} ", f"{MB}\u00a0")) for k, v in text.items()}
    who: list[str] = []
    talk = []
    for line in demo["meeting"][:7]:
        name, said = re.split(r"\s*[：:]\s*", line, maxsplit=1)
        if name not in who:
            who.append(name)
        talk.append(f'<p><b class="{"abc"[who.index(name) % 3]}">{html.escape(name)}</b>　{html.escape(said)}</p>')
    page = demo["page"]
    rows = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r.split("\t")) + "</tr>" for r in page if "\t" in r)
    notes = [f"<p>{html.escape(r)}</p>" for r in page[1:] if r and "\t" not in r]
    ld = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": text["foot_kit"], "description": text["desc"], "url": BASE + path(code),
          "inLanguage": code, "operatingSystem": "Windows 10, Windows 11", "applicationCategory": "MultimediaApplication",
          "offers": {"@type": "Offer", "price": "0", "priceCurrency": "TWD"},
          "publisher": {"@type": "Organization", "@id": f"{COMPANY}#organization", "name": "創意123 Idea123", "url": COMPANY}}
    co = COMPANY if zh else f"{COMPANY}en"
    utm = "?utm_source=ai-lazy-kit&amp;utm_medium=footer&amp;utm_campaign=product_site"
    t |= {"lang": code, "up": up, "font": code, "kind": "" if code.startswith("zh") else "long",
          "ver": digest((SRC / "site.css").read_text(encoding="utf-8") + (SRC / "site.js").read_text(encoding="utf-8")),
          "url": BASE + path(code), "base": BASE, "repo": build_readme.REPO, "win": url["win"], "faq": url["faq"], "guide_url": url["guide"], "sign": url["sign"],
          "co": co, "co_products": f"{COMPANY}products" if zh else f"{COMPANY}en/products", "cologo": "zh" if zh else "en", "utm": utm,
          "langname": NAMES[code],
          "langs": "".join(f'<a href="{up}{path(c) or ("" if up else "./")}" lang="{c}" hreflang="{c}"{" aria-current=page" if c == code else ""}>{n}</a>' for c, n in NAMES.items()),
          "alts": "\n".join(f'<link rel="alternate" hreflang="{c}" href="{BASE}{path(c)}">' for c in CODES) + f'\n<link rel="alternate" hreflang="x-default" href="{BASE}en/">',
          "ld": json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c"), "meeting": "".join(talk), "story": html.escape((build_readme.load("en")["demo"] if code == "ru" else demo)["text"]),  # Muse 的語音合成不支援俄文：放英文的示範
         
          "doc": f"<h3>{html.escape(page[0])}</h3>{notes[0]}<div><table>{rows}</table></div>{''.join(notes[1:])}",
          "shots": "".join(f'<div class="shot" role="tabpanel" id="v{i}" aria-labelledby="w{i}"><p>{bold(rd[k])}</p><img src="{up}asset/{code}/{k}.webp" alt="" width="1100" height="720" loading="lazy"></div>'
                           for i, k in enumerate(SHOTS, 1)),
          "log": url["log"],
          "news": "".join(f"<details{' open' if i == 0 else ''}><summary><span>{e['version']} <small>{e['date']}</small></span></summary><ul>"
                          + "".join(f"<li>{html.escape(x)}</li>" for x in e["items"]) + "</ul></details>" for i, e in enumerate(changelog.entries(code)[:3])),
          "faqs": "".join(f"<details{' open' if i == 1 else ''}><summary>{t[f'f{i}q']}</summary><p>{t[f'f{i}']}</p></details>" for i in range(1, 7))}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: t[m[1]], (SRC / "page.html").read_text(encoding="utf-8"))


def heading_chars(code: str) -> set[str]:
    """標題字型要有的字：h1～h3、按鈕、名字、引言、摘要這些用 --head 的地方；全頁的字都收，之後改版面不會缺"""
    return {c for c in html.unescape(re.sub(r"<(script|style)\b.*?</\1>|<details class=\"langs\".*?</details>|<[^>]+>", "", render(code), flags=re.S)) if c > " "} - set("▾▴→⭐　\u00a0\u202f")


def make_fonts(folder: Path) -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    have = {}
    for code in CODES:
        chars = heading_chars(code) | ({"\u0e4d"} if code == "th" else set())  # 泰文的 ำ 排版時會拆成兩個字
        font = TTFont(folder / FONTS.get(code, LATIN))
        if "fvar" in font:
            font = instancer.instantiateVariableFont(font, {"wght": 700})
        opt = subset.Options(flavor="woff2", layout_features=["*"])
        s = subset.Subsetter(opt)
        s.populate(text="".join(chars))
        covered = chars & {chr(c) for c in font.getBestCmap()}
        s.subset(font)
        subset.save_font(font, str(SRC / "asset" / f"head-{code}.woff2"), opt)
        have[code] = "".join(sorted(covered))
        print(code, len(chars), "字，字型沒有的：", "".join(sorted(chars - covered)) or "無")
    (SRC / "font-chars.json").write_text(json.dumps(have, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def check() -> list[str]:
    bad, zh = [], load(ZH)
    synced = json.loads(SYNC.read_text(encoding="utf-8")) if SYNC.exists() else {}
    fonts = json.loads((SRC / "font-chars.json").read_text(encoding="utf-8"))
    for code in CODES:
        t = load(code)
        bad += [f"{code}：少了 {k}" for k in zh.keys() - t.keys()] + [f"{code}：多了 {k}" for k in t.keys() - zh.keys()]
        bad += [f"{code}：{k} 是空的" for k, v in t.items() if not v.strip()]
        bad += [f"{code}：{k} 的 {{…}} 跟中文不一樣" for k in zh.keys() & t.keys() if sorted(re.findall(r"\{\w+\}", zh[k])) != sorted(re.findall(r"\{\w+\}", t[k]))]
        try:
            render(code)
        except KeyError as e:
            bad.append(f"{code}：頁面要用的 {e} 沒有")
            continue
        missing = {c for c in "".join(t[k] for k in t if k.endswith(("_h", "q")) or k in ("h1a", "h1b", "dl")) if c > " "} - set(fonts.get(code, ""))
        if missing - set("　 “”„«»‘’：:?？¿,，"):
            bad.append(f"{code}：標題字型沒有「{''.join(sorted(missing))}」，用 --fonts 重做")
        for f in [f"head-{code}.woff2", f"{code}/story.mp3"]:
            if not (SRC / "asset" / f).is_file():
                bad.append(f"少了 docs/site/asset/{f}")
    bad += [f"中文的「{k}」改了，其他語言還沒跟上（改好後 --synced）" for k, v in zh.items() if synced.get(k) != digest(v)]
    return bad


def build(out: Path) -> None:
    shutil.copytree(SRC / "asset", out / "asset", dirs_exist_ok=True)
    for name in ("site.css", "site.js"):
        shutil.copy(SRC / name, out)
    for code in CODES:
        (out / path(code)).mkdir(parents=True, exist_ok=True)
        (out / path(code) / "index.html").write_text(render(code), encoding="utf-8", newline="\n")
        (out / "asset" / code).mkdir(parents=True, exist_ok=True)
        for k in SHOTS:
            shutil.copy(README / "圖" / code / f"{k}.webp", out / "asset" / code)
    urls = "".join(f"<url><loc>{BASE}{path(c)}</loc></url>" for c in CODES)
    (out / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n', encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE}sitemap.xml\n", encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--fonts", type=Path)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--synced", action="store_true")
    a = ap.parse_args()
    if a.fonts:
        make_fonts(a.fonts)
    if a.synced:
        SYNC.write_text(json.dumps({k: digest(v) for k, v in load(ZH).items()}, indent=1) + "\n", encoding="utf-8", newline="\n")
    if a.check:
        if problems := check():
            sys.exit("\n".join(problems))
        print("介紹網站：14 種語言都好了")
    if a.out:
        build(a.out)
        print("好了：", a.out)
