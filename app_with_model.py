"""Run alongside app.py, receipts.py, train_cord.py and your local models folder."""
import argparse
import io
import re
import subprocess
from pathlib import Path
from http.server import ThreadingHTTPServer

import joblib
from PIL import Image, ImageDraw, ImageOps

import app
from receipts import TESSERACT, WORKFLOW, reference, route
from train_cord import features

PRICE = r"(?:[0-9]{1,3}(?:[.,][0-9]{3})+(?:[.,][0-9]{2})?|[0-9]+(?:[.,][0-9]{2})?)"
LABELLED = re.compile(r"^\W*(?:(?:grand|final)\s+total|total(?:\s+(?:due|amount))?)\s*[:=\-]?\s*(?:rp\.?|eur|€|\$)?\s*(" + PRICE + r")\s*$", re.I)


def strip_box(image, line):
    _, top, _, bottom = line["box"]
    pad = max(3, (bottom - top) // 3)
    return (0, max(0, top-pad), image.width, min(image.height, bottom+pad))


def reread(image, line):
    strip = ImageOps.expand(image.crop(strip_box(image, line)).convert("L"), 10, fill=255)
    buffer = io.BytesIO()
    strip.save(buffer, "PNG")
    run = subprocess.run([TESSERACT, "stdin", "stdout", "-l", "eng", "--psm", "7"],
                         input=buffer.getvalue(), capture_output=True, timeout=15, check=True)
    return " ".join(run.stdout.decode().split())


def classify(model, image, text, box):
    left, top, right, bottom = box
    quad = dict(x1=left, y1=top, x2=right, y2=top, x3=right, y3=bottom, x4=left, y4=bottom)
    row = features([{"text": text, "quad": quad}], *image.size)
    return model.predict([row])[0]


def inspect(model, rid, receipt):
    strong, tentative = [], []
    with Image.open(io.BytesIO(receipt["png"])) as image:
        for i, line in enumerate(receipt["lines"]):
            if not re.search(r"\d", line["text"]):
                continue
            text = line["text"]
            predicted = classify(model, image, text, line["box"])
            match = LABELLED.fullmatch(text)
            ref = reference(rid, receipt, i)
            if not match:
                # The original OCR amount anchors the retry to an observed row.
                new_text = reread(image, line)
                match = LABELLED.fullmatch(new_text)
                if match:
                    predicted = classify(model, image, new_text, strip_box(image, line))
                    ref.update(text=new_text, url=f"/strip/{rid}/{i}")
            if match:
                strong.append((match[1], predicted, ref))
            elif predicted == "total.total_price":
                tentative.append(ref)
    if len(strong) == 1:
        value, label, ref = strong[0]
        return f"Printed final total {value}. Classifier prediction: {label}.", [ref]
    if strong:
        return "Review needed: several rows resemble printed totals.", [hit[2] for hit in strong]
    return "Review needed: no readable label and amount together.", tentative


class ReviewWorkflow:
    def __init__(self, model):
        self.model = model

    def invoke(self, state):
        if route(state) != "final_total":
            return WORKFLOW.invoke(state)
        items, refs = [], []
        for rid, receipt in state["receipts"].items():
            message, evidence = inspect(self.model, rid, receipt)
            items.append(f"{receipt['name']}: {message}")
            refs.extend(evidence)
        return {"result": {"route": "final_total", "items": items, "refs": refs,
                           "message": "Printed totals from uploaded images. Click the evidence to verify."}}


class Handler(app.Handler):
    def do_GET(self):
        parts = self.path.split("/")
        if len(parts) != 4 or parts[1] != "strip":
            return super().do_GET()
        try:
            with app.LOCK:
                receipt = app.RECEIPTS[parts[2]]
            index = int(parts[3])
            if not 0 <= index < len(receipt["lines"]):
                raise IndexError
            with Image.open(io.BytesIO(receipt["png"])) as image:
                ImageDraw.Draw(image).rectangle(strip_box(image, receipt["lines"][index]),
                                                outline="orange", width=4)
                output = io.BytesIO()
                image.save(output, "PNG")
                self.respond(200, output.getvalue(), "image/png")
        except (KeyError, ValueError, IndexError):
            self.respond(404, {"error": "Evidence not found."})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    path = Path(__file__).resolve().parent / "models/cord_line_classifier.joblib"
    if not path.is_file():
        parser.exit(1, f"Missing trained classifier: {path}\n")
    app.WORKFLOW = ReviewWorkflow(joblib.load(path))
    print(f"Open http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
