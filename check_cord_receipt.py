import argparse
import io
import json
from pathlib import Path

import joblib
from PIL import Image

from receipts import scan
from train_cord import features


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", help="Optional filename stem, e.g. receipt_00000")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    dev = base / "data/CORD/dev"
    image_dir = next((p for p in (dev / "image", dev / "images") if p.is_dir()), None)
    if not image_dir:
        parser.exit(1, "Could not find data/CORD/dev/image or images.\n")
    for path in sorted(image_dir.iterdir()):
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            continue
        if args.receipt and path.stem != args.receipt:
            continue
        annotation = json.loads((dev / "json" / (path.stem + ".json")).read_text())
        gold = [" ".join(w["text"] for w in line["words"]) for line in annotation["valid_line"]
                if line["category"] == "total.total_price"]
        if gold or args.receipt:
            break
    else:
        parser.exit(1, "No matching development receipt with a labelled total.\n")
    model = joblib.load(base / "models/cord_line_classifier.joblib")
    try:
        receipt = scan(path.read_bytes(), path.name)
    except FileNotFoundError:
        parser.exit(1, "Tesseract is unavailable in this terminal. Use your receipt-ocr environment.\n")
    print(f"Receipt: {path.name}\nCORD final total: {gold or 'No labelled total'}")
    with Image.open(io.BytesIO(receipt["png"])) as image:
        width, height = image.size
    candidates = []
    print("\nPredicted field | OCR text")
    for line in receipt["lines"]:
        left, top, right, bottom = line["box"]
        quad = dict(x1=left, y1=top, x2=right, y2=top, x3=right, y3=bottom, x4=left, y4=bottom)
        row = features([{"text": line["text"], "quad": quad}], width, height)
        label = model.predict([row])[0]
        print(f"{label:28} | {line['text']}")
        if label == "total.total_price":
            candidates.append(line["text"])
    print("\nOCR lines predicted as final total:", candidates or "None")


if __name__ == "__main__":
    main()
