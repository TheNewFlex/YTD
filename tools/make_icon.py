from pathlib import Path
from PIL import Image, ImageDraw
out = Path("assets"); out.mkdir(exist_ok=True)
S = 1024
im = Image.new("RGBA", (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
d.rounded_rectangle((64, 64, S - 64, S - 64), 220, fill=(255, 0, 51, 255))
d.polygon([(400, 300), (400, 724), (770, 512)], fill=(255, 255, 255, 255))
im.resize((512, 512)).save(out / "icon.png")
im.save(out / "icon.ico", sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
try: im.save(out / "icon.icns")
except Exception as e: print("icns skipped:", e)
