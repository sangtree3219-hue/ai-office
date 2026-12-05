"""④ 후보 공고의 원문을 가져온다 → data/work/details.json, 원본은 raw_cache/날짜/

사람인 공고 한 건당 요청 2~5회:
  view-ajax   : 요약(경력·학력·근무지), 접수 기간·방법
  view-detail : 본문. 글이면 글을 뽑고, 이미지면 내려받아 분류 단계에서 Claude가 직접 읽는다.
사용: python scripts/fetch_detail.py [--limit N]
"""
import argparse
import io
import re

from bs4 import BeautifulSoup
from PIL import Image

from common import Blocked, Polite, WORK, load_json, load_yaml, log, raw_dir, save_json

AJAX = "https://www.saramin.co.kr/zf_user/jobs/relay/view-ajax"
DETAIL = "https://www.saramin.co.kr/zf_user/jobs/relay/view-detail"
MAX_IMAGES = 5            # 공고당 읽는 본문 이미지 수(로고·아이콘 제외)
MAX_TRIES = 12            # 공고당 이미지 요청 상한
MAX_SIDE = 7000           # 너무 긴 이미지는 잘라서 저장
CLOSED_MARKS = ("접수마감", "마감된 공고", "채용이 마감", "종료된 공고")


SOURCE_HOSTS = ("saramin", "work24", "biospectator", "skcareers", "careers.lg", "samsungcareers")


def text_of(node):
    for x in node(["script", "style", "noscript"]):
        x.decompose()
    return re.sub(r"[ \t\r\f\v]*\n\s*", "\n", re.sub(r"[ \t]+", " ", node.get_text("\n"))).strip()


def section(soup, cls):
    el = soup.select_one("." + cls)
    return text_of(el) if el else ""


def save_image(web, url, path):
    """이미지를 내려받아 PNG로 저장. 세로로 아주 길면 위에서부터 조각낸다. 저장한 경로 목록을 돌려준다."""
    r = web.get(url)
    img = Image.open(io.BytesIO(r.content)).convert("RGB")
    w, h = img.size
    if w < 400 or h < 250:                        # 로고·아이콘·구분선은 본문이 아니다
        return []
    if w > 1600:                                  # 폭을 줄여 용량을 아낀다(글자는 읽히는 크기)
        h = int(h * 1600 / w)
        img = img.resize((1600, h))
        w = 1600
    parts, top, i = [], 0, 0
    while top < min(h, MAX_SIDE):
        piece = img.crop((0, top, w, min(top + 2400, h)))
        p = path.with_name(f"{path.stem}_{i}.png")
        piece.save(p, optimize=True)
        parts.append(str(p))
        top += 2300                               # 100px 겹쳐 글줄이 잘리지 않게
        i += 1
    return parts


def fetch_saramin(web, it, out_dir):
    rec = it["id"][2:]
    ref = {"Referer": it["url"], "X-Requested-With": "XMLHttpRequest"}
    r = web.post(AJAX, data={"rec_idx": rec, "rec_seq": 0, "view_type": "search"}, headers=ref)
    (out_dir / f"{it['id']}_ajax.html").write_text(r.text, encoding="utf-8")
    soup = BeautifulSoup(r.text, "lxml")
    summary = section(soup, "jv_summary")
    howto = section(soup, "jv_howto")
    whole = soup.get_text(" ")
    d = {"id": it["id"], "summary": summary[:3000], "howto": howto[:1200],
         "closed": any(m in whole for m in CLOSED_MARKS) and "입사지원" not in howto,
         "body": "", "images": [], "note": ""}
    m = re.search(r"마감일\s*(\d{4})\.(\d{2})\.(\d{2})", howto)
    if m:
        d["deadline"] = "-".join(m.groups())
    elif "상시 채용" in howto or "상시채용" in howto:   # '상시 채용 중인 공고' — 아래 '채용시'보다 먼저 본다
        d["deadline"] = "상시"
    elif "채용시" in howto:
        d["deadline"] = "채용시"
    elif "상시" in howto:
        d["deadline"] = "상시"

    r2 = web.get(DETAIL, params={"rec_idx": rec, "rec_seq": 0}, headers={"Referer": it["url"]})
    (out_dir / f"{it['id']}_detail.html").write_text(r2.text, encoding="utf-8")
    body = BeautifulSoup(r2.text, "lxml")
    content = body.select_one(".user_content") or body
    imgs = []
    for im in content.select("img"):
        src = im.get("src") or im.get("data-src") or ""
        if src.startswith("//"):
            src = "https:" + src
        if src.startswith("http") and not re.search(r"(icon|logo|blank|spacer|btn)", src, re.I):
            imgs.append(src)
    d["body"] = text_of(content)[:9000]
    kept = left = 0
    for n, src in enumerate(imgs[:MAX_TRIES]):
        if kept >= MAX_IMAGES:
            left = len(imgs) - n
            break
        try:
            parts = save_image(web, src, out_dir / f"{it['id']}_img{n}")
            d["images"] += parts
            kept += bool(parts)
        except Blocked as e:                      # 공고 사이트가 아니라 이미지가 올라간 다른 서버가 거절한 것이면 그 이미지만 건너뛴다
            if any(h in str(e) for h in SOURCE_HOSTS) or "상한" in str(e):
                raise
            d["note"] += f"이미지 {n} 읽기 실패(이미지 서버 거절). "
        except Exception as e:                    # 깨진 이미지 등은 건너뛰고 적어 둔다
            d["note"] += f"이미지 {n} 읽기 실패({type(e).__name__}). "
    else:
        left = max(0, len(imgs) - MAX_TRIES)
    if left:
        d["note"] += f"본문 이미지 {left}장은 읽지 않음(장수 제한). "
    if len(d["body"]) < 200 and not d["images"]:
        d["note"] += "본문을 읽지 못함(요약만으로 판단). "
    return d


def fetch_work24(web, it, out_dir):
    """고용24 상세 페이지. 글로 된 모집요강을 읽는다(제공처가 인크루트·캐치 등이어도 고용24 화면에 있는 내용만)."""
    r = web.get(it["url"], headers={"Referer": "https://www.work24.go.kr/wk/a/b/1200/retriveDtlEmpSrchList.do"})
    (out_dir / f"{it['id']}_detail.html").write_text(r.text, encoding="utf-8")
    soup = BeautifulSoup(r.text, "lxml")
    link = ""
    for a in soup.select("a[href^=http]"):
        if "채용사이트 바로가기" in a.get_text(" ", strip=True) or "홈페이지 지원" in a.get_text(" ", strip=True):
            link = a["href"]
            break
    whole = text_of(soup)
    start = whole.find("직무내용")
    if start < 0:
        start = max(whole.find("모집요강"), 0)
    end = whole.find("거짓구인광고 신고", start)
    body = whole[start:end if end > start else start + 9000][:9000]
    d = {"id": it["id"], "summary": "", "howto": "", "body": body, "images": [],
         "closed": "마감된 채용" in whole or "채용이 마감" in whole, "note": ""}
    m = re.search(r"접수 기간\s*[\d.]+\s*\([^)]*\)\s*~\s*(\d{4})\.(\d{2})\.(\d{2})", whole)
    if m:
        d["deadline"] = "-".join(m.groups())
    if link:
        d["howto"] = f"채용사이트 바로가기: {link}"
    if "모집요강" not in whole:
        d["note"] += "고용24 상세 화면을 읽지 못함(목록 정보만으로 판단). "
    elif len(body) < 600:
        d["note"] += "고용24 화면에는 요약만 있음(상세 내용은 제공처·회사 채용 사이트에 있음). "
    return d


def fetch_bs(web, it, out_dir):
    """바이오스펙테이터 bioJOB 상세. 조건 표는 글, 상세내용은 대개 이미지다."""
    r = web.get(it["url"], headers={"Referer": "https://www.biospectator.com/section/job_list"})
    (out_dir / f"{it['id']}_detail.html").write_text(r.text, encoding="utf-8")
    soup = BeautifulSoup(r.text, "lxml")
    box = soup.select_one(".detail-view-wrap") or soup.select_one(".job-full-wrap") or soup
    whole = text_of(box)
    d = {"id": it["id"], "summary": whole[:1500], "howto": "", "body": whole[:9000], "images": [],
         "closed": bool(re.search(r"마감일\s*[\d-]*\s*마감(?!일)", whole)), "note": ""}
    m = re.search(r"마감일\s*(\d{4}-\d{2}-\d{2})", whole)
    if m:
        d["deadline"] = m.group(1)
    site = box.select_one("a[href^=http]")
    if site and "biospectator" not in site["href"] and "etoday" not in site["href"]:
        d["howto"] = f"회사 사이트: {site['href']}"
    imgs = [im.get("src", "") for im in box.select("img")]
    imgs = [u for u in imgs if u.startswith("http") and "/intranet/" in u]
    kept = 0
    for n, u in enumerate(imgs[:MAX_TRIES]):
        if kept >= MAX_IMAGES:
            d["note"] += f"본문 이미지 {len(imgs) - n}장은 읽지 않음(장수 제한). "
            break
        try:
            parts = save_image(web, u, out_dir / f"{it['id']}_img{n}")
            d["images"] += parts
            kept += bool(parts)
        except Blocked as e:                      # 공고 사이트가 아니라 이미지가 올라간 다른 서버가 거절한 것이면 그 이미지만 건너뛴다
            if any(h in str(e) for h in SOURCE_HOSTS) or "상한" in str(e):
                raise
            d["note"] += f"이미지 {n} 읽기 실패(이미지 서버 거절). "
        except Exception as e:
            d["note"] += f"이미지 {n} 읽기 실패({type(e).__name__}). "
    if "상세내용" not in whole:
        d["note"] += "상세 화면을 읽지 못함(목록 정보만으로 판단). "
    return d


def fetch_sk(web, it, out_dir):
    """SK Careers 상세. 본문이 글로 되어 있다."""
    r = web.get(it["url"], headers={"Referer": "https://www.skcareers.com/Recruit"})
    (out_dir / f"{it['id']}_detail.html").write_text(r.text, encoding="utf-8")
    soup = BeautifulSoup(r.text, "lxml")
    box = soup.select_one(".announcement-detail-page-content") or soup.select_one(".announcement-page-content") or soup
    whole = text_of(box)
    whole = whole.split("같은 회사 공고 더 보기")[0] + " " + (whole.split("비슷한 직무 공고 더 보기")[-1].split("지원하기")[0] if "지원 기간" in whole else "")
    d = {"id": it["id"], "summary": "", "howto": "", "body": whole[:9000], "images": [], "closed": False, "note": ""}
    if "담당 업무" not in whole and "필수사항" not in whole:
        d["note"] += "상세 화면을 읽지 못함(목록 정보만으로 판단). "
    return d


def fetch_lg(web, it, out_dir):
    """LG Careers 상세(JSON). 모집 부문별 업무·필수·우대 항목이 글로 온다."""
    r = web.post("https://api.careers.lg.com/rmk/job/retrieveJobNoticesDetail", json={"jobNoticeId": int(it["id"][3:])},
                 headers={"Origin": "https://careers.lg.com", "Referer": "https://careers.lg.com/"})
    (out_dir / f"{it['id']}_detail.json").write_text(r.text, encoding="utf-8")
    box = (r.json().get("data") or {}).get("jobNoticesDetail") or {}
    head = box.get("jobNoticesDetail") or {}

    def plain(html):
        return text_of(BeautifulSoup(str(html or ""), "lxml"))

    parts = [f"접수 기간: {head.get('recStartDate', '')} ~ {head.get('recEndDate', '')} / 구분: {head.get('careerTypeName', '')}",
             "지원 자격: " + plain(head.get("qualForAppInfo")), "접수 방법: " + plain(head.get("submitMethodInfo"))[:600]]
    for rec in box.get("recList") or []:
        parts.append(f"[모집 부문] {rec.get('orgName', '')} / {rec.get('jobGroupName', '')} / 근무지 {rec.get('locationName', '')} | "
                     f"업무: {plain(rec.get('mainTask'))} {plain(rec.get('detailContext'))[:2500]} | "
                     f"전공: {plain(rec.get('majorCodeName'))} | 필수: {plain(rec.get('requiredItem'))} | "
                     f"우대: {plain(rec.get('preferredItem'))}")
    body = " || ".join(parts)
    d = {"id": it["id"], "summary": "", "howto": "", "body": body[:9000], "images": [], "closed": head.get("recAvail") == 0, "note": ""}
    if not head:
        d["note"] += "상세 화면을 읽지 못함(목록 정보만으로 판단). "
    elif len(body) > 9000:
        d["note"] += "모집 부문이 많아 앞부분만 읽음. "
    if head.get("isImageFile") == "Y":
        d["note"] += "공고에 이미지 본문이 있으나 읽지 않음. "
    return d


def fetch_listonly(web, it, out_dir):
    """상세를 스크립트로 열 수 없는 사이트: 목록에 나온 내용만 넘긴다."""
    return {"id": it["id"], "summary": "", "howto": "", "body": it.get("list_body", ""), "images": [], "closed": False,
            "note": "목록 정보만으로 판단(모집 직무 이름만 있음, 자격 요건은 회사 채용 사이트에서 확인 필요). "}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="시험용: 점수 높은 순으로 N건만")
    args = ap.parse_args()
    src = load_yaml("sources.yaml")
    d = src["defaults"]
    items = load_json(WORK / "scored.json", {}).get("items", [])
    if args.limit:
        items = items[:args.limit]
    web = Polite(d["request_interval_sec"], d["daily_request_cap"])
    out_dir = raw_dir()
    details, blocked = [], ""
    for it in items:
        try:
            if it["id"].startswith("sr"):
                det = fetch_saramin(web, it, out_dir)
            elif it["id"].startswith("w24"):
                det = fetch_work24(web, it, out_dir)
            elif it["id"].startswith("bs"):
                det = fetch_bs(web, it, out_dir)
            elif it["id"].startswith("skc"):
                det = fetch_sk(web, it, out_dir)
            elif it["id"].startswith("lgc"):
                det = fetch_lg(web, it, out_dir)
            elif it["id"].startswith("ssc"):
                det = fetch_listonly(web, it, out_dir)
            else:
                continue
        except Blocked as e:
            blocked = str(e)
            log(f"원문 수집 중단: {e}")
            break
        except Exception as e:
            det = {"id": it["id"], "summary": "", "howto": "", "body": "", "images": [],
                   "closed": False, "note": f"원문 수집 실패({type(e).__name__}: {e}). "}
        details.append({**it, **{k: v for k, v in det.items() if k != "id"}})
    save_json(WORK / "details.json", {"items": details, "blocked": blocked,
                                      "requested": len(items), "requests": web.count})
    n_img = sum(1 for x in details if x["images"])
    log(f"원문 수집: {len(details)}/{len(items)}건 (이미지 공고 {n_img}건, 요청 {web.count}회)")


if __name__ == "__main__":
    main()
