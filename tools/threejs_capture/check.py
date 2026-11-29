"""Report Three.js captures that may show more than the labeled chip.

usage: check.py <captured folder>

A capture is late when spawn-to-capture time exceeds 15.5 s (about 14 s when the browser
keeps up). A frame has a neighbor when the 30 px left or right strip is not plain
background. Training should drop late rows and reject neighbor frames.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

MAX_DELAY_S = 15.5


def seconds(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def main():
    folder = Path(sys.argv[1])
    rows = [json.loads(line) for line in (folder / "ground_truth/products.jsonl").read_text().splitlines()]
    images = late = neighbor = 0
    for row in rows:
        path = folder / row["image_path"]
        if not path.is_file():
            continue
        images += 1
        late += int(seconds(row["timestamp"]) - seconds(row["spawned_at"]) > MAX_DELAY_S)
        pixels = np.asarray(Image.open(path).convert("L"), dtype=float)
        neighbor += int(max(pixels[:, :30].std(), pixels[:, -30:].std()) > 3)
    print(json.dumps({"images": images, "late": late, "neighbor": neighbor}))
    return 1 if neighbor else 0


if __name__ == "__main__":
    sys.exit(main())
