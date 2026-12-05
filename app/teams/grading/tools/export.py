"""최종 점수 → 엑셀 + LMS 입력용 목록 (채점팀 공용)
사용: python -P export.py <작업 폴더> <결과 엑셀 경로>
읽는 것: items.json, final.json
  final.json = {"title": "HW3", "rules": ["채점 규칙 한 줄", ...], "agree": "A·B 일치 설명",
                "students": [{"code","sid","name","items":{항목:점수},"total","ded":["항목: 이유 (위치)"],
                              "flags":["확인할 것"],"comment":"학생에게 남길 말(없으면 빈칸)"}]}
쓰는 것: 엑셀(점수표·세부점수·감점내역·확인필요·채점규칙) — 같은 이름이 있으면 _2, _3 … 로 새로 만듦(덮어쓰지 않음)
        작업 폴더/lms.json = [[학번, 총점, 코멘트], ...]
"""
import json
import os
import re
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

sys.stdout.reconfigure(encoding="utf-8")
W, OUT = sys.argv[1], sys.argv[2]
ITEMS = json.load(open(os.path.join(W, "items.json"), encoding="utf-8"))
F = json.load(open(os.path.join(W, "final.json"), encoding="utf-8"))
rows = F["students"]


def prob(k):   # "3a-1" → "3"
    return re.match(r"\d+", k).group(0) if re.match(r"\d+", k) else k.split("-")[0]


PROBS = list(dict.fromkeys(prob(k) for k in ITEMS))
PMAX = {p: sum(v for k, v in ITEMS.items() if prob(k) == p) for p in PROBS}
bad = []
for r in rows:
    s = sum(r["items"].get(k, 0) for k in ITEMS)
    if s != r["total"]:
        bad.append(f"{r['code']} 총점 {r['total']} ≠ 항목 합 {s}")
    for k, v in r["items"].items():
        if k in ITEMS and not 0 <= v <= ITEMS[k]:
            bad.append(f"{r['code']} {k}={v} (배점 {ITEMS[k]})")
if bad:
    print("멈춤 — 점수 오류:\n" + "\n".join(bad))
    sys.exit(1)

base, ext = os.path.splitext(OUT)
k = 2
while os.path.exists(OUT):
    OUT = f"{base}_{k}{ext}"
    k += 1
YEL = PatternFill("solid", fgColor="FFF2CC")
wb = Workbook()
ws = wb.active
ws.title = "점수표"
ws.append(["번호", "학번", "이름"] + [f"{p}번 ({PMAX[p]})" for p in PROBS] + [f"총점 ({sum(ITEMS.values())})", "코멘트"])
full = sum(ITEMS.values())
for i, r in enumerate(rows, 1):
    ps = [sum(v for k2, v in r["items"].items() if prob(k2) == p) for p in PROBS]
    ws.append([i, r["sid"], r["name"], *ps, r["total"], r.get("comment", "")])
    if r["total"] < full or r.get("comment"):
        for c in ws[ws.max_row]:
            c.fill = YEL
for row in ws.iter_rows(min_row=2):
    row[-1].alignment = Alignment(wrap_text=True, vertical="top")
w2 = wb.create_sheet("세부점수")
w2.append(["학번", "이름"] + [f"{k} ({v})" for k, v in ITEMS.items()] + ["총점"])
for r in rows:
    w2.append([r["sid"], r["name"]] + [r["items"].get(k, 0) for k in ITEMS] + [r["total"]])
w3 = wb.create_sheet("감점내역")
w3.append(["학번", "이름", "총점", "감점 항목·이유·위치"])
for r in rows:
    for d in r.get("ded", []):
        w3.append([r["sid"], r["name"], r["total"], d])
w4 = wb.create_sheet("확인필요")
w4.append(["학번", "이름", "사장님이 볼 것"])
for r in rows:
    for f in dict.fromkeys(r.get("flags", [])):
        w4.append([r["sid"], r["name"], f])
w5 = wb.create_sheet("채점규칙")
for line in F.get("rules", []) + ([F["agree"]] if F.get("agree") else []):
    w5.append([line])
for sh in wb.worksheets:
    for c in sh[1]:
        c.font = Font(bold=True)
    for col in sh.columns:
        L = max(len(str(c.value or "")) for c in col)
        sh.column_dimensions[col[0].column_letter].width = min(max(8, L * 1.3), 100)
os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
wb.save(OUT)
json.dump([[r["sid"], r["total"], r.get("comment", "")] for r in rows], open(os.path.join(W, "lms.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=0)
ts = [r["total"] for r in rows]
print(OUT)
print(f"학생 {len(rows)}명, 평균 {sum(ts) / max(len(ts), 1):.2f}, 만점 {ts.count(full)}명, 코멘트 {sum(1 for r in rows if r.get('comment'))}명")
