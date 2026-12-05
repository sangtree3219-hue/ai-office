"""②③ 새 공고만 남기고 키워드 점수로 후보를 추린다 → data/work/scored.json

- 이미 본 공고(seen.json)와 표에 있는 공고(postings.json)는 뺀다.
- 제목·업종·조건 문구에 든 키워드로 점수를 매긴다(가중치는 sources.yaml).
- 목록만으로 알 수 있는 제외 조건(학력무관, 제외 직무)을 먼저 적용한다.
"""
import glob
import re

from common import DATA, WORK, load_json, load_yaml, log, save_json


def has(text, word):
    """짧은 영문 약어(GC, QC, AI, BD …)는 낱말 경계로, 나머지는 포함 여부로 본다."""
    if re.fullmatch(r"[A-Za-z0-9&\-]{1,4}", word):
        return re.search(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text, re.I) is not None
    return word.lower() in text.lower()


def main():
    src = load_yaml("sources.yaml")
    kw = load_yaml("keywords.yaml")
    w, flt, sc = src["scoring"]["weights"], src["filters"], src["scoring"]
    targets = set()
    for group, rows in load_yaml("companies.yaml").items():
        if group == "excluded":
            continue
        for row in rows:
            if row.get("tier"):
                targets.update(n.replace(" ", "") for n in (row.get("covers") or [row["name"]]))

    seen = load_json(DATA / "seen.json", {})
    have = {p["id"] for p in load_json(DATA / "postings.json", [])}
    items = []
    for path in glob.glob(str(WORK / "candidates_*.json")):
        items += load_json(path, {}).get("items", [])

    kept, dropped = [], {"이미 봄": 0, "학력무관": 0, "박사 필수": 0, "제외 직무": 0, "점수 미달": 0}
    uniq = {}
    for it in items:                             # 같은 공고가 두 소스 목록에 있으면 먼저 읽은 것 하나만
        uniq.setdefault(it["id"], it)
    items = list(uniq.values())
    for it in items:
        # 점수 미달로 넘긴 공고는 키워드가 바뀌면 다시 채점한다(나머지 사유는 그대로 건너뜀)
        if it["id"] in have or (it["id"] in seen and not str(seen[it["id"]]).startswith("점수")):
            dropped["이미 봄"] += 1
            continue
        cond = " ".join(it.get("conditions", []))
        title = it["title"]
        if "학력무관" in cond and flt["min_education"]:
            dropped["학력무관"] += 1
            seen[it["id"]] = "학력무관"
            continue
        if flt.get("exclude_phd_required") and "박사" in it.get("conditions", []):
            dropped["박사 필수"] += 1
            seen[it["id"]] = "박사 필수"
            continue
        text = f"{title} {it.get('sector', '')}"
        hits = {g: [k for k in kw[g] if has(text, k)] for g in ("core", "adjacent", "common", "negative")}
        for g in ("core", "adjacent"):           # '제제'와 '제제연구'처럼 겹치는 키워드는 긴 것 하나만 센다
            hits[g] = [k for k in hits[g] if not any(k != o and k in o for o in hits[g])]
        score = sum(w[g] * len(hits[g]) for g in hits)
        if it["company"].replace(" ", "") in targets or any(t in it["company"].replace(" ", "") for t in targets):
            score += sc.get("target_company_bonus", 0)
            hits["target"] = True
        if any(has(title, r) for r in flt["exclude_roles"]) and not hits["core"]:
            dropped["제외 직무"] += 1
            seen[it["id"]] = "제외 직무"
            continue
        it["score"], it["hits"] = score, hits
        if score < sc["detail_fetch_min_score"] and not it.get("always_read"):   # 작은 전문 게시판은 제목이 짧아 점수 컷을 적용하지 않는다
            dropped["점수 미달"] += 1
            seen[it["id"]] = f"점수 {score}"
            continue
        kept.append(it)

    kept.sort(key=lambda x: -x["score"])
    save_json(WORK / "scored.json", {"items": kept, "dropped": dropped, "total": len(items)})
    save_json(DATA / "seen.json", seen)
    log(f"점수화: 목록 {len(items)}건 → 후보 {len(kept)}건 (컷 {sc['detail_fetch_min_score']}점). 제외 {dropped}")


if __name__ == "__main__":
    main()
