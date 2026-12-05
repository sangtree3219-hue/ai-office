"""매 실행 끝 자동 점검 (PROMPT.md 9절 중 기계로 볼 수 있는 것). 문제가 있으면 로그에 적고 종료코드 1."""
import re
import sys

from common import DATA, load_json, log, norm, taxonomy, today

REQUIRED = ["id", "as_of", "tier", "company", "role", "url", "area", "job_family", "deadline", "edu",
            "phd_pref", "experience", "docs", "relevance", "note", "source"]
TIERS = {"S 핵심", "A 우선", "B 검토", "C 참고"}
_T = taxonomy()                       # 직무군·분야·쓰면 안 되는 말은 sources.yaml의 taxonomy에서 읽는다
AREAS, FAMILIES, BANNED = set(_T["areas"]), set(_T["job_families"]), _T["banned_words"]


def main():
    rows = load_json(DATA / "postings.json", [])
    t, problems, keys = today(), [], {}
    for r in rows:
        rid = r.get("id", "?")
        for f in REQUIRED:
            if not str(r.get(f, "")).strip():
                problems.append(f"{rid}: {f} 비어 있음")
        if r.get("tier") not in TIERS:
            problems.append(f"{rid}: tier 값 '{r.get('tier')}'")
        if not any(str(r.get("area", "")).startswith(a) for a in AREAS):
            problems.append(f"{rid}: area 대분류가 목록에 없음 '{r.get('area')}'")
        if r.get("job_family") not in FAMILIES:
            problems.append(f"{rid}: job_family 값 '{r.get('job_family')}'")
        dl = str(r.get("deadline", ""))
        if re.match(r"^\d{4}-\d{2}-\d{2}$", dl):
            if dl < t:
                problems.append(f"{rid}: 마감 지난 행({dl})")
        elif dl not in ("상시", "채용시"):
            problems.append(f"{rid}: deadline 형식 '{dl}'")
        if not str(r.get("url", "")).startswith("https://"):
            problems.append(f"{rid}: url이 https://로 시작하지 않음")
        for w in BANNED:
            if w in str(r.get("relevance", "")) + str(r.get("note", "")):
                problems.append(f"{rid}: 쓰면 안 되는 표현 '{w}'")
        k = norm(r.get("company")) + "|" + norm(re.sub(r"\(.*?\)", "", str(r.get("role", ""))))
        if k in keys:
            problems.append(f"{rid}: {keys[k]}와 같은 회사·직무(중복)")
        keys[k] = rid
    if problems:
        log(f"자동 점검: 문제 {len(problems)}건")
        for p in problems[:40]:
            log("  - " + p)
        sys.exit(1)
    log(f"자동 점검: {len(rows)}행 모두 통과")


if __name__ == "__main__":
    main()
