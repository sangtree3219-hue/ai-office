"""① 사람인 목록 수집: 키워드 검색 + 타깃 회사명 검색 → data/work/candidates_saramin.json

사용: python scripts/collect_saramin.py [--max-keywords N] [--max-companies N] [--pages N]
robots.txt 확인(2026-11-20): /zf_user/search, /zf_user/jobs/relay/view 는 막혀 있지 않음.
"""
import argparse
import datetime as dt
import re

from bs4 import BeautifulSoup

from common import company_names, Blocked, Polite, WORK, load_yaml, log, save_json, today

SEARCH = "https://www.saramin.co.kr/zf_user/search/recruit"
VIEW = "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx={}"


def parse_deadline(raw, base=None):
    """'~ 11/22(일)' → '2026-11-22', '채용시'/'상시채용' → '채용시'/'상시'."""
    base = base or dt.date.today()
    raw = (raw or "").strip()
    if "상시" in raw:
        return "상시"
    if "채용시" in raw:
        return "채용시"
    if "오늘" in raw:
        return base.isoformat()
    if "내일" in raw:
        return (base + dt.timedelta(days=1)).isoformat()
    m = re.search(r"(\d{1,2})/(\d{1,2})", raw)
    if not m:
        return ""
    mo, d = int(m.group(1)), int(m.group(2))
    try:
        date = dt.date(base.year, mo, d)
    except ValueError:
        return ""
    if date < base - dt.timedelta(days=60):      # 해가 넘어가는 마감일
        date = dt.date(base.year + 1, mo, d)
    return date.isoformat()


def parse_list(html):
    soup = BeautifulSoup(html, "lxml")
    out = []
    for it in soup.select("div.item_recruit"):
        rec = it.get("value") or ""
        a = it.select_one("h2.job_tit a")
        if not rec or not a:
            continue
        cond = [s.get_text(" ", strip=True) for s in it.select("div.job_condition > span")]
        day = it.select_one("span.job_day")
        sector = it.select_one("div.job_sector")
        if day:
            day_text = day.get_text(" ", strip=True)
            day.extract()
        else:
            day_text = ""
        corp = it.select_one("strong.corp_name")
        date_el = it.select_one("div.job_date span.date")
        raw_deadline = date_el.get_text(" ", strip=True) if date_el else ""
        out.append({
            "id": "sr" + rec,
            "title": a.get("title") or a.get_text(" ", strip=True),
            "company": corp.get_text(" ", strip=True) if corp else "",
            "deadline_raw": raw_deadline,
            "deadline": parse_deadline(raw_deadline),
            "conditions": cond,                      # [지역, 경력, 학력, 고용형태 …]
            "sector": re.sub(r"\s+", " ", sector.get_text(" ", strip=True)) if sector else "",
            "posted": day_text,                      # '등록일 26/11/19' 또는 '수정일 …'
            "url": VIEW.format(rec),
            "source": "사람인",
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-keywords", type=int, default=0, help="시험용: 앞에서 N개 키워드만")
    ap.add_argument("--max-companies", type=int, default=0, help="시험용: 앞에서 N개 회사만")
    ap.add_argument("--pages", type=int, default=0, help="키워드당 페이지 수(기본: sources.yaml)")
    args = ap.parse_args()

    src = load_yaml("sources.yaml")
    conf = src["portals"]["saramin"]
    if not conf.get("enabled"):
        log("사람인: 꺼져 있음")
        return
    kw = load_yaml("keywords.yaml")
    keywords = list(kw["core"]) + list(kw["adjacent"])
    companies = company_names()               # [(이름, 채용 사이트를 직접 못 읽는 회사인가)]
    if args.max_keywords:
        keywords = keywords[:args.max_keywords]
    if args.max_companies:
        companies = companies[:args.max_companies]
    kpages = args.pages or conf["queries"]["keywords_pages"]
    cpages = args.pages or conf["queries"]["company_pages"]

    d = src["defaults"]
    web = Polite(conf.get("request_interval_sec", d["request_interval_sec"]),
                 conf.get("daily_request_cap", d["daily_request_cap"]))
    found, stats = {}, {"keywords": 0, "companies": 0, "pages": 0, "rows": 0, "blocked": ""}

    def search(word, pages, kind):
        for page in range(1, pages + 1):
            r = web.get(SEARCH, params={
                "searchType": "search", "searchword": word, "recruitPage": page,
                "recruitSort": "reg_dt", "recruitPageCount": 40})
            rows = parse_list(r.text)
            stats["pages"] += 1
            stats["rows"] += len(rows)
            for row in rows:
                if kind.startswith("company") and word.replace(" ", "") not in row["company"].replace(" ", ""):
                    continue                     # 회사명 검색은 그 회사 공고만
                cur = found.setdefault(row["id"], row)
                if kind == "company_all":         # 채용 사이트를 직접 못 읽는 회사: 점수와 상관없이 읽는다
                    cur["always_read"] = True
                cur.setdefault("matched", [])
                if word not in cur["matched"]:
                    cur["matched"].append(word)
            if len(rows) < 40:
                break

    try:
        for word in keywords:
            search(word, kpages, "keyword")
            stats["keywords"] += 1
            if stats["keywords"] % 10 == 0:      # 앱 화면에 진행 상황이 보이게
                log(f"사람인 진행: 키워드 {stats['keywords']}/{len(keywords)}종 (요청 {web.count}회)")
        for name, no_direct in companies:
            search(name, cpages, "company_all" if no_direct else "company")
            stats["companies"] += 1
            if stats["companies"] % 20 == 0:
                log(f"사람인 진행: 회사 {stats['companies']}/{len(companies)}곳 (요청 {web.count}회)")
    except Blocked as e:
        stats["blocked"] = str(e)
        log(f"사람인 목록 수집 중단: {e}")

    out = {"date": today(), "stats": stats, "requests": web.count, "items": list(found.values())}
    save_json(WORK / "candidates_saramin.json", out)
    log(f"사람인 목록: 키워드 {stats['keywords']}/{len(keywords)}종·회사 {stats['companies']}/{len(companies)}곳, "
        f"{stats['pages']}쪽 {stats['rows']}건 → 고유 {len(found)}건 (요청 {web.count}회)")


if __name__ == "__main__":
    main()
