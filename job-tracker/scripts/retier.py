"""기준(criteria.md)이 바뀌었을 때, 표에 있는 공고의 등급만 다시 판정한다.

보관해 둔 원문(data/work/details.json)을 classify.py와 같은 방식으로 다시 읽히고, postings.json의 tier만 바꾼다.
사용: python scripts/retier.py --tiers A        (A 등급 행만 다시 판정)
"""
import argparse
import pathlib

from classify import TIERS, build_prompt, parse_json, run_claude
from common import DATA, WORK, claude_conf, load_json, log, raw_root, save_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiers", default="A", help="다시 볼 등급 첫 글자들. 예: A 또는 AB")
    args = ap.parse_args()
    conf, cache = claude_conf(), raw_root()
    rows = load_json(DATA / "postings.json", [])
    det = {x["id"]: x for x in load_json(WORK / "details.json", {}).get("items", [])}
    todo = [r for r in rows if r["tier"][0] in args.tiers and r["id"] in det]
    missing = [r["id"] for r in rows if r["tier"][0] in args.tiers and r["id"] not in det]
    by_id = {r["id"]: r for r in rows}
    seen = load_json(DATA / "seen.json", {})
    size, changed = conf.get("batch_size", 6), []
    for i in range(0, len(todo), size):
        batch = [det[r["id"]] for r in todo[i:i + size]]
        try:
            res = parse_json(run_claude(build_prompt(batch), conf, cache)).get("results", [])
        except Exception as e:
            log(f"재판정 묶음 {i // size + 1} 실패: {e}")
            continue
        for r in res:
            row = by_id.get(r.get("id"))
            if not row or not r.get("include") or r.get("tier") not in TIERS:
                continue
            if row["tier"][0] == "A" and r["tier"][0] not in "SA":   # A 재판정은 S로 올리기만 한다(직무를 달리 골라 내려가는 것 방지)
                continue
            if r["tier"] != row["tier"]:
                changed.append(f"{row['company']} | {row['role'][:30]}: {row['tier']} → {r['tier']} ({r.get('basis', '')})")
                row["tier"] = r["tier"]
                if r.get("edu", "").startswith(("학사", "석사", "박사")):
                    row["edu"] = r["edu"]
                seen[row["id"]] = r["tier"]
    save_json(DATA / "postings.json", rows)
    save_json(DATA / "seen.json", seen)
    log(f"등급 재판정: {len(todo)}건 확인, {len(changed)}건 변경" + (f", 원문 없음 {len(missing)}건" if missing else ""))
    for c in changed:
        log("  - " + c)


if __name__ == "__main__":
    main()
