"""Keep the Three.js simulator page open in headless Chrome until N products have ground truth.

usage: drive_page.py <simulator url> <products.jsonl> <count> <limit seconds>

The page renders and uploads every product image; this script only keeps it running.
The viewport is small (800 x 500) so software rendering keeps up with the line clock.
"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

url, ground_truth, target, limit = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])


def rows():
    return len(ground_truth.read_text().splitlines()) if ground_truth.exists() else 0


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True,
                                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 800, "height": 500})
    page.on("console", lambda m: m.type == "error" and print("console:", m.text, flush=True))
    page.goto(url, wait_until="networkidle")
    start = time.time()
    while rows() < target and time.time() - start < limit:
        time.sleep(10)
        print(f"{int(time.time() - start)}s rows={rows()}", flush=True)
    browser.close()
print("final rows", rows())
