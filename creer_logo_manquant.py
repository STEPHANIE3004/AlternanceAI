#!/usr/bin/env python3
"""Lance ce script UNE FOIS depuis Windows pour créer le logo manquant."""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

BASE = Path(__file__).parent
DEST = BASE / "data" / "logos" / "Credit_Agricole_Immobilier.png"
SIZE = 225

def hex_to_rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

bg = hex_to_rgb('#008A00')
fg = (255, 255, 255)
img = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)
draw.rounded_rectangle([0, 0, SIZE-1, SIZE-1], radius=24, fill=bg+(255,))
light = tuple(min(255, c+40) for c in bg)
draw.rounded_rectangle([0, 0, SIZE-1, SIZE//3], radius=24, fill=light+(255,))
draw.rectangle([0, SIZE//3-24, SIZE-1, SIZE//3], fill=bg+(255,))

for fpath in [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\calibrib.ttf",
              "/System/Library/Fonts/Helvetica.ttc",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
    try:
        fi = ImageFont.truetype(fpath, 68)
        fs = ImageFont.truetype(fpath, 22)
        break
    except:
        continue
else:
    fi = fs = ImageFont.load_default()

b = draw.textbbox((0,0), 'CA', font=fi)
draw.text(((SIZE-(b[2]-b[0]))//2, (SIZE//3-(b[3]-b[1]))//2-4), 'CA', fill=(255,255,255,200), font=fi)
for i, line in enumerate(['Credit', 'Agricole']):
    b = draw.textbbox((0,0), line, font=fs)
    x = (SIZE-(b[2]-b[0]))//2
    y = SIZE//3 + (SIZE-SIZE//3-64)//2 + i*32
    draw.text((x, y), line, fill=fg+(255,), font=fs)

img.save(str(DEST), 'PNG')
print(f"Logo cree : {DEST} ({DEST.stat().st_size} bytes)")
