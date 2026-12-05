"""⑤⑥ 자격 필터 + S/A/B/C 분류·연관성 작성 (Claude 헤드리스) → data/work/classified.json

근거는 profile/profile.md와 config/criteria.md 두 파일뿐이다. 두 파일을 프롬프트에 그대로 넣는다.
이미지 공고는 Claude가 Read 도구로 이미지 파일을 직접 읽는다.
호출 방식: 프롬프트는 표준 입력, --output-format json. --json-schema는 쓰지 않는다(출력이 비는 문제가 있었다).
사용: python scripts/classify.py [--limit N]
"""
import argparse
import json
import pathlib
import subprocess

from common import DATA, ROOT, WORK, claude_conf, load_json, load_yaml, log, raw_root, save_json, taxonomy, today

FIELDS = ["id", "tier", "company", "role", "area", "job_family", "deadline", "edu",
          "phd_pref", "experience", "docs", "relevance", "note"]
TIERS = {"S 핵심", "A 우선", "B 검토", "C 참고"}

INSTRUCTIONS = """너는 채용공고를 지원자 프로필과 비교해 분류하는 검토자다.
아래 [프로필]과 [분류 기준]만 근거로, [공고 목록]의 공고를 하나씩 판단해라.

절차:
1. 공고마다 요약·본문을 읽는다. "images"에 파일 경로가 있으면 Read 도구로 그 이미지를 전부 읽어 본문으로 삼는다.
   (공고문이 이미지인 경우가 많다. 이미지를 읽지 않고 판단하지 마라.)
2. [분류 기준] 2절의 '넣지 않는 공고'에 해당하면 include=false와 reason(한 줄)만 낸다.
   여러 직무를 한꺼번에 뽑는 공고는, 프로필과 가장 가까운 직무 하나를 골라 그 직무 기준으로 판단하고 role에 그 직무를 적는다.
   가까운 직무가 없으면 include=false.
3. 넣는 공고는 [분류 기준] 1·3·4·5·6절에 따라 필드를 채운다.
   - relevance는 2~3문장: ①직무가 하는 일(공고 근거) ②프로필의 맞는 경험(기술명+수치, 1~2개) ③부족한 점.
   - 프로필에 없는 경험, 공고에 없는 내용은 쓰지 않는다. 모르면 note에 "확인 필요"로 적는다.
   - deadline은 입력의 deadline을 기본으로 쓰되, 본문에 직무별 마감일이 따로 있으면 그것을 쓴다(YYYY-MM-DD / 상시 / 채용시).
   - 원문을 다 읽지 못했으면(입력 note 참고) note 끝에 그 사실을 적는다.
4. 도구는 Read만 쓴다. 웹 검색이나 다른 파일 읽기는 하지 않는다.

출력: 설명 없이 JSON 객체 하나만 낸다. 코드펜스도 쓰지 않는다.
{"results": [
  {"id": "...", "include": true, "tier": "S 핵심|A 우선|B 검토|C 참고", "company": "...", "role": "...",
   "area": "대분류·세부", "job_family": "__FAMILIES__",
   "deadline": "...", "edu": "학사 이상…|석사 이상…|박사 이상…", "phd_pref": "...", "experience": "...",
   "docs": "...", "relevance": "...", "note": "...", "basis": "등급을 이렇게 준 이유 한 줄"},
  {"id": "...", "include": false, "reason": "..."}
]}
"""


def parse_json(text):
    """모델이 앞뒤에 말을 붙여도 바깥 { }만 잘라 읽는다."""
    t = str(text or "")
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("JSON 객체를 찾지 못함: " + t[:200])
    return json.loads(t[a:b + 1])


def run_claude(prompt, conf, add_dir):
    args = [conf["exe"], *conf["args"], "--model", conf["model"],
            "--allowedTools", "Read", "--add-dir", str(add_dir)]
    p = subprocess.run(args, input=prompt.encode("utf-8"), capture_output=True,
                       timeout=conf["timeout_sec"], cwd=str(add_dir))
    out = p.stdout.decode("utf-8", "replace")
    if not out.strip():
        raise RuntimeError(f"claude 출력 없음(종료코드 {p.returncode}): {p.stderr.decode('utf-8', 'replace')[:300]}")
    env = json.loads(out)
    if env.get("is_error"):
        raise RuntimeError("claude 오류: " + str(env.get("result"))[:300])
    return env.get("result", "")


def build_prompt(batch):
    profile = (ROOT / "profile" / "profile.md").read_text(encoding="utf-8")
    criteria = (ROOT / "config" / "criteria.md").read_text(encoding="utf-8")
    slim = [{
        "id": it["id"], "company": it["company"], "title": it["title"],
        "list_conditions": it.get("conditions", []), "sector": it.get("sector", ""),
        "deadline": it.get("deadline", ""), "source": it.get("source", ""),
        "summary": it.get("summary", ""), "howto": it.get("howto", ""),
        "body": it.get("body", ""), "images": it.get("images", []), "note": it.get("note", ""),
    } for it in batch]
    inst = INSTRUCTIONS.replace("__FAMILIES__", "|".join(taxonomy()["job_families"]))
    return (f"{inst}\n오늘 날짜: {today()}\n\n[프로필]\n{profile}\n\n[분류 기준]\n{criteria}\n\n"
            f"[공고 목록]\n{json.dumps(slim, ensure_ascii=False, indent=1)}\n")


def validate(row):
    """스키마를 지키는지 확인. 문제가 있으면 이유를 돌려준다."""
    for f in FIELDS:
        if not str(row.get(f, "")).strip():
            return f"필드 비어 있음: {f}"
    if row["tier"] not in TIERS:
        return f"tier 값 오류: {row['tier']}"
    if not row["edu"].startswith(("학사", "석사", "박사")):
        return f"edu 형식 오류: {row['edu']}"
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    src = load_yaml("sources.yaml")
    conf = claude_conf()
    cache = raw_root()
    items = [x for x in load_json(WORK / "details.json", {}).get("items", []) if not x.get("closed")]
    if args.limit:
        items = items[:args.limit]
    by_id = {x["id"]: x for x in items}
    size = conf.get("batch_size", 6)
    rows, excluded, failed = [], [], []
    for i in range(0, len(items), size):
        batch = items[i:i + size]
        try:
            res = parse_json(run_claude(build_prompt(batch), conf, cache)).get("results", [])
        except Exception as e:
            log(f"분류 묶음 {i // size + 1} 실패: {e}")
            failed += [x["id"] for x in batch]
            continue
        got = set()
        for r in res:
            src_it = by_id.get(r.get("id"))
            if not src_it:
                continue
            got.add(r["id"])
            if not r.get("include"):
                excluded.append({"id": r["id"], "company": src_it["company"], "title": src_it["title"],
                                 "reason": r.get("reason", "")})
                continue
            row = {f: r.get(f, "") for f in FIELDS}
            row.update(as_of=today(), url=src_it["url"], source=src_it["source"], basis=r.get("basis", ""))
            problem = validate(row)
            if problem:
                log(f"스키마 불일치로 보류 {r['id']}: {problem}")
                failed.append(r["id"])
                continue
            rows.append(row)
        failed += [x["id"] for x in batch if x["id"] not in got]
        log(f"분류 묶음 {i // size + 1}: {len(batch)}건 처리")
    save_json(WORK / "classified.json", {"rows": rows, "excluded": excluded, "failed": failed,
                                         "read": len(items)})
    # 분류를 마친 공고만 '이미 봄'으로 적는다. 실패한 공고는 다음 실행에서 다시 본다.
    seen = load_json(DATA / "seen.json", {})
    for r in rows:
        seen[r["id"]] = r["tier"]
    for e in excluded:
        seen[e["id"]] = "제외: " + e["reason"][:60]
    save_json(DATA / "seen.json", seen)
    c = {t: sum(1 for r in rows if r["tier"] == t) for t in sorted(TIERS)}
    log(f"분류: 정독 {len(items)}건 → 표에 넣음 {len(rows)}건 {c}, 제외 {len(excluded)}건, 실패 {len(failed)}건")


if __name__ == "__main__":
    main()
