"""Regenerate assets/icon.ico (needs Pillow)."""
from pathlib import Path

from PIL import Image, ImageDraw

image = Image.new("RGBA", (256, 256))
d = ImageDraw.Draw(image)
d.rounded_rectangle((8, 8, 248, 248), 64, fill="#35d0d6")
ink = "#0f1217"
d.rounded_rectangle((96, 48, 160, 152), 32, fill=ink)
d.arc((68, 68, 188, 188), 0, 180, fill=ink, width=14)
d.line((128, 186, 128, 208), fill=ink, width=14)
d.line((96, 210, 160, 210), fill=ink, width=14)
image.save(Path(__file__).parent.parent / "assets" / "icon.ico", sizes=[(s, s) for s in (16, 32, 48, 64, 256)])
