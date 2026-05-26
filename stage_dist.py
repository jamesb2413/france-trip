"""
stage_dist.py -- Stage the dist/ folder for static-site deploy.

Cross-platform (works on Netlify's Linux build environment + local Windows).
Equivalent to the staging block in publish.ps1 but in pure Python.

Run order in CI:
    python routes.py        # fetch/use cached OSRM routes
    python build_map.py     # build HTML + KML
    python stage_dist.py    # copy them into dist/ for the static host
"""

from __future__ import annotations

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"

REDIRECTS = """/map\t/\t301
/trip\t/\t301
"""


def main() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()

    shutil.copy(HERE / "france_trip.html", DIST / "index.html")
    shutil.copy(HERE / "france_trip.kml", DIST / "france_trip.kml")
    (DIST / "_redirects").write_text(REDIRECTS, encoding="utf-8")

    for p in sorted(DIST.iterdir()):
        print(f"  staged: dist/{p.name}  ({p.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
