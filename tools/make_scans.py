"""Turns ten sample cases into fake scans: grey, tilted, a little blurred and noisy.

    python tools/make_scans.py

The files are kept in the repo. JPEG output differs between machines, so CI does not remake them.
"""

import json
import random
from pathlib import Path

import pypdfium2
from PIL import Image, ImageFilter

DATA = Path(__file__).parents[1] / "data"
CASES = 10

rng = random.Random(3)
cases = json.loads((DATA / "holdout/cases.json").read_text())[:CASES]
for case in cases:
    folder = DATA / "scans" / case["id"]
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("order", "delivery", "invoice"):
        page = pypdfium2.PdfDocument(DATA / "holdout" / case["id"] / f"{name}.pdf")[0]
        scan = page.render(scale=2).to_pil().convert("L")
        scan = scan.rotate(rng.uniform(-2, 2), Image.Resampling.BICUBIC, fillcolor=255)
        scan = scan.filter(ImageFilter.GaussianBlur(0.8))
        noise = Image.effect_noise(scan.size, 28)
        scan = Image.blend(scan, noise, 0.18)
        scan.save(folder / f"{name}.pdf", quality=60, resolution=144)
(DATA / "scans/cases.json").write_text(json.dumps(cases, indent=1) + "\n", encoding="utf-8")
