"""공용 부품: 경로, 설정 읽기, JSON 저장, 로그, 예의 바른 요청(간격·상한·차단 감지)."""
import datetime as dt
import json
import pathlib
import re
import sys
import time
from urllib.parse import urlparse

import requests
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
WORK = DATA / "work"          # 실행 중간 산출물 (후보·점수·원문 요약)
LOGS = ROOT / "logs"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


def today():
    return dt.date.today().isoformat()


def load_yaml(name):
    return yaml.safe_load((CONFIG / name).read_text(encoding="utf-8"))


def load_json(path, default):
    path = pathlib.Path(path)
    if not path.exists():
        return default
    text = path.read_text(encoding="utf-8").strip()
    return json.loads(text) if text else default


def save_json(path, obj):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def log(msg):
    LOGS.mkdir(exist_ok=True)
    line = f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    with open(LOGS / f"{today()}.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((line + "\n").encode("utf-8", "replace"))


def raw_root():
    """원문·이미지 보관함. sources.yaml에 상대 경로로 적으면 프로젝트 폴더 기준이다."""
    p = pathlib.Path(load_yaml("sources.yaml")["paths"]["raw_cache"])
    return p if p.is_absolute() else ROOT / p


def claude_conf():
    """Claude Code 실행 설정. exe가 비어 있으면 PATH와 기본 설치 위치에서 찾는다."""
    import shutil
    conf = dict(load_yaml("sources.yaml")["claude"])
    if not conf.get("exe"):
        home = pathlib.Path.home()
        found = shutil.which("claude") or next(
            (str(c) for c in (home / ".local/bin/claude.exe", home / ".local/bin/claude",
                              home / "AppData/Roaming/npm/claude.cmd") if c.exists()), "")
        if not found:
            raise RuntimeError("Claude Code 실행 파일을 찾지 못했습니다. sources.yaml의 claude.exe에 경로를 적어 주세요.")
        conf["exe"] = found
    return conf


def taxonomy():
    """직무군·분야·쓰면 안 되는 말 (sources.yaml의 taxonomy)."""
    t = load_yaml("sources.yaml").get("taxonomy") or {}
    return {"job_families": list(t.get("job_families") or []) + ["기타"],
            "areas": list(t.get("areas") or []) + ["기타 연관"],
            "banned_words": list(t.get("banned_words") or [])}


def raw_dir():
    d = raw_root() / today()
    d.mkdir(parents=True, exist_ok=True)
    return d


def norm(s):
    """회사·직무 이름 비교용: 괄호·기호·공백·법인 표기를 지운다."""
    s = re.sub(r"\(주\)|㈜|주식회사|\(유\)|\(재\)|\(사\)", "", str(s or ""))
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower())


class Blocked(Exception):
    """보안문자·차단·상한 도달. 우회하지 않고 그 소스를 멈춘다."""


BLOCK_MARKS = ("보안문자", "captcha", "비정상적인 접근", "자동입력 방지", "접근이 차단")


class Polite:
    """같은 도메인에 최소 간격을 두고 요청하고, 하루 상한과 차단 신호를 지킨다."""

    def __init__(self, interval=3.0, cap=1500):
        self.interval, self.cap = float(interval), int(cap)
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
        self.last = {}
        self.count = 0

    def request(self, method, url, **kw):
        if self.count >= self.cap:
            raise Blocked(f"하루 요청 상한 {self.cap}회 도달")
        host = urlparse(url).netloc
        wait = self.interval - (time.time() - self.last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        try:
            r = self.s.request(method, url, timeout=30, **kw)
        finally:
            self.last[host] = time.time()
            self.count += 1
        if r.status_code in (403, 429):
            raise Blocked(f"HTTP {r.status_code} ({host})")
        ctype = r.headers.get("content-type", "")
        if "text" in ctype or "json" in ctype:
            head = r.text[:5000].lower()
            if any(m.lower() in head for m in BLOCK_MARKS):
                raise Blocked(f"차단·보안문자 화면 ({host})")
        return r

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)


NO_DIRECT = ("recruiter", "ninehire")     # 채용 사이트의 데이터 주소가 robots.txt로 막혀 직접 못 읽는 플랫폼


def company_names():
    """회사명 조회에 쓸 이름 목록: [(이름, 직접 못 읽는 회사인가)]. 기관·제외 목록은 뺀다."""
    out, seen = [], set()
    for group, rows in load_yaml("companies.yaml").items():
        if group in ("excluded", "institutes"):
            continue
        for row in rows:
            for name in row.get("covers") or [row["name"]]:
                if name not in seen:
                    seen.add(name)
                    out.append((name, row.get("site_type") in NO_DIRECT))
    return out
