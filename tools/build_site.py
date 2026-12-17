"""Build the website into dist/site: static files only, with nothing loaded from anywhere else.

    python3 tools/build_site.py

Pyodide (Python for the browser) is downloaded once, checked against the hashes below, and kept in
.local. To update it, change VERSION and every hash."""

import hashlib
import shutil
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "dist" / "site"
VERSION = "314.0.8"
CACHE = ROOT / ".local" / f"pyodide-{VERSION}"
SOURCE = f"https://cdn.jsdelivr.net/pyodide/v{VERSION}/full/"
PYODIDE = {
    "pyodide.mjs": "1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70",
    "pyodide.asm.mjs": "22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972",
    "pyodide.asm.wasm": "e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329",
    "python_stdlib.zip": "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28",
    "pyodide-lock.json": "5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010",
    "pydantic-2.12.5-py3-none-any.whl":
        "04854875001e07a8a74d87b7c80296cba168773d8c9804e232d695f82484d7d7",
    "pydantic_core-2.41.5-cp314-cp314-pyemscripten_2026_0_wasm32.whl":
        "54703fa42a0d4d574283cfb8f08050ba7820c9a42b0a21bc1286407d9a9e54da",
    "typing_extensions-4.15.0-py3-none-any.whl":
        "4fec68770a05408e668a4fa53d6bf4f0f684b9dacf820c7c5d6e97d3ad225e29",
    "annotated_types-0.7.0-py3-none-any.whl":
        "6541523b4b16c1953d2fc9b82fb86c540eea9f78fca329ab371ed13a8b0faa51",
    "typing_inspection-0.4.2-py3-none-any.whl":
        "deb989630985f7a7296b90357a947a804a7612cecbb6439d6e71128e01f61051",
    "tzdata-2025.3-py2.py3-none-any.whl":
        "9ce669f4f075843c7ff6a3f3dc306ebafa504717ec7beb6aa2233693722ddcfc",
}
COMMAND_LINE_ONLY = {"app.py", "cli.py", "httpx_transport.py"}


def pyodide(name: str) -> Path:
    path = CACHE / name
    if not path.exists():
        print(f"Downloading {name}")
        CACHE.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(SOURCE + name, timeout=120) as answer:
            path.write_bytes(answer.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != PYODIDE[name]:
        path.unlink()
        raise SystemExit(f"{name} is not the file that was pinned. Stopped.")
    return path


def main() -> None:
    files = [pyodide(name) for name in PYODIDE]
    shutil.rmtree(SITE, ignore_errors=True)
    shutil.copytree(ROOT / "web", SITE, ignore=shutil.ignore_patterns(".DS_Store", "package.json"))
    (SITE / "pyodide").mkdir()
    for path in files:
        shutil.copy(path, SITE / "pyodide")
    with zipfile.ZipFile(SITE / "fin_ale.zip", "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted((ROOT / "src" / "fin_ale").glob("*.py")):
            if path.name not in COMMAND_LINE_ONLY:
                # A fixed date keeps the file identical from one build to the next.
                bundle.writestr(zipfile.ZipInfo(f"fin_ale/{path.name}"), path.read_bytes())
    size = sum(p.stat().st_size for p in SITE.rglob("*") if p.is_file())
    print(f"Built {SITE.relative_to(ROOT)} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
