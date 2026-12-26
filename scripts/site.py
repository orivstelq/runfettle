"""Assemble public files from an explicit allowlist in a fresh directory."""

import shutil
import sys
from pathlib import Path

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=False)
for filename in ("index.html", "docs/index.html", "install/index.html", "site.css"):
    dest = out / filename
    dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(Path("site") / filename, dest)
shutil.copyfile("docs/images/execution-desktop.png", out / "execution-desktop.png")
(out / "demo").mkdir()
for name in ("index.html", "demo.css", "demo.js", "style.css", "records.json"):
    shutil.copyfile(Path("src/runfettle/static/demo") / name, out / "demo" / name)
