"""Generate synthetic fixtures using Pillow's bundled scalable font."""
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageFont

folder = Path(__file__).with_name("samples")
folder.mkdir(exist_ok=True)
for filename, merchant, lines in [
    ("harbour-market.png", "HARBOUR MARKET", ["Receipt RM101", "Apples 3.00", "Bread 4.00",
     "Subtotal 7.00", "Tax 0.50", "Delivery fee 4.99", "Total 12.49"]),
    ("quay-cafe-mismatch.png", "QUAY CAFE", ["Receipt QC202", "Coffee 4.00", "Sandwich 6.00",
     "Subtotal 10.00", "Tax 1.00", "Delivery fee 0.00", "Total 15.00"]),
]:
    image = Image.new("RGB", (850, 880), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate([merchant, "SYNTHETIC RECEIPT", *lines]):
        draw.text((55, 55 + index * 75), line, font=ImageFont.load_default(size=49), fill="black")
    image.save(folder / filename)
shutil.copyfile(folder / "harbour-market.png", folder / "harbour-market-copy.png")
