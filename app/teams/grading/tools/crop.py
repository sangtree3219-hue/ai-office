"""답안 이미지 일부 확대 — 작은 글씨 확인용 (채점팀 공용)
사용: python -P crop.py <이미지> x0 y0 x1 y1 <출력.png>   (좌표 = 원본 픽셀, 출력은 최대 2배 확대)
"""
import os
import sys

from PIL import Image

src, x0, y0, x1, y1, out = sys.argv[1], *map(int, sys.argv[2:6]), sys.argv[6]
im = Image.open(src).crop((x0, y0, x1, y1))
w, h = im.size
s = min(2.0, 2000 / max(w, h)) if max(w, h) * 2 > 2000 else 2.0
im = im.resize((int(w * s), int(h * s)), Image.LANCZOS)
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
im.save(out)
print(out, im.size)
