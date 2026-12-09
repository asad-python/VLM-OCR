"""OCR and receipt review operations for a local single-user prototype."""
import csv
import hashlib
import io
import os
import re
import shutil
import subprocess
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from PIL import Image, ImageDraw, ImageOps

Image.MAX_IMAGE_PIXELS = 16_000_000
MONEY = re.compile(r"(?:EUR\s*|€\s*)?(\d{1,6}[.,]\d{2})\s*$", re.I)
PRICE = r"(?:[0-9]{1,3}(?:[.,][0-9]{3})+(?:[.,][0-9]{2})?|[0-9]+(?:[.,][0-9]{2})?)"
LABELLED_TOTAL = re.compile(
    r"^\W*(?:(?:grand|final)\s+total|total(?:\s+(?:due|amount))?)"
    r"\s*[:=]?\s*(?:rp\.?|eur|€|\$)?\s*(" + PRICE + r")\s*$", re.I
)
NOISY_TOTAL = re.compile(
    r"\btotal(?:\s+(?:due|amount))?\s*[:=]?\s*(?:rp\.?|eur|€|\$)?\s*("
    + PRICE + r")(?=\s+[^\d]*$|\s*$)", re.I
)
LOCAL_TESSERACT = Path(__file__).resolve().parent / ".node-env/bin/tesseract"
TESSERACT = os.getenv("TESSERACT_CMD") or shutil.which("tesseract") or str(LOCAL_TESSERACT)


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def scan(raw, name):
    """Return a normalized image and its OCR lines in matching coordinates."""
    with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as original:
        if original.width * original.height > 16_000_000:
            raise ValueError("Images must have at most 16 megapixels.")
        image = ImageOps.exif_transpose(original).convert("RGB")
    image.thumbnail((2200, 2200))
    with TemporaryDirectory() as folder:
        path = Path(folder) / "receipt.png"
        image.save(path)
        result = subprocess.run(
            [TESSERACT, str(path), "stdout", "-l", "eng", "--psm", "6", "tsv"],
            capture_output=True, text=True, timeout=30, check=True,
        )
    groups = defaultdict(list)
    for row in csv.DictReader(io.StringIO(result.stdout), delimiter="\t"):
        if row["text"] and row["text"].strip() and float(row["conf"]) >= 0:
            key = tuple(row[field] for field in ("block_num", "par_num", "line_num"))
            groups[key].append(row)
    lines = []
    for group in groups.values():
        text = " ".join(row["text"].strip() for row in group)
        left = min(int(row["left"]) for row in group)
        top = min(int(row["top"]) for row in group)
        right = max(int(row["left"]) + int(row["width"]) for row in group)
        bottom = max(int(row["top"]) + int(row["height"]) for row in group)
        lines.append({"text": text, "box": (left, top, right, bottom),
                      "confidence": round(min(float(row["conf"]) for row in group))})
    output = io.BytesIO()
    image.save(output, "PNG")
    return {"name": name, "png": output.getvalue(), "lines": lines,
            "digest": hashlib.sha256(raw).hexdigest()}


def strip_box(image, line):
    _, top, _, bottom = line["box"]
    pad = max(3, (bottom - top) // 3)
    return (0, max(0, top - pad), image.width, min(image.height, bottom + pad))


def reread(image, line, tight=False):
    strip = image.crop(strip_box(image, line)).convert("L")
    if tight:
        right = min(strip.width, line["box"][2] + 8)
        strip = ImageOps.autocontrast(strip.crop((0, 0, right, strip.height)))
        ink = strip.point(lambda value: 255 if value < 150 else 0).getbbox()
        if ink:
            strip = strip.crop(ink)
        strip = strip.resize((strip.width * 2, strip.height * 2), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    ImageOps.expand(strip, 12, fill=255).save(buffer, "PNG")
    run = subprocess.run(
        [TESSERACT, "stdin", "stdout", "-l", "eng", "--psm", "7"],
        input=buffer.getvalue(), capture_output=True, timeout=15, check=True,
    )
    return " ".join(run.stdout.decode().split())


def highlight(receipt, index, strip=False):
    with Image.open(io.BytesIO(receipt["png"])) as image:
        if index is not None:
            line = receipt["lines"][index]
            box = strip_box(image, line) if strip else line["box"]
            ImageDraw.Draw(image).rectangle(box, outline="#de540f", width=5)
        output = io.BytesIO()
        image.save(output, "PNG")
        return output.getvalue()


def reference(receipt_id, receipt, index):
    line = receipt["lines"][index]
    return {"id": f"{receipt_id}:{index}", "name": receipt["name"], "text": line["text"],
            "confidence": line["confidence"], "url": f"/evidence/{receipt_id}/{index}"}


def amount(text):
    match = MONEY.search(text)
    return Decimal(match[1].replace(",", ".")) if match else None


def reconcile(receipt_id, receipt):
    # This first version handles a documented layout with explicit printed fields.
    fields = defaultdict(list)
    for index, line in enumerate(receipt["lines"]):
        label = re.match(r"^(subtotal|vat|tax|delivery(?: fee)?|total)\b", line["text"], re.I)
        value = amount(line["text"])
        if label and value is not None:
            key = label[1].lower().split()[0]
            key = "tax" if key == "vat" else key
            fields[key].append((index, value))
    refs = [reference(receipt_id, receipt, index) for values in fields.values()
            for index, _ in values]
    if set(fields) != {"subtotal", "tax", "delivery", "total"} or any(
        len(values) != 1 for values in fields.values()
    ):
        return "Review needed: expected one subtotal, tax, delivery and total.", refs
    if any(ref["confidence"] < 65 for ref in refs):
        return "Review needed: at least one printed amount has low OCR confidence.", refs
    expected = sum(fields[key][0][1] for key in ("subtotal", "tax", "delivery"))
    printed = fields["total"][0][1]
    status = "Matches" if expected == printed else "Mismatch"
    return f"{status}. Calculated {expected:.2f}; printed {printed:.2f}.", refs


class State(TypedDict, total=False):
    question: str
    receipts: dict
    result: dict


def route(state):
    query = state["question"].lower()
    if "duplicate" in query:
        return "duplicates"
    if re.search(
        r"\b(?:mismatch\w*|inconsisten\w*|reconcil\w*|add\s+up)\b", query
    ) or re.search(r"\b(?:check|verify|validate|compare|correct|match\w*)\b.*\btotals?\b"
                   r"|\btotals?\b.*\b(?:correct|match\w*)\b", query):
        return "totals"
    if re.search(r"\btotals?\b", query):
        return "final_total"
    return "search"


def search(state):
    query = words(state["question"]) - {
        "a", "an", "the", "what", "which", "me", "show", "include", "with",
        "find", "do", "any", "and", "have", "receipts", "receipt", "lines", "on", "is",
    }
    positive_delivery = {"delivery", "fee"} <= query and bool(
        words(state["question"]) & {"include", "includes", "charge", "charged"}
    )
    hits = []
    for receipt_id, receipt in state["receipts"].items():
        for index, line in enumerate(receipt["lines"]):
            relevant = query & words(line["text"])
            if positive_delivery:
                value = amount(line["text"])
                if not re.match(r"^delivery(?: fee)?\b", line["text"], re.I) or value is None or value <= 0:
                    continue
            if relevant:
                hits.append((len(relevant), reference(receipt_id, receipt, index)))
    hits.sort(key=lambda hit: -hit[0])
    refs = [ref for _, ref in hits[:8]]
    return {"result": {"route": "search", "items": [], "refs": refs,
                       "message": f"Found {len(hits)} matching OCR lines. Showing up to eight."
                       if hits else "No matching OCR lines. Try a printed term such as delivery."}}


def totals(state):
    items, refs = [], []
    for receipt_id, receipt in state["receipts"].items():
        finding, evidence = reconcile(receipt_id, receipt)
        items.append(f"{receipt['name']}: {finding}")
        refs.extend(evidence)
    return {"result": {"route": "totals", "items": items, "refs": refs,
                       "message": "Checks totals where the required printed fields are readable."}}


def final_total(state):
    items, refs = [], []
    for rid, receipt in state["receipts"].items():
        candidates, possible_totals, unreadable = [], [], []
        with Image.open(io.BytesIO(receipt["png"])) as image:
            for index, line in enumerate(receipt["lines"]):
                text = line["text"]
                match = LABELLED_TOTAL.fullmatch(text)
                ref = reference(rid, receipt, index)
                if not match and re.search(r"\d[.,]?\d", text):
                    candidate_ref = dict(ref, ocr_candidate=True, url=f"/strip/{rid}/{index}")
                    unreadable.append(candidate_ref)
                    noisy = NOISY_TOTAL.search(text)
                    if noisy:
                        possible_totals.append((noisy[1], candidate_ref))
                    for tight in (False, True):
                        try:
                            retry = reread(image, line, tight=tight)
                        except (subprocess.SubprocessError, OSError):
                            break
                        match = LABELLED_TOTAL.fullmatch(retry)
                        if match:
                            ref.update(text=retry, url=f"/strip/{rid}/{index}")
                            break
                if match:
                    candidates.append((match[1], ref))
        if len(candidates) == 1:
            finding = f"Printed final total: {candidates[0][0]}. Verify it against the image."
        elif candidates:
            finding = "Review needed: several rows resemble printed totals."
        elif possible_totals:
            values = ", ".join(dict.fromkeys(value for value, _ in possible_totals))
            finding = f"Possible printed total: {values}. Check the highlighted row in the image."
            refs.extend(ref for _, ref in possible_totals)
        else:
            finding = "Review needed: OCR could not read a total label and amount together. Check the original image."
            refs.extend(unreadable)
        items.append(f"{receipt['name']}: {finding}")
        refs.extend(ref for _, ref in candidates)
    return {"result": {"route": "final_total", "items": items, "refs": refs,
                       "message": "Printed totals from receipt images."}}


def duplicates(state):
    groups = defaultdict(list)
    for receipt_id, receipt in state["receipts"].items():
        groups[receipt["digest"]].append((receipt_id, receipt))
    items, refs = [], []
    for group in groups.values():
        if len(group) < 2:
            continue
        items.append("Exact duplicate: " + ", ".join(receipt["name"] for _, receipt in group))
        for receipt_id, receipt in group:
            refs.append({"id": receipt_id, "name": receipt["name"], "text": "Full image",
                         "url": f"/evidence/{receipt_id}/full"})
    return {"result": {"route": "duplicates", "items": items, "refs": refs,
                       "message": "Compared file hashes for exact duplicates." if items
                       else "No byte-identical uploads found."}}


graph = StateGraph(State)
for operation in (search, totals, duplicates, final_total):
    graph.add_node(operation.__name__, operation)
    graph.add_edge(operation.__name__, END)
graph.add_conditional_edges(START, route, ["search", "totals", "duplicates", "final_total"])
WORKFLOW = graph.compile()
