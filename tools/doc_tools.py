# /// script
# requires-python = ">=3.10"
# dependencies = ["pypdfium2", "pillow", "python-docx"]
# ///
"""OCR（kit ocr）要用的 PDF、Word 工具。跟切錄音的 audio_split.py 一樣，用 uv run 跑（第一次 uv 會先下載 pypdfium2、Pillow、python-docx）。

PDF 一頁一頁轉成圖片再交給 Gemini（2026-12 實測：直接附 PDF 的話，它有時自己寫程式把 PDF 轉成圖片，
程式碼和執行結果混進回覆裡；有時直接讀，全形標點變成半形、AI 讀成 Al。附圖片的話又準又穩定）。

用法（由 kit.py 的 cmd_ocr 呼叫）：
  uv run -q tools/doc_tools.py --pages 檔案.pdf                    PDF 有幾頁：{"pages": N}
  uv run -q tools/doc_tools.py --render 檔案.pdf 資料夾             每一頁轉成一張 PNG：{"pages": N, "images": [路徑, …]}
  uv run -q tools/doc_tools.py --docx 文件.md 文件.docx [--title 標題]  Markdown（ocr.py 的格式）做成 Word：{"ok": true}
最後印一行 JSON；出錯印 {"error": "encrypted"（PDF 有密碼）或原因}。
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ocr  # noqa: E402

FONT_EA = "Microsoft JhengHei"  # 中文字用微軟正黑體（Windows 都有）；英數字照 Word 預設
DPI = 200            # 轉成圖片的解析度（A4 大約 1654×2339，小字也看得清楚）
MAX_SIDE = 2400      # 長邊最多幾個像素（很大張的圖紙不要轉得太大，上傳太久）


def _open(path: Path):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            raise PermissionError("encrypted") from e
        raise


def pages(path: Path) -> dict:
    pdf = _open(path)
    try:
        return {"pages": len(pdf)}
    finally:
        pdf.close()


def render(path: Path, folder: Path) -> dict:
    pdf = _open(path)
    folder.mkdir(parents=True, exist_ok=True)
    images = []
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            width, height = page.get_size()  # 點（1/72 吋）
            scale = min(DPI / 72, MAX_SIDE / max(width, height, 1))
            image = page.render(scale=scale).to_pil()
            dest = folder / f"page-{i + 1:03d}.png"
            image.save(dest, optimize=True)
            images.append(str(dest))
            page.close()
    finally:
        pdf.close()
    return {"pages": len(images), "images": images}


def _east_asian(style) -> None:
    from docx.oxml.ns import qn
    rpr = style.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(fonts)
    fonts.set(qn("w:eastAsia"), FONT_EA)
    fonts.attrib.pop(qn("w:eastAsiaTheme"), None)  # 佈景主題的字型會蓋掉上面指定的


def _put(paragraph, text: str, bold: bool = False) -> None:
    for words, b, i in ocr.runs(text):
        run = paragraph.add_run(words)
        run.bold = bold or b
        run.italic = i


def docx(md_path: Path, out: Path, title: str = "") -> dict:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    doc = Document()
    for name in ("Normal", "Heading 1", "Heading 2", "Heading 3", "Heading 4", "List Bullet", "List Bullet 2",
                 "List Bullet 3", "Table Grid"):
        try:
            _east_asian(doc.styles[name])
        except KeyError:
            pass
    if title:
        doc.core_properties.title = title
    first_page = True
    for b in ocr.blocks(md_path.read_text(encoding="utf-8")):
        kind = b["type"]
        if kind == "page":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.page_break_before = not first_page
            run = p.add_run(f"— 第 {b['page']} 頁 —")
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
            first_page = False
        elif kind == "heading":
            doc.add_heading(ocr.plain(b["text"]), level=min(4, b["level"]))
        elif kind == "item":
            if b["numbered"]:  # 照原本的編號寫（OCR 要跟原文一樣；Word 自動編號會整份接著數）
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Pt(18 * (b["level"] + 1))
                p.paragraph_format.first_line_indent = Pt(-18)
                p.add_run(f"{b['marker']} ")
            else:
                style = "List Bullet" if b["level"] == 0 else f"List Bullet {min(3, b['level'] + 1)}"
                p = doc.add_paragraph(style=style)
            _put(p, b["text"])
        elif kind == "table":
            rows = b["rows"]
            table = doc.add_table(rows=len(rows), cols=len(rows[0]))
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, text in enumerate(row):
                    cell = table.cell(r, c)
                    p = cell.paragraphs[0]
                    for k, line in enumerate(text.split("\n")):
                        if k:
                            p.add_run().add_break()
                        _put(p, line, bold=r == 0)
            doc.add_paragraph()
        elif kind == "rule":
            doc.add_paragraph()
        else:
            p = doc.add_paragraph()
            for k, line in enumerate(b["lines"]):
                if k:
                    p.add_run().add_break()
                _put(p, line)
    tmp = out.with_name(out.name + ".tmp")
    doc.save(str(tmp))
    os.replace(tmp, out)
    return {"ok": True}


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["--pages"] and len(argv) == 2:
            result = pages(Path(argv[1]))
        elif argv[:1] == ["--render"] and len(argv) == 3:
            result = render(Path(argv[1]), Path(argv[2]))
        elif argv[:1] == ["--docx"] and len(argv) in (3, 5):
            title = argv[4] if len(argv) == 5 and argv[3] == "--title" else ""
            result = docx(Path(argv[1]), Path(argv[2]), title)
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except PermissionError:
        print(json.dumps({"error": "encrypted"}))
        return 1
    except Exception as e:  # noqa: BLE001  讀不了的 PDF、寫不進去的資料夾…：說原因就好
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
