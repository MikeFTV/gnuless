#!/usr/bin/env python3
"""Run `gnuless check examples/deploy.sh` for real and render the output.

Writes docs/capture.png and docs/demo.gif from the captured ANSI output.
Needs Pillow (not a dependency of gnuless itself) and `gnuless` on PATH.

    python scripts/render_demo.py
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
CMD = ["gnuless", "check", "examples/deploy.sh"]
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
         "/usr/share/fonts/dejavu/DejaVuSansMono.ttf"]
FONTS_BOLD = [f.replace("Mono.ttf", "Mono-Bold.ttf") for f in FONTS]
SIZE = 16
PAD = 18
BG, FG = (30, 32, 38), (214, 218, 226)
COLORS = {"31": (255, 107, 107), "32": (110, 220, 140), "33": (240, 200, 90),
          "36": (110, 200, 230)}
DIM = (140, 146, 160)
SGR = re.compile(r"\x1b\[([0-9;]*)m")


def font(paths, size):
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    print("warning: DejaVu Sans Mono not found, using Pillow's default font", file=sys.stderr)
    return ImageFont.load_default()


def parse(line):
    """Split a line with SGR codes into [(text, color, bold)]."""
    runs, pos, color, bold = [], 0, FG, False
    for m in SGR.finditer(line):
        if m.start() > pos:
            runs.append((line[pos:m.start()], color, bold))
        pos = m.end()
        codes = [c for c in m.group(1).split(";") if c]
        if not codes or codes == ["0"]:
            color, bold = FG, False
        for c in codes:
            if c == "1":
                bold = True
            elif c == "2":
                color = DIM
            elif c in COLORS:
                color = COLORS[c]
    if pos < len(line):
        runs.append((line[pos:], color, bold))
    return runs


def draw_frame(lines, prompt_text, cursor, regular, bold, size):
    cw = int(round(regular.getlength("M")))
    lh = int(SIZE * 1.4)
    img = Image.new("RGB", size, BG)
    d = ImageDraw.Draw(img)
    y = PAD
    x = PAD
    d.text((x, y), "$ ", font=bold, fill=COLORS["32"])
    d.text((x + 2 * cw, y), prompt_text, font=regular, fill=FG)
    if cursor:
        cx = x + (2 + len(prompt_text)) * cw
        d.rectangle([cx, y + 2, cx + cw - 2, y + lh - 4], fill=FG)
    y += lh
    for line in lines:
        x = PAD
        for text, color, is_bold in parse(line):
            d.text((x, y), text, font=bold if is_bold else regular, fill=color)
            x += int(round(regular.getlength(text)))
        y += lh
    return img


def main():
    exe = shutil.which(CMD[0])
    argv = [exe or sys.executable] + ([] if exe else ["-m", "gnuless"]) + CMD[1:] + ["--color", "always"]
    res = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True)
    if res.returncode not in (0, 1):
        sys.exit(f"gnuless failed ({res.returncode}): {res.stderr}")
    lines = res.stdout.rstrip("\n").split("\n")
    shown = " ".join(CMD)
    regular, bold = font(FONTS, SIZE), font(FONTS_BOLD, SIZE)
    cw = int(round(regular.getlength("M")))
    plain = [SGR.sub("", l) for l in lines]
    width = 2 * PAD + max(len(l) for l in plain + ["$ " + shown]) * cw
    lh = int(SIZE * 1.4)
    height = 2 * PAD + (len(lines) + 1) * lh
    size = (width, height)

    out = ROOT / "docs"
    out.mkdir(exist_ok=True)
    draw_frame(lines, shown, False, regular, bold, size).save(out / "capture.png", optimize=True)

    frames, durations = [], []

    def add(img, ms):
        frames.append(img.convert("P", palette=Image.ADAPTIVE, colors=64))
        durations.append(ms)

    step = 2
    for n in range(0, len(shown) + 1, step):
        add(draw_frame([], shown[:n], True, regular, bold, size), 60)
    add(draw_frame([], shown, True, regular, bold, size), 500)
    for n in range(1, len(lines) + 1):
        # each problem is a block of lines; reveal line by line
        add(draw_frame(lines[:n], shown, False, regular, bold, size), 140)
    add(draw_frame(lines, shown, False, regular, bold, size), 3500)
    frames[0].save(out / "demo.gif", save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, optimize=True)
    print(f"capture.png {size[0]}x{size[1]}, demo.gif {len(frames)} frames", file=sys.stderr)


if __name__ == "__main__":
    main()
