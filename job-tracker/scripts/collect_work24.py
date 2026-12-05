"""① 고용24 목록 수집: 키워드 상세검색 → data/work/candidates_work24.json

고용24는 자체 공고 말고도 사람인·인크루트·캐치·공채속보·i-ONE JOB 공고를 함께 보여 준다.
  - 제공처가 사람인(CSI)인 행은 번호가 사람인 공고번호와 같다 → id를 sr…로 적어 사람인 공고와 한 건으로 다룬다.
  - 나머지는 id = w24 + 제공처코드 + 번호, 원문은 고용24 상세 페이지에서 읽는다.
robots.txt 확인(2026-11-20): /wk/ 경로는 막혀 있지 않음(막힌 곳: /cm/common/, /sa/, /ei/, 통합검색 POST).
공식 Open API는 인증키 신청(회원 가입·승인)이 필요해 쓰지 않았다. 키가 생기면 이 파일을 API 호출로 바꾼다.
사용: python scripts/collect_work24.py [--max-keywords N] [--pages N]
"""
import argparse
import re

from bs4 import BeautifulSoup

from common import company_names, Blocked, Polite, WORK, load_yaml, log, save_json, today

BASE = "https://www.work24.go.kr"
SEARCH = BASE + "/wk/a/b/1200/retriveDtlEmpSrchList.do"
LINK = re.compile(r"empDetailAuthView\.do\?wantedAuthNo=([\w-]+)&infoTypeCd=(\w+)&infoTypeGroup=(\w+)")
PROVIDERS = {"CSI": "사람인", "CIN": "인크루트", "CAT": "캐치", "OEW": "공채속보", "IBK": "i-ONE JOB",
             "VALIDATION": "고용24"}
PER_PAGE = 50


def parse_list(html):
    soup = BeautifulSoup(html, "lxml")
    out = []
    for tr in soup.select("tr[id^=list]"):
        a = tr.select_one("a[data-emp-detail]")
        m = LINK.search(a.get("href", "")) if a else None
        if not m:
            continue
        no, cd, group = m.groups()
        corp = tr.select_one("a.cp_name") or tr.select_one(".cp_name")
        lines = [re.sub(r"\s+", " ", x) for x in tr.get_text("\n", strip=True).split("\n")]
        text = " ".join(lines)
        dl = re.search(r"마감일\s*:\s*(\d{4}-\d{2}-\d{2})", text)
        posted = re.search(r"등록일\s*:\s*(\d{4}-\d{2}-\d{2})", text)
        cond_text = text.split("요약보기", 1)[-1].split("마감일", 1)[0]
        edu = re.search(r"(학력무관|고졸[^ ]*|대졸\([^)]*\)|석사|박사)(\s*~\s*(대졸\([^)]*\)|석사|박사))?", cond_text)
        career = re.search(r"(경력무관|관계없음|신입|경력\s*\d+년[^ ]*|경력)", cond_text)
        conditions = [x for x in [career.group(0) if career else "", edu.group(0) if edu else ""] if x]
        title = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        row = {
            "title": title,
            "company": re.sub(r"\s+", " ", corp.get_text(" ", strip=True)) if corp else "",
            "deadline_raw": dl.group(1) if dl else cond_text[-40:],
            "deadline": dl.group(1) if dl else ("상시" if "상시" in text else "채용시"),
            "conditions": conditions,
            "sector": "",
            "posted": posted.group(1) if posted else "",
        }
        if cd == "CSI":                          # 사람인 제공 공고 → 사람인 공고로 다룬다
            row.update(id="sr" + no, source="사람인",
                       url=f"https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx={no}")
        else:
            logo = tr.select_one("span.logo_wrap img")
            prov = (logo.get("alt", "") if logo else "").replace("정보제공처", "").strip() or PROVIDERS.get(cd, cd)
            row.update(id=f"w24{cd}{no}", source="고용24" if cd == "VALIDATION" else f"고용24({prov})",
                       url=f"{BASE}/wk/a/b/1500/empDetailAuthView.do?wantedAuthNo={no}&infoTypeCd={cd}&infoTypeGroup={group}")
        out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-keywords", type=int, default=0)
    ap.add_argument("--pages", type=int, default=0)
    args = ap.parse_args()
    src = load_yaml("sources.yaml")
    conf = src["portals"]["work24"]
    if not conf.get("enabled"):
        log("고용24: 꺼져 있음")
        save_json(WORK / "candidates_work24.json", {"date": today(), "stats": {}, "items": []})
        return
    kw = load_yaml("keywords.yaml")
    keywords = list(kw["core"]) + list(kw["adjacent"])
    if args.max_keywords:
        keywords = keywords[:args.max_keywords]
    pages = args.pages or conf.get("queries", {}).get("keywords_pages", 2)
    d = src["defaults"]
    web = Polite(conf.get("request_interval_sec", d["request_interval_sec"]),
                 conf.get("daily_request_cap", d["daily_request_cap"]))
    found, stats = {}, {"keywords": 0, "pages": 0, "rows": 0, "blocked": "", "by_provider": {}}
    try:
        for word in keywords:
            for page in range(1, pages + 1):
                r = web.get(SEARCH, params={"srcKeyword": word, "keyword": word, "resultCnt": PER_PAGE,
                                            "sortField": "DATE", "sortOrderBy": "DESC", "pageIndex": page})
                rows = parse_list(r.text)
                stats["pages"] += 1
                stats["rows"] += len(rows)
                for row in rows:
                    cur = found.setdefault(row["id"], row)
                    cur.setdefault("matched", [])
                    if word not in cur["matched"]:
                        cur["matched"].append(word)
                if len(rows) < PER_PAGE - 5:     # 광고 행 때문에 50건보다 조금 적게 올 수 있다
                    break
            stats["keywords"] += 1
            if stats["keywords"] % 10 == 0:      # 앱 화면에 진행 상황이 보이게
                log(f"고용24 진행: 키워드 {stats['keywords']}/{len(keywords)}종 (요청 {web.count}회)")
        if not args.max_keywords:               # 채용 사이트를 직접 못 읽는 회사는 회사명으로도 찾아 전부 읽는다
            stats["companies"] = 0
            for name, no_direct in company_names():
                if not no_direct:
                    continue
                r = web.get(SEARCH, params={"srcKeyword": name, "keyword": name, "resultCnt": PER_PAGE,
                                            "sortField": "DATE", "sortOrderBy": "DESC", "pageIndex": 1})
                stats["pages"] += 1
                for row in parse_list(r.text):
                    if name.replace(" ", "") not in row["company"].replace(" ", ""):
                        continue
                    stats["rows"] += 1
                    cur = found.setdefault(row["id"], row)
                    cur["always_read"] = True
                    cur.setdefault("matched", [])
                    if name not in cur["matched"]:
                        cur["matched"].append(name)
                stats["companies"] += 1
    except Blocked as e:
        stats["blocked"] = str(e)
        log(f"고용24 목록 수집 중단: {e}")
    for row in found.values():
        name = row["source"]
        stats["by_provider"][name] = stats["by_provider"].get(name, 0) + 1
    save_json(WORK / "candidates_work24.json",
              {"date": today(), "stats": stats, "requests": web.count, "items": list(found.values())})
    log(f"고용24 목록: 키워드 {stats['keywords']}/{len(keywords)}종, {stats['pages']}쪽 {stats['rows']}건 → "
        f"고유 {len(found)}건 {stats['by_provider']} (요청 {web.count}회)")


if __name__ == "__main__":
    main()
