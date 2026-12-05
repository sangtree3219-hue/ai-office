"""표(postings.json)에 이미 들어 있는 겹친 행을 지금 합친다. 평소에는 merge.py가 실행마다 같은 일을 한다.
사용: python scripts/dedupe_now.py [--dry]
"""
import sys

from common import DATA, load_json, log, save_json, today
from merge import dedupe_cross

t = today()
rows = load_json(DATA / "postings.json", [])
keep, pairs = dedupe_cross(rows, f"{int(t[5:7])}/{int(t[8:10])}")
for best, low in pairs:
    print(f"남김 {best['id']} [{best['tier']}] {best['company']} | {best['role'][:50]}\n  지움 {low['id']} [{low['tier']}] {low['source']}")
if "--dry" not in sys.argv and pairs:
    arch = DATA / "archive" / f"{t[:7]}.json"
    old = load_json(arch, [])
    save_json(arch, old + [{**low, "removed_on": t, "removed_why": "다른 소스의 같은 공고와 합침"} for _, low in pairs])
    save_json(DATA / "postings.json", keep)
    log(f"겹친 행 합침: {len(pairs)}쌍 → 표 {len(keep)}행")
