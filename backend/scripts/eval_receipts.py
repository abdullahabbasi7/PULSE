"""End-to-end test of the M5 receipt reader on images (OCR + field extraction).

Two modes:

    python -m scripts.eval_receipts                 # 100 generated receipt photos
    python -m scripts.eval_receipts --real DIR      # your own photos

For --real, put the photos in DIR with a labels.csv next to them:

    file,total,date,vendor
    bill1.jpg,58012,2026-12-03,Al-Rehman Meat Shop

The generated photos are rendered from the same generator used for training, then
rotated, blurred, darkened and JPEG-compressed like a phone photo, so this measures
the OCR step and the extraction together.
"""

import argparse
import csv
import io
import json
import random
import time
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.modules.finance.ai.receipt import ReceiptReader, generate_receipt, train


def render(rows, rng: random.Random) -> np.ndarray:
    font = ImageFont.load_default(size=rng.randint(20, 28))
    width = 560
    line_h = int(font.size * rng.uniform(1.8, 2.3))
    img = Image.new("RGB", (width, line_h * (len(rows) + 2)), (rng.randint(235, 255),) * 3)
    draw = ImageDraw.Draw(img)
    for i, row in enumerate(rows):
        y = line_h * (i + 1)
        if len(row.tokens) == 1:
            x = 20 if i > 0 else (width - draw.textlength(row.tokens[0], font=font)) / 2
            draw.text((max(x, 10), y), row.tokens[0], fill=(20, 20, 20), font=font)
        else:
            draw.text((20, y), row.tokens[0], fill=(20, 20, 20), font=font)
            right = " ".join(row.tokens[1:])
            draw.text((width - 20 - draw.textlength(right, font=font), y), right, fill=(20, 20, 20), font=font)
    img = img.rotate(rng.uniform(-3, 3), expand=True, fillcolor=(90, 90, 90))
    if rng.random() < 0.5:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.0)))
    arr = np.asarray(img).astype(np.float32) * rng.uniform(0.7, 1.0)
    arr += np.random.default_rng(rng.randint(0, 10**6)).normal(0, 6, arr.shape)
    buf = io.BytesIO()
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(buf, "JPEG", quality=rng.randint(55, 85))
    return cv2.imdecode(np.frombuffer(buf.getvalue(), np.uint8), cv2.IMREAD_COLOR)


def score(results):
    n = len(results)
    out = {k: round(sum(r[k] for r in results) / n, 3) for k in ("total", "date", "vendor")}
    out["images"] = n
    out["median_seconds"] = round(float(np.median([r["seconds"] for r in results])), 2)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--real", type=Path)
    args = parser.parse_args()
    reader = train()
    results = []
    if args.real:
        with open(args.real / "labels.csv", newline="") as f:
            for row in csv.DictReader(f):
                image = cv2.imread(str(args.real / row["file"]))
                fields = reader.read(image)
                results.append({
                    "total": fields.total is not None and abs(fields.total - float(row["total"])) < 0.01,
                    "date": fields.date == date.fromisoformat(row["date"]) if row.get("date") else False,
                    "vendor": bool(row.get("vendor")) and (fields.vendor or "").lower().replace(" ", "") == row["vendor"].lower().replace(" ", ""),
                    "seconds": fields.seconds,
                })
    else:
        rng = random.Random(2027)
        for _ in range(args.n):
            rows, truth = generate_receipt(rng)
            image = render(rows, rng)
            start = time.perf_counter()
            fields = reader.read(image)
            results.append({
                "total": fields.total is not None and abs(fields.total - truth["total"]) < 0.005,
                "date": fields.date == truth["date"],
                "vendor": (fields.vendor or "").lower().replace(" ", "") == truth["vendor"].lower().replace(" ", ""),
                "seconds": time.perf_counter() - start,
            })
    print(json.dumps(score(results), indent=2))


if __name__ == "__main__":
    main()
