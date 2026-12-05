"""제출물 → 학생별 페이지 이미지(img/) + roster.json  (채점팀 공용, Claude 없이 돌아감)

사용: python -P render.py <작업 폴더> <zip 또는 파일> [<zip 또는 파일> ...]
- LMS에서 내려받은 zip: 파일 하나 = 학생 하나 (파일 이름에서 학번 10자리(또는 2026ku0000꼴)·이름을 읽음)
- 같은 학번 파일이 여럿이면(사진 여러 장) 한 학생으로 묶음
- PDF는 페이지마다 jpg로, 사진(jpg·png·bmp·tif)은 jpg로 바꿈. 그 밖(docx·hwp 등)은 roster의 skipped에 남김
- 이름에서 학번을 못 읽은 파일은 unk코드로 남김 → 조교장이 답안지에서 이름을 확인
"""
import io
import json
import os
import re
import sys
import zipfile

import pymupdf
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")
LONG = 2576            # 긴 변 최대 픽셀 (글씨 확대는 crop.py로)
IMG = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
# LMS 내려받기 이름: 번호_단과대학_학과학번이름_… / 번호_대학__2026ku0000_이름_… (뒤에 학생이 붙인 이름은 무시)
PAT = [re.compile(r"^\d+_[^_]*_[^_]*?(\d{10}|\d{4}ku\d{4})([^_\d][^_]*)_", re.I),
       re.compile(r"^\d+_[^_]*_[^_]*_(\d{10}|\d{4}ku\d{4})_([^_]+)_", re.I),
       re.compile(r"(\d{10}|\d{4}ku\d{4})[\s_]*([가-힣]{2,5}|[A-Za-z][A-Za-z ]{2,40})", re.I),
       re.compile(r"(\d{10}|\d{4}ku\d{4})()", re.I)]


def fix_name(i):
    n = i.filename
    if not (i.flag_bits & 0x800):
        try:
            n = n.encode("cp437").decode("cp949")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return n


def who(name):
    base = os.path.basename(name)
    for p in PAT:
        m = p.search(base)
        if m:
            return m.group(1).lower(), (m.group(2) or "").strip(" _-")
    return None, ""


def items(paths):
    """(원래 이름, 바이트) 차례로 — zip은 풀어서, 안의 zip도 한 번 더 풂."""
    for p in paths:
        if p.lower().endswith(".zip"):
            with zipfile.ZipFile(p) as z:
                for i in z.infolist():
                    n = fix_name(i)
                    if i.is_dir() or "__MACOSX" in n or os.path.basename(n).startswith("._"):
                        continue
                    data = z.read(i)
                    if n.lower().endswith(".zip"):
                        with zipfile.ZipFile(io.BytesIO(data)) as z2:
                            for j in z2.infolist():
                                if not j.is_dir():
                                    yield fix_name(j), z2.read(j)
                    else:
                        yield n, data
        else:
            with open(p, "rb") as f:
                yield os.path.basename(p), f.read()


def to_jpgs(name, data, stem, out):
    ext = os.path.splitext(name)[1].lower()
    pages = []
    if ext == ".pdf":
        doc = pymupdf.open(stream=data, filetype="pdf")
        for k, pg in enumerate(doc):
            s = min(LONG / max(pg.rect.width, pg.rect.height), 4.0)
            fn = f"{stem}_{k + 1:02d}.jpg"
            pg.get_pixmap(matrix=pymupdf.Matrix(s, s)).save(os.path.join(out, fn), jpg_quality=88)
            pages.append(fn)
    elif ext in IMG:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        s = min(1.0, LONG / max(im.size))
        if s < 1:
            im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
        fn = f"{stem}.jpg"
        im.save(os.path.join(out, fn), quality=88)
        pages.append(fn)
    return pages


def main():
    work, srcs = sys.argv[1], sys.argv[2:]
    out = os.path.join(work, "img")
    os.makedirs(out, exist_ok=True)
    roster, by_sid = [], {}
    for name, data in items(srcs):
        sid, nm = who(name)
        key = sid or f"unk{len(roster) + 1}"
        r = by_sid.get(key)
        if not r:
            r = {"code": f"s{len(roster) + 1:02d}", "sid": sid or "", "name": nm, "files": [], "pages": [], "skipped": []}
            roster.append(r)
            by_sid[key] = r
        r["files"].append(name)
        stem = f"{r['code']}_f{len(r['files'])}"
        try:
            pg = to_jpgs(name, data, stem, out)
        except Exception as ex:  # noqa — 깨진 파일은 건너뛰고 남겨 둠
            pg = []
            r["skipped"].append(f"{name} (열지 못함: {ex})")
        if not pg and not any(name in s for s in r["skipped"]):
            r["skipped"].append(f"{name} (PDF·사진이 아니라 못 바꿈)")
        r["pages"] += pg
    json.dump(roster, open(os.path.join(work, "roster.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"학생 {len(roster)}명, 페이지 {sum(len(r['pages']) for r in roster)}장")
    for r in roster:
        note = f"  ※ 못 바꾼 파일: {'; '.join(r['skipped'])}" if r["skipped"] else ""
        print(f"{r['code']} {r['sid'] or '학번?'} {r['name'] or '이름?'} ({len(r['pages'])}p){note}")


if __name__ == "__main__":
    main()
