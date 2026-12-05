"""① 바이오스펙테이터 bioJOB 게시판 목록 수집 → data/work/candidates_biospectator.json

게시판이 작아서(쪽당 10여 건) 키워드 검색 없이 진행 중 공고를 앞쪽부터 읽는다.
robots.txt 확인(2026-11-20): User-agent * 는 /include/, /popup/, /common/ 만 막음. AI 수집기 차단 문구 없음.
사용: python scripts/collect_biospectator.py [--pages N]
"""
import argparse
import re

from bs4 import BeautifulSoup

from common import Blocked, Polite, WORK, load_yaml, log, save_json, today

BASE = "https://www.biospectator.com"
LIST = BASE + "/section/job_list"


def clean(node):
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)) if node else ""


def row_of(no, title, company, raw, dl, status, conds):
    return {"id": "bs" + no, "title": title, "company": company, "deadline_raw": raw,
            "deadline": dl.group(1) if dl else ("상시" if "상시" in status else "채용시"),
            "conditions": [x for x in conds if x], "sector": "", "posted": "",
            "source": "바이오스펙테이터", "url": f"{BASE}/view/job_view?NTC_ID={no}",
            "open": "진행" in status, "matched": [], "always_read": True}


def parse_list(html):
    soup = BeautifulSoup(html, "lxml")
    out = []
    for li in soup.select(".job-top3 li"):       # 맨 위 강조 공고 3건(아래 표에는 없다)
        a = li.select_one("a[href*=NTC_ID]")
        m = re.search(r"NTC_ID=(\d+)", a["href"]) if a else None
        if not m:
            continue
        dl = re.search(r"(\d{4}-\d{2}-\d{2})", clean(li.select_one(".date")))
        out.append(row_of(m.group(1), clean(li.select_one(".txt")), clean(li.select_one(".tit")),
                          clean(li.select_one(".job-status")), dl, clean(li.select_one(".ico")),
                          [clean(li.select_one(".career")), clean(li.select_one(".school"))]))
    for tr in soup.select("tr.lst-table"):
        a = tr.select_one("td.tit a[href*=NTC_ID]")
        m = re.search(r"NTC_ID=(\d+)", a["href"]) if a else None
        if not m:
            continue
        dl = re.search(r"(\d{4}-\d{2}-\d{2})", clean(tr.select_one(".date")))
        out.append(row_of(m.group(1), clean(a), clean(tr.select_one("td.company")),
                          clean(tr.select_one(".job-status")), dl, clean(tr.select_one(".ico")),
                          [clean(tr.select_one(".career")), clean(tr.select_one(".school"))]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=0)
    args = ap.parse_args()
    src = load_yaml("sources.yaml")
    conf = src["bio_specialized"]["biospectator"]
    path = WORK / "candidates_biospectator.json"
    if not conf.get("enabled"):
        log("바이오스펙테이터: 꺼져 있음")
        save_json(path, {"date": today(), "stats": {}, "items": []})
        return
    pages = args.pages or conf.get("pages", 3)
    d = src["defaults"]
    web = Polite(conf.get("request_interval_sec", d["request_interval_sec"]),
                 conf.get("daily_request_cap", d["daily_request_cap"]))
    found, stats = {}, {"pages": 0, "rows": 0, "open": 0, "blocked": ""}
    try:
        for page in range(1, pages + 1):
            r = web.get(LIST, params={"page": f"{page:02d}"} if page > 1 else None)
            rows = parse_list(r.text)
            stats["pages"] += 1
            stats["rows"] += len(rows)
            for row in rows:
                if row.pop("open"):
                    found.setdefault(row["id"], row)
            if not rows or not any(x["id"] in found for x in rows):   # 진행 중 공고가 없는 쪽이면 그 뒤는 마감분
                break
    except Blocked as e:
        stats["blocked"] = str(e)
        log(f"바이오스펙테이터 목록 수집 중단: {e}")
    stats["open"] = len(found)
    save_json(path, {"date": today(), "stats": stats, "requests": web.count, "items": list(found.values())})
    log(f"바이오스펙테이터 목록: {stats['pages']}쪽 {stats['rows']}건 → 진행 중 {len(found)}건 (요청 {web.count}회)")


if __name__ == "__main__":
    main()
