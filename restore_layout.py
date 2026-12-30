"""Copy missing paths from a flattened GitHub upload without replacing files."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
PATHS = [
    "docs/ASSIST.md",
    "docs/CONNECT.md",
    "docs/EN.md",
    "docs/REFERENCES.md",
    "docs/SOURCES.md",
    "docs/dashboard.png",
    "edge/manifest.json",
    "edge/popup.html",
    "edge/popup.js",
    "pilot/__init__.py",
    "pilot/assist.py",
    "pilot/bridge.py",
    "pilot/dashboard.py",
    "pilot/details.py",
    "pilot/edge.py",
    "pilot/graph.py",
    "pilot/home.py",
    "pilot/layout.py",
    "pilot/live.py",
    "pilot/match.py",
    "pilot/materials.py",
    "pilot/outlook.ps1",
    "pilot/pack.py",
    "pilot/receipts.py",
    "pilot/sources.py",
    "pilot/url.py",
    "tests/test_assist.py",
    "tests/test_engine.py",
    "tests/test_live.py",
    "tests/test_sources.py",
    "tests/test_v3.py",
    ".gitignore"
]


def restore():
    for relative in PATHS:
        target = ROOT / relative
        if target.exists():
            continue
        source = ROOT / ("download" if relative == ".gitignore" else target.name)
        if not source.is_file():
            raise FileNotFoundError(source)
        target.parent.mkdir(exist_ok=True)
        with source.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)


if __name__ == "__main__":
    restore()
