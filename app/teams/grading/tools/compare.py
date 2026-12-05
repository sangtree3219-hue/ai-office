"""A·B 두 채점 비교 (채점팀 공용)
사용: python -P compare.py <작업 폴더>
읽는 것: items.json {"항목 코드": 배점}, roster.json, gA/*.json, gB/*.json (학생별 객체 배열)
쓰는 것: compare.json (어긋난 칸·빠진 학생·배점 초과) + 화면에 요약
"""
import glob
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
W = sys.argv[1]
ITEMS = json.load(open(os.path.join(W, "items.json"), encoding="utf-8"))
roster = json.load(open(os.path.join(W, "roster.json"), encoding="utf-8"))


def load(d):
    out = {}
    for f in sorted(glob.glob(os.path.join(W, d, "*.json"))):
        for r in json.load(open(f, encoding="utf-8")):
            out[r["code"]] = r
    return out


A, B = load("gA"), load("gB")
diffs, problems, agree, total = [], [], 0, 0
for r in roster:
    c = r["code"]
    a, b = A.get(c), B.get(c)
    if not a or not b:
        problems.append(f"{c} {r['name']}: 채점 없음 (A={'있음' if a else '없음'}, B={'있음' if b else '없음'})")
        continue
    for k, mx in ITEMS.items():
        va, vb = a["items"].get(k), b["items"].get(k)
        total += 1
        if va is None or vb is None or va > mx or vb > mx or va < 0 or vb < 0:
            problems.append(f"{c} {k}: 이상한 값 A={va} B={vb} (배점 {mx})")
        if va == vb:
            agree += 1
        else:
            diffs.append({"code": c, "name": r["name"], "item": k, "A": va, "B": vb})
    for g, x in (("A", a), ("B", b)):
        s = sum(v for v in x["items"].values() if isinstance(v, (int, float)))
        if s != x.get("total"):
            problems.append(f"{c}: {g} 총점 {x.get('total')} ≠ 항목 합 {s}")
flags = [{"code": c, "who": g, **f} for g, D in (("A", A), ("B", B)) for c, x in D.items() for f in x.get("flags", [])]
res = {"cells": total, "agree": agree, "rate": round(agree / max(total, 1) * 100, 1),
       "diffs": diffs, "problems": problems, "flags": flags}
json.dump(res, open(os.path.join(W, "compare.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"칸 {total}개 중 {agree}개 일치 ({res['rate']}%), 어긋난 칸 {len(diffs)}개 · 학생 {len({d['code'] for d in diffs})}명, "
      f"확인 표시 {len(flags)}개, 문제 {len(problems)}개")
for p in problems:
    print("문제:", p)
for d in diffs:
    print(f"어긋남: {d['code']} {d['name']} {d['item']} A={d['A']} B={d['B']}")
