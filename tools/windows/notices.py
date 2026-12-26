"""寫出 runtime/THIRD-PARTY.txt：免安裝版附了哪些別人的程式、版本、授權、原始碼在哪裡（build.ps1 用）。

python notices.py <runtime 資料夾> <uv 的版本>
"""
import sys
import zipfile
from email.parser import HeaderParser
from pathlib import Path


def row(text: str) -> str:
    m = HeaderParser().parsestr(text)
    lic = m["License-Expression"] or (m["License"] or "").strip().split("\n")[0][:80]
    if not lic or lic == "UNKNOWN":
        lic = "; ".join(c.split(" :: ")[-1] for c in m.get_all("Classifier", []) if c.startswith("License")) or "see the project"
    return f"{m['Name']} {m['Version']} | {lic} | https://pypi.org/project/{m['Name']}/{m['Version']}/"


def main(runtime: Path, uv: str) -> None:
    rows = set()
    for whl in (runtime / "wheels").glob("*.whl"):
        with zipfile.ZipFile(whl) as z:
            rows.add(row(z.read(next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))).decode("utf-8")))
    for meta in (runtime / "tools").glob("*/Lib/site-packages/*.dist-info/METADATA"):
        rows.add(row(meta.read_text(encoding="utf-8")))
    version = ".".join(map(str, sys.version_info[:3]))
    head = ["This folder contains unmodified third-party software. Each package carries its own license text;",
            "source code is available at the addresses below.", "",
            f"Python {version} | PSF-2.0 (see python/LICENSE.txt) | https://github.com/astral-sh/python-build-standalone",
            f"uv {uv} | MIT OR Apache-2.0 | https://github.com/astral-sh/uv/tree/{uv}"]
    (runtime / "THIRD-PARTY.txt").write_text("\n".join(head + sorted(rows, key=str.lower)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
