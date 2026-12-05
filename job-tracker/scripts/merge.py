"""⑦⑧⑨ 기존 표와 병합, 기존 행 재확인, 저장, 점검 기록 작성.

- 중복: 같은 회사 + 같은 직무 → 한 행으로 합치고 source에 모두 적는다.
- 재공고: 같은 회사·직무가 새 번호로 올라오면 행은 두고 URL·마감일만 바꾼다.
- 삭제: 마감 경과 / 조기 마감(원문에서 마감 표시) / 사이트에서 내려감 → data/archive/로 옮긴다.
- 마감일 변경: 갱신하고 건수를 적는다.
사용: python scripts/merge.py [--no-recheck] [--recheck-limit N]
"""
import argparse
import datetime as dt
import difflib
import re

from bs4 import BeautifulSoup

from common import Blocked, DATA, Polite, WORK, load_json, load_yaml, log, norm, save_json, today

AJAX = "https://www.saramin.co.kr/zf_user/jobs/relay/view-ajax"
PUBLIC = ["id", "as_of", "tier", "company", "role", "url", "area", "job_family", "deadline", "edu",
          "phd_pref", "experience", "docs", "relevance", "note", "source"]


def key(row):
    return norm(row["company"]) + "|" + norm(re.sub(r"\(.*?\)", "", row["role"]))


def is_date(s):
    return bool(re.match(r"^\d{4}-\d{2}-\d{2}$", str(s or "")))


def recheck_saramin(web, row):
    """기존 행의 원문을 다시 열어 (상태, 새 마감일)을 돌려준다. 상태: ok / closed / gone"""
    rec = row["id"][2:]
    r = web.post(AJAX, data={"rec_idx": rec, "rec_seq": 0, "view_type": "search"},
                 headers={"Referer": row["url"], "X-Requested-With": "XMLHttpRequest"})
    soup = BeautifulSoup(r.text, "lxml")
    howto = soup.select_one(".jv_howto")
    if r.status_code == 404 or not soup.select_one(".jv_summary"):
        return "gone", ""
    text = howto.get_text(" ") if howto else ""
    if "접수마감" in text or "마감된 공고" in soup.get_text(" "):
        return "closed", ""
    m = re.search(r"마감일\s*(\d{4})\.(\d{2})\.(\d{2})", text)
    return "ok", "-".join(m.groups()) if m else ""


def recheck_work24(web, row):
    r = web.get(row["url"])
    text = BeautifulSoup(r.text, "lxml").get_text(" ")
    if r.status_code == 404 or "모집요강" not in text:
        return "gone", ""
    if "마감된 채용" in text or "채용이 마감" in text:
        return "closed", ""
    m = re.search(r"접수 기간\s*[\d.]+\s*\([^)]*\)\s*~\s*(\d{4})\.(\d{2})\.(\d{2})", text)
    return "ok", "-".join(m.groups()) if m else ""


def recheck_bs(web, row):
    r = web.get(row["url"])
    text = re.sub(r"\s+", " ", BeautifulSoup(r.text, "lxml").get_text(" "))
    if r.status_code == 404 or "상세내용" not in text:
        return "gone", ""
    if re.search(r"마감일 [\d-]* ?마감(?!일)", text):
        return "closed", ""
    m = re.search(r"마감일 (\d{4}-\d{2}-\d{2})", text)
    return "ok", m.group(1) if m else ""


def recheck_sk(web, row):
    r = web.get(row["url"])
    text = re.sub(r"\s+", " ", BeautifulSoup(r.text, "lxml").get_text(" "))
    if r.status_code == 404 or "지원 기간" not in text:
        return "gone", ""
    if "지원하기" not in text:
        return "closed", ""
    m = re.search(r"지원 기간 [^~]*~\s*(\d{4})년 (\d{2})월 (\d{2})일", text)
    return "ok", "-".join(m.groups()) if m else ""


RECHECK = {"sr": recheck_saramin, "w24": recheck_work24, "bs": recheck_bs, "skc": recheck_sk}


def src_rank(row):
    """원문에 가까운 순서: 회사 사이트 > 사람인 > 전문 게시판 > 고용24(다른 곳 공고를 요약해 보여 줌)."""
    i = row["id"]
    return 3 if i.startswith("w24") else 2 if i.startswith("bs") else 1 if i.startswith("sr") else 0


def dedupe_cross(rows, md):
    """다른 소스에 올라온 같은 공고를 한 행으로 합친다.
    조건: 회사 이름이 같거나 한쪽이 다른 쪽을 포함 + 마감일 같음 + 괄호 앞 직무 이름이 거의 같음.
    원문에 가까운 소스의 행을 남기고(등급도 그 행 것), 지운 행의 소스·등급은 note에 적는다."""
    def head(r):
        return norm(re.sub(r"\(.*", "", r["role"]))

    def toks(r):
        return set(re.findall(r"[0-9a-z가-힣]{2,}", r["role"].lower()))

    def same_company(a, b):
        ca, cb = norm(a["company"]), norm(b["company"])
        return ca == cb or (min(len(ca), len(cb)) >= 3 and (ca in cb or cb in ca))

    def kind(r):                                 # 신입 공고와 경력 공고는 같은 이름이어도 다른 공고다
        for text in (r["role"], str(r.get("experience", ""))[:8]):
            if "신입" in text and "경력" not in text:
                return "신입"
            if "경력" in text and "신입" not in text and "무관" not in text:
                return "경력"
        return ""

    def family(r):                               # sr / skc / w24CAT 처럼 소스(제공처)까지
        return re.match(r"w24[A-Z]+|[a-z]+", r["id"]).group(0)

    def same_job(a, b):
        ha, hb = sorted((head(a), head(b)), key=len)
        return difflib.SequenceMatcher(None, ha, hb).ratio() >= 0.8 or (len(ha) >= 6 and ha in hb)

    def near(a, b):                              # 마감일: 같거나 하루 차이(제공처에 따라 하루 일찍 적힘)
        if a == b:
            return True
        if not (is_date(a) and is_date(b)):
            return False
        return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) <= 1

    def size(r):
        return len(r["role"]) + len(r["relevance"])

    gone, pairs = set(), []
    for low in sorted(rows, key=lambda r: (src_rank(r), -size(r)), reverse=True):
        if id(low) in gone:
            continue
        best, best_j = None, 0.0
        for hi in rows:
            if hi is low or id(hi) in gone or src_rank(hi) > src_rank(low):
                continue
            if src_rank(hi) == src_rank(low) and (family(hi) == family(low) or size(hi) <= size(low)):
                continue                          # 같은 소스 안의 두 행은 여기서 다루지 않는다(재공고 규칙이 따로 있음)
            if not near(hi["deadline"], low["deadline"]) or not same_company(hi, low):
                continue
            if kind(hi) and kind(low) and kind(hi) != kind(low):
                continue
            if not same_job(hi, low):
                continue
            j = len(toks(hi) & toks(low)) / max(1, len(toks(hi) | toks(low)))
            if best is None or j > best_j:
                best, best_j = hi, j
        if best is None:
            continue
        for name in low["source"].split("·"):
            if name not in best["source"].split("·"):
                best["source"] += "·" + name
        extra = "" if low["tier"] == best["tier"] else f", 그쪽 원문 기준 등급은 {low['tier']}"
        best["note"] += f" ({md} {low['source']}에 올라온 같은 공고와 합침{extra})"
        gone.add(id(low))
        pairs.append((best, low))
    return [r for r in rows if id(r) not in gone], pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-recheck", action="store_true", help="기존 행 재확인을 건너뜀")
    ap.add_argument("--recheck-limit", type=int, default=0)
    args = ap.parse_args()
    t, md = today(), dt.date.today().strftime("%m/%d")
    src = load_yaml("sources.yaml")
    postings = load_json(DATA / "postings.json", [])
    cls = load_json(WORK / "classified.json", {"rows": [], "excluded": [], "failed": [], "read": 0})
    removed = {"마감 경과": [], "조기 마감": [], "사이트에서 내려감": []}
    changed, not_reached = 0, []

    # ⑧ 기존 행 재확인 (이번에 새로 들어올 행은 방금 읽었으므로 제외)
    if not args.no_recheck and postings:
        d = src["defaults"]
        web = Polite(d["request_interval_sec"], d["daily_request_cap"])
        todo = [p for p in postings if p["id"].startswith(tuple(RECHECK))]
        skipped = len(postings) - len(todo)
        if args.recheck_limit:
            todo = todo[:args.recheck_limit]
        try:
            for p in todo:
                state, new_dl = next(f for k, f in RECHECK.items() if p["id"].startswith(k))(web, p)
                if state == "closed":
                    p["_remove"] = "조기 마감"
                elif state == "gone":
                    p["_remove"] = "사이트에서 내려감"
                else:
                    if new_dl and is_date(p["deadline"]) and new_dl != p["deadline"]:
                        p["note"] += f" ({md} 마감일 변경: {p['deadline']} → {new_dl})"
                        p["deadline"] = new_dl
                        changed += 1
                    p["as_of"] = t
        except Blocked as e:
            not_reached.append(f"기존 행 재확인 중단({e})")
        if skipped:
            not_reached.append(f"재확인 방법이 없는 소스의 기존 행 {skipped}건은 다시 열어 보지 못함(마감일로만 정리)")

    for p in postings:
        if "_remove" not in p and is_date(p["deadline"]) and p["deadline"] < t:
            p["_remove"] = "마감 경과"
    keep = []
    archive = load_json(DATA / "archive" / f"{t[:7]}.json", [])
    for p in postings:
        why = p.pop("_remove", "")
        if why:
            removed[why].append(p["company"])
            archive.append({**p, "removed_on": t, "removed_why": why})
        else:
            keep.append(p)

    # ⑦ 새 행 병합
    index = {key(p): p for p in keep}
    added, reposted, merged = [], 0, 0
    for row in cls["rows"]:
        row = {k: row.get(k, "") for k in PUBLIC}
        if is_date(row["deadline"]) and row["deadline"] < t:
            continue
        old = index.get(key(row))
        if old is None:
            keep.append(row)
            index[key(row)] = row
            added.append(row)
        elif old["id"] == row["id"]:
            old.update(row)
        elif old["source"] == row["source"]:          # 같은 곳에 새 번호 = 재공고
            old.update(id=row["id"], url=row["url"], deadline=row["deadline"], as_of=t)
            old["note"] += f" ({md} 재공고 확인: 새 공고 주소·마감일로 갱신)"
            reposted += 1
        else:                                         # 다른 곳에 같은 공고 = 합침
            names = old["source"].split("·")
            if row["source"] not in names:
                old["source"] = "·".join(names + [row["source"]])
                old["note"] += f" ({md} {old['source']} 같은 공고 합침)"
                merged += 1
            old["as_of"] = t

    keep, pairs = dedupe_cross(keep, md)          # 소스가 달라 따로 들어온 같은 공고
    merged += len(pairs)
    added = [r for r in added if any(r is k for k in keep)]
    for _, low in pairs:
        archive.append({**low, "removed_on": t, "removed_why": "다른 소스의 같은 공고와 합침"})

    save_json(DATA / "postings.json", keep)
    if archive:
        save_json(DATA / "archive" / f"{t[:7]}.json", archive)

    # ⑨ 점검 기록
    c = {x: sum(1 for r in added if r["tier"].startswith(x)) for x in "SABC"}
    a_list = ", ".join(f"{r['company']} | {r['role']}" for r in added if r["tier"][0] in "SA")
    n_removed = sum(len(v) for v in removed.values())
    parts = []
    for name in ("candidates_saramin",):
        s = load_json(WORK / f"{name}.json", {})
        if s:
            st = s["stats"]
            parts.append(f"사람인 키워드 {st['keywords']}종·회사명 {st['companies']}곳 {st['rows']}건")
            if st.get("blocked"):
                not_reached.append(f"사람인 목록 수집 중단({st['blocked']})")
    w = load_json(WORK / "candidates_work24.json", {}).get("stats") or {}
    if w:
        parts.append(f"고용24 키워드 {w['keywords']}종 {w['rows']}건(제공처별 {w['by_provider']})")
        if w.get("blocked"):
            not_reached.append(f"고용24 목록 수집 중단({w['blocked']})")
    b = load_json(WORK / "candidates_biospectator.json", {}).get("stats") or {}
    if b:
        parts.append(f"바이오스펙테이터 {b['pages']}쪽 진행 중 {b['open']}건")
        if b.get("blocked"):
            not_reached.append(f"바이오스펙테이터 목록 수집 중단({b['blocked']})")
    cs = load_json(WORK / "candidates_company_sites.json", {}).get("stats") or {}
    if cs:
        parts.append("회사 사이트 " + ", ".join(f"{k} {v['total']}건 중 대상 계열사 {v['kept']}건" for k, v in cs["sites"].items()))
        for k, v in cs["failed"].items():
            not_reached.append(f"{k} 목록 수집 실패({v})")
    scored = load_json(WORK / "scored.json", {})
    det = load_json(WORK / "details.json", {})
    parts.append(f"새 후보 {len(scored.get('items', []))}건 → 원문 수집 {len(det.get('items', []))}건 → 정독 {cls['read']}건"
                 f" (기준 밖 제외 {len(cls['excluded'])}건)")
    if det.get("blocked"):
        not_reached.append(f"원문 수집 중단({det['blocked']})")
    if det.get("requested", 0) > len(det.get("items", [])):
        not_reached.append(f"후보 {det['requested'] - len(det['items'])}건은 원문을 열지 못함")
    partial = sum(1 for x in det.get("items", []) if x.get("note"))
    if partial:
        not_reached.append(f"원문을 일부만 읽은 공고 {partial}건(이미지 장수 제한·읽기 실패)")
    if cls["failed"]:
        not_reached.append(f"분류 실패 {len(cls['failed'])}건(다음 실행에서 다시 봄)")
    all_src = {**src["portals"], **src["bio_specialized"]}
    off = [k for k, v in all_src.items() if not v.get("enabled") and not v.get("skip")]
    if off or not src["company_sites"]["enabled"]:
        not_reached.append("아직 붙이지 않은 소스: " + ", ".join(off + ([] if src["company_sites"]["enabled"] else ["회사·기관 사이트"])))
    if src["company_sites"].get("pending"):
        not_reached.append("회사·기관 사이트 중 아직 못 붙인 곳: " + src["company_sites"]["pending"])
    skipped_src = [k for k, v in all_src.items() if v.get("skip")]
    if skipped_src:
        not_reached.append("수집하지 않기로 한 소스: " + ", ".join(skipped_src))

    runs = load_json(DATA / "runs.json", [])
    date = t if not any(r["date"].startswith(t) for r in runs) else f"{t} ({sum(1 for r in runs if r['date'].startswith(t)) + 1}차)"
    runs.append({
        "date": date,
        "added": f"{len(added)}건(S {c['S']}·A {c['A']}·B {c['B']}·C {c['C']})." + (f" S·A: {a_list}." if a_list else "")
                 + f" 재공고 갱신 {reposted}건, 마감일 변경 {changed}건, 중복 합침 {merged}쌍",
        "removed": f"{n_removed}건(마감 경과 {len(removed['마감 경과'])}, 조기 마감 {len(removed['조기 마감'])}, "
                   f"사이트에서 내려감 {len(removed['사이트에서 내려감'])})"
                   + (": " + ", ".join(sum(removed.values(), [])) if n_removed else ""),
        "reached": ". ".join(parts),
        "not_reached": " / ".join(not_reached) if not_reached else "없음",
    })
    save_json(DATA / "runs.json", runs)
    save_json(WORK / "last_run.json", {"date": date, "added": [r["id"] for r in added],
                                       "removed": removed, "not_reached": not_reached})
    log(f"병합: 추가 {len(added)}건, 삭제 {n_removed}건, 재공고 {reposted}, 마감일 변경 {changed}, 합침 {merged} → 표 {len(keep)}행")


if __name__ == "__main__":
    main()
