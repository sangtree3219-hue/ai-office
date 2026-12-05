"""① 그룹 채용 사이트 목록 수집 → data/work/candidates_company_sites.json

지금 붙은 곳(2026-11-20 확인):
  - SK Careers  (skcareers.com)      robots.txt가 /Recruit 허용. 목록 요청 1번에 전체 공고가 온다.
  - 삼성커리어스(samsungcareers.com) robots.txt 없음(오류 응답). 목록은 쪽당 10건 안팎.
  - LG Careers  (careers.lg.com)     robots.txt 없음(화면·API 주소 모두). 목록 요청 1번에 전체 공고가 온다.
그룹 전체 공고 중 companies.yaml의 covers에 적힌 계열사 것만 남긴다(반도체·건설 등은 버림).
붙이지 않은 곳과 이유는 sources.yaml의 company_sites.blocked_platforms / pending 참고.
사용: python scripts/collect_company_sites.py
"""
import re

from bs4 import BeautifulSoup

from common import Blocked, Polite, WORK, load_yaml, log, save_json, today

SK = "https://www.skcareers.com"
SS = "https://www.samsungcareers.com"
# 그룹 사이트에서 남길 계열사는 sources.yaml의 company_sites.groups에 적는다(비워 두면 그 사이트는 건너뜀).
_G = (load_yaml("sources.yaml").get("company_sites") or {}).get("groups") or {}
SK_KEEP = tuple(_G.get("sk") or ())              # 회사 이름 앞부분. 예: SK바이오, SK케미칼
SS_KEEP = tuple(_G.get("samsung") or ())         # 예: 삼성바이오로직스, 삼성전자
LG = "https://api.careers.lg.com/rmk"
LG_KEEP = tuple(_G.get("lg") or ())              # 회사 코드. LGC 화학, LGHH 생활건강, LGE 전자, LGES 에너지솔루션, LGD 디스플레이, LGIT 이노텍, LGU 유플러스, CNS
LG_HEAD = {"Origin": "https://careers.lg.com", "Referer": "https://careers.lg.com/"}


def clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def ymd(s):
    m = re.search(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", s or "")
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else ""


def collect_sk(web):
    r = web.post(SK + "/Recruit/GetRecruitList",
                 data="sort=2&searchText=&corpCode=&jobRole=0&recruitType=&workingType=&workingRegion=",
                 headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                          "X-Requested-With": "XMLHttpRequest", "Referer": SK + "/Recruit"})
    rows = r.json().get("list", [])
    out = []
    for x in rows:
        if not x.get("corpName", "").startswith(SK_KEEP):
            continue
        out.append({"id": "skc" + x["noticeID"], "title": clean(x["title"]), "company": clean(x["corpName"]),
                    "deadline_raw": x.get("end", ""), "deadline": ymd(x.get("end")) or "채용시",
                    "conditions": [clean(x.get("recruitType")), clean(x.get("workingType"))],
                    "sector": clean(x.get("jobRole")), "posted": ymd(x.get("start")),
                    "source": "SK Careers", "url": f"{SK}/Recruit/Detail/{x['noticeID']}",
                    "matched": [], "always_read": True})
    return len(rows), out


def collect_samsung(web):
    web.get(SS + "/hr/")                          # 세션 쿠키가 있어야 목록이 열린다
    total, out, page, last = 0, [], 1, 1
    while page <= last and page <= 10:
        r = web.post(SS + "/hr/list.data",
                     data=f"currentPageNo={page}&intNo=0&strVal=&strTxt=&strKey=&strCompany=&strType=&strOrderBy=&strEntity=",
                     headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8", "Referer": SS + "/hr/"})
        soup = BeautifulSoup(r.text, "lxml")
        cnt = soup.select_one(".divCnt")
        last = int(cnt.get("data-max", 1)) if cnt else 1
        for li in soup.select("li"):
            a = li.select_one("a[data-value]")
            if not a:
                continue
            total += 1
            company = clean(li.select_one(".company").get_text()) if li.select_one(".company") else ""
            if not company.startswith(SS_KEEP):
                continue
            no = a["data-value"].replace(",", "")
            period = clean(li.select_one(".period").get_text()) if li.select_one(".period") else ""
            flags = [clean(f.get_text()) for f in li.select(".flag.grey")]
            kind = clean(li.select_one(".info span").get_text()) if li.select_one(".info span") else ""
            out.append({"id": "ssc" + no, "title": clean(li.select_one(".title").get_text()), "company": company,
                        "deadline_raw": period, "deadline": ymd(period.split("~")[-1]) or "채용시",
                        "conditions": [kind], "sector": " ".join(flags), "posted": ymd(period.split("~")[0]),
                        "source": "삼성커리어스", "url": f"{SS}/hr/?no={no}",
                        "list_body": f"{company} | 모집 구분: {kind} | 접수 기간: {period} | 모집 직무: " + ", ".join(flags),
                        "matched": [], "always_read": True})
        page += 1
    return total, out


def collect_lg(web):
    body = {"lnbSearch": "", "hashTagText": "", "recDate": "POST_START_DATE", "order": "DESC",
            "careerList": [], "companyCodeList": [], "desireLocList": [], "jobGroupList": []}
    rows = web.post(LG + "/search/retrieveJobNoticesList", json=body, headers=LG_HEAD).json()["data"]["jobNoticeList"]
    out = []
    for x in rows:
        if x.get("companyCode") not in LG_KEEP:
            continue
        end = ymd(x.get("recEndDateTime"))
        out.append({"id": f"lgc{x['jobNoticeId']}", "title": clean(x["jobNoticeName"]), "company": clean(x["companyName"]),
                    "deadline_raw": x.get("recEndDateTime", ""),
                    "deadline": "상시" if x.get("recruitTypeName") == "상시" or end > "2028" else (end or "채용시"),
                    "conditions": [clean(x.get("careerTypeName")), clean(x.get("recruitTypeName"))],
                    "sector": clean(x.get("jobGroupName")), "posted": "",
                    "source": "LG Careers", "url": f"https://careers.lg.com/apply/detail?id={x['jobNoticeId']}",
                    "matched": [], "always_read": True})
    return len(rows), out


def main():
    src = load_yaml("sources.yaml")
    path = WORK / "candidates_company_sites.json"
    if not src["company_sites"].get("enabled"):
        log("회사 사이트: 꺼져 있음")
        save_json(path, {"date": today(), "stats": {}, "items": []})
        return
    d = src["defaults"]
    web = Polite(d["request_interval_sec"], d["daily_request_cap"])
    items, stats = [], {"sites": {}, "failed": {}}
    for name, fn, keep in (("SK Careers", collect_sk, SK_KEEP), ("삼성커리어스", collect_samsung, SS_KEEP),
                           ("LG Careers", collect_lg, LG_KEEP)):
        if not keep:
            continue
        try:
            total, rows = fn(web)
            stats["sites"][name] = {"total": total, "kept": len(rows)}
            items += rows
        except Blocked as e:
            stats["failed"][name] = f"차단({e})"
        except Exception as e:                    # 사이트 구조가 바뀌었거나 응답이 깨진 경우
            stats["failed"][name] = f"{type(e).__name__}: {e}"[:200]
    save_json(path, {"date": today(), "stats": stats, "requests": web.count, "items": items})
    log(f"회사 사이트 목록: {stats['sites']} 실패 {stats['failed'] or '없음'} (요청 {web.count}회)")


if __name__ == "__main__":
    main()
