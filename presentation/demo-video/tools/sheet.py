"""sheet.py VIDEO OUT.png COLS WIDTH t1 t2 t3 ... -> labeled grid of exact frames."""
import subprocess, sys, tempfile, os
import imageio_ffmpeg
from PIL import Image, ImageDraw
F = imageio_ffmpeg.get_ffmpeg_exe()
video, out, cols, width, *ts = sys.argv[1:]
cols, width = int(cols), int(width)
tmp = tempfile.mkdtemp()
ims = []
for t in ts:
    fp = os.path.join(tmp, f"{t}.png")
    subprocess.run([F, "-loglevel", "error", "-y", "-ss", t, "-i", video, "-frames:v", "1", "-vf", f"scale={width}:-1", fp], check=True)
    im = Image.open(fp).convert("RGB")
    ImageDraw.Draw(im).text((8, 6), f"{t}s", fill=(255, 255, 0))
    ims.append(im)
h = ims[0].height
rows = (len(ims) + cols - 1) // cols
sheet = Image.new("RGB", (cols * width, rows * h), (0, 0, 0))
for i, im in enumerate(ims):
    sheet.paste(im, ((i % cols) * width, (i // cols) * h))
sheet.save(out)
print("saved", out, sheet.size)
