
import json
from pathlib import Path

import joblib
from PIL import Image
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, f1_score
from sklearn.pipeline import make_pipeline


def features(words, width, height):
    text = " ".join(w["text"] for w in words).lower().strip()
    xs = [w["quad"][f"x{i}"] / width for w in words for i in range(1, 5)]
    ys = [w["quad"][f"y{i}"] / height for w in words for i in range(1, 5)]
    result = {"left": min(xs), "right": max(xs), "top": min(ys), "bottom": max(ys),
              "digit_fraction": sum(c.isdigit() for c in text) / max(1, len(text))}
    for token in text.split():
        result["word=" + token] = 1
        result["shape=" + "".join("0" if c.isdigit() else c for c in token)] = 1
    return result


def load_split(root, split):
    folder = root / split
    image_dir = folder / "image"
    if not image_dir.is_dir():
        image_dir = folder / "images"
    images = {p.stem: p for p in image_dir.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg"}}
    rows, labels = [], []
    for path in sorted((folder / "json").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        with Image.open(images[path.stem]) as image:
            width, height = image.size
        for line in record["valid_line"]:
            if line["words"] and line["category"]:
                rows.append(features(line["words"], width, height))
                labels.append(line["category"])
    if not rows:
        raise ValueError(f"No annotated lines found in {folder}")
    return rows, labels


def main():
    root = Path("data/CORD")
    train, labels = load_split(root, "train")
    dev, expected = load_split(root, "dev")
    model = make_pipeline(DictVectorizer(), LogisticRegression(max_iter=500))
    model.fit(train, labels)
    predicted = model.predict(dev)
    print(f"Training lines: {len(train)}, development lines: {len(dev)}")
    print(classification_report(expected, predicted, digits=3, zero_division=0))
    print("Dev macro-F1:", round(f1_score(expected, predicted, average="macro"), 3))
    Path("models").mkdir(exist_ok=True)
    joblib.dump(model, "models/cord_line_classifier.joblib")
    print("Saved models/cord_line_classifier.joblib")


if __name__ == "__main__":
    main()
