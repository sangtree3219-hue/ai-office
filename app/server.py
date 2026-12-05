"""AI 사무실 — 로컬 서버 (http://127.0.0.1:8126)
직원 명부(employees.json)·직원 카드(~/.claude/agents/*.md)·업무일지를 읽고 쓴다.
외부로 아무것도 보내지 않는다. 표준 라이브러리만 쓴다.
"""
import json
import mimetypes
import os
import re
import shutil
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layout as L  # noqa: E402
import expnote as EX  # noqa: E402  실험 노트(옵시디언 읽기·저장·노션 변환)
import daily as DL  # noqa: E402    데일리 노트 비서
from datetime import date, datetime, timedelta
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

HOST, PORT = "127.0.0.1", 8126
ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
DATA = os.path.join(ROOT, "data")
REG = os.path.join(ROOT, "employees.json")
SEEN = os.path.join(DATA, "seen.json")
AGENTS = os.path.join(os.path.expanduser("~"), ".claude", "agents")
LOCK = threading.RLock()

TOOL_LABELS = {
    "Read": "파일 읽기", "Glob": "파일 이름 찾기", "Grep": "파일 내용 검색", "Edit": "노트 고치기",
    "Write": "새 노트 쓰기", "WebSearch": "웹 검색", "WebFetch": "웹 페이지 열기",
    "Bash": "명령 실행 (옮기기·지우기도 가능 → 결재 우회)",
    "Agent": "다른 조교 부르기 (팀장 직원만)",
}
MODELS = ["haiku", "sonnet", "opus"]


# ------------------------------------------------------------------ helpers
def read_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(p, obj):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def registry():
    return read_json(REG, {"employees": []})


def find_emp(reg, eid):
    for e in reg["employees"]:
        if e["id"] == eid:
            return e
    return None


def read_text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def backup(p):
    """고치기 전 원본을 data/backups 에 시각 붙여 보관."""
    if not os.path.exists(p):
        return
    d = os.path.join(DATA, "backups")
    os.makedirs(d, exist_ok=True)
    stamp = datetime.now().strftime("%y%m%d-%H%M%S")
    shutil.copy2(p, os.path.join(d, f"{stamp}_{os.path.basename(p)}"))


def safe_card_path(p):
    """직원 카드는 ~/.claude/agents/ 바로 아래 .md 만 허용."""
    rp = os.path.realpath(p)
    return os.path.dirname(rp) == os.path.realpath(AGENTS) and rp.endswith(".md")


# ------------------------------------------------------------------ card
def parse_card(path):
    if not path or not os.path.exists(path):
        return {"exists": False}
    txt = read_text(path)
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", txt, re.S)
    fm, body = ({}, txt)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fm[k.strip()] = v.strip()
        body = m.group(2)
    tools = [t.strip() for t in fm.get("tools", "").split(",") if t.strip()]
    return {"exists": True, "name": fm.get("name", ""), "description": fm.get("description", ""),
            "tools": tools, "model": fm.get("model", "sonnet"), "body": body,
            "mtime": datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M")}


def write_card(path, card):
    desc = " ".join(card["description"].split())  # 한 줄로
    tools = ", ".join(t for t in card["tools"] if t in TOOL_LABELS)
    model = card["model"] if card["model"] in MODELS else "sonnet"
    body = card["body"].replace("\r\n", "\n")
    txt = f"---\nname: {card['name']}\ndescription: {desc}\ntools: {tools}\nmodel: {model}\n---\n{body}"
    backup(path)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)


# ------------------------------------------------------------------ inbox (결재함)
FIELD = re.compile(r"^- (한 일|사장 확인 필요|결재 대기|다음에 볼 곳)\s*[:：]\s*(.*)$")


def parse_worklog(path):
    """업무일지 → [{key, title, fields:{한 일:[..], 사장 확인 필요:[..], 결재 대기:[..]}}]"""
    if not os.path.exists(path):
        return []
    entries, cur, field = [], None, None
    for raw in read_text(path).splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            cur = {"key": line[3:].strip(), "title": line[3:].strip(), "fields": {}}
            entries.append(cur)
            field = None
            continue
        if cur is None:
            continue
        m = FIELD.match(line)
        if m:
            field = m.group(1)
            cur["fields"][field] = [m.group(2)] if m.group(2) else []
        elif field and re.match(r"^\s+- ", line):
            cur["fields"][field].append(line.strip()[2:])
    for e in entries:
        pend = [x for x in e["fields"].get("결재 대기", []) if x and not re.match(r"^\s*없음(\W|$)", x)]
        e["pending"] = [x for x in pend if "사장 승인" not in x and "사장 반려" not in x]
        e["decided"] = [x for x in pend if x not in e["pending"]]
        e["actions"] = [parse_action(x) for x in e["pending"]]   # 실제 처리되는 결재인지
    return entries


def news_status(e):
    p = e.get("log")
    if not p or not os.path.exists(p):
        return None
    lines = [l for l in read_text(p).splitlines() if "완료 — 총" in l]
    if not lines:
        return None
    last = lines[-1]
    m = re.match(r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", last)
    kst = ""
    if m:  # news.log 시각은 세계 표준시(UTC) → 한국 시간(+9)으로
        kst = (datetime.strptime(m.group(1), "%Y-%m-%d %H:%M") + timedelta(hours=9)).strftime("%Y-%m-%d %H:%M")
    return {"key": last[:21], "title": f"{kst[:10]} · 오늘의 뉴스" if kst else "최근 뉴스", "kst": kst,
            "fields": {"한 일": [f"{kst[11:]} " + last[22:].strip() if kst else last[22:].strip()]},
            "pending": [], "decided": []}


WHEN = re.compile(r"(\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?")


def when_of(it):
    """보고 시각(제목 앞 날짜·시각). 시각이 없으면 그날 끝으로 본다."""
    m = WHEN.search(it.get("kst") or it.get("title", ""))
    if not m:
        return None
    return datetime.strptime(f"{m.group(1)} {m.group(2) or '23:59'}", "%Y-%m-%d %H:%M")


def inbox():
    """결재함 = 결재 기다리는 것(날짜 상관없이) + 최근 24시간 보고. 오래된 보고는 모아 두지 않는다."""
    reg, seen = registry(), read_json(SEEN, {})
    cut = datetime.now() - timedelta(hours=24)
    out = []
    for e in reg["employees"]:
        jobs = job_items(e["id"])
        logs = []
        if e.get("worklog"):
            logs = parse_worklog(os.path.join(reg["vault"], e["worklog"]))
        elif e["id"] == "news":
            n = news_status(e)
            logs = [n] if n else []
        job_days = {it["title"][:10] for it in jobs}
        # 같은 날 일 기록(job)이 있으면, 결재·확인할 게 없는 업무일지 칸은 겹치니 뺀다
        logs = [it for it in logs if it["pending"] or (it.get("fields", {}).get("사장 확인 필요") or [])
                and any(not re.match(r"^\s*없음(\W|$)", x) for x in it["fields"]["사장 확인 필요"]) or it["title"][:10] not in job_days]
        items = []
        for it in jobs + logs:
            w = when_of(it)
            it["when"] = (w.strftime("%Y-%m-%d %H:%M") if w.strftime("%H:%M") != "23:59" else w.strftime("%Y-%m-%d")) if w else ""
            if it["pending"] or (w and w >= cut):
                items.append(it)
        items.sort(key=lambda x: x["when"], reverse=True)
        for it in items:
            it["seen"] = it["key"] in seen.get(e["id"], [])
            it["fix"] = bool(e.get("fix_by"))   # 형식 밖 결재를 승인하면 수리 담당이 고침
            for a in it.get("actions") or []:
                if a and any(ch in a["src"] for ch in "*?"):   # 묶음 결재는 지금 몇 개가 맞는지 미리 보여 줌
                    try:
                        a["count"] = len(pattern_matches(reg["vault"], a["src"]))
                    except ValueError:
                        a["count"] = 0
        out.append({"id": e["id"], "name": e["name"], "items": items,
                    "unseen": sum(1 for i in items if not i["seen"]),
                    "pending": sum(len(i["pending"]) for i in items)})
    return out


# ------------------------------------------------------------------ 결재 실행
# 직원은 결재 대기에 아래 형식으로 적는다 (경로는 볼트 기준, 백틱으로 감쌈)
#   옮기기: `원래 경로` → `옮길 폴더`
#   이름 바꾸기: `원래 경로` → `새 이름`
#   지우기: `경로`            (진짜 삭제가 아니라 볼트 밖 보관함으로 옮김)
#   새 폴더: `경로`
# 이 형식이 아닌 결재(예: 코드 고치기)는 승인해도 기록만 남는다.
ACTION = re.compile(r"^(옮기기|이름 바꾸기|지우기|새 폴더)\s*[:：]\s*`([^`]+)`(?:\s*(?:→|->)\s*`([^`]+)`)?")
TRASH = os.path.join(os.path.expanduser("~"), "vault-backup", "_결재로 지움")
ACTIONS_LOG = os.path.join(DATA, "actions.json")
BAD_NAME = re.compile(r'[:*?"<>|\\/]')


def parse_action(text):
    m = ACTION.match(text.strip())
    if not m:
        return None
    kind, a, b = m.groups()
    if kind in ("옮기기", "이름 바꾸기") and not b:
        return None
    why = re.sub(r"^\s*(—|--|-)\s*", "", text.strip()[m.end():]).strip()
    return {"kind": kind, "src": a.strip(), "dst": (b or "").strip(), "why": why}


def vault_path(vault, rel):
    root = os.path.realpath(vault)
    p = os.path.realpath(os.path.join(root, rel.strip().strip("\\/")))
    if p == root or os.path.commonpath([p, root]) != root:
        raise ValueError(f"볼트 밖이거나 볼트 전체를 가리키는 경로예요: {rel}")
    return p


def pattern_matches(vault, pat):
    """`폴더/BASIC*.csv` → 그 폴더 바로 아래 파일 중 이름이 맞는 것 (하위 폴더·폴더 자체는 안 건드림)."""
    import fnmatch
    root = os.path.realpath(vault)
    pat = pat.strip().replace("\\", "/").strip("/")
    folder, name = os.path.split(pat)
    if any(ch in folder for ch in "*?") or "**" in pat or not name:
        raise ValueError(f"패턴은 마지막 이름에만 쓸 수 있어요: {pat}")
    d = os.path.realpath(os.path.join(root, folder))
    if os.path.commonpath([d, root]) != root or not os.path.isdir(d):
        raise ValueError(f"폴더가 없거나 볼트 밖이에요: {folder or '(볼트 맨 위)'}")
    return [os.path.join(d, f) for f in sorted(os.listdir(d))
            if fnmatch.fnmatch(f.lower(), name.lower()) and os.path.isfile(os.path.join(d, f))]


def execute_pattern(vault, act):
    if act["kind"] not in ("옮기기", "지우기"):
        raise ValueError("패턴(*)은 옮기기·지우기에만 쓸 수 있어요")
    root = os.path.realpath(vault)
    files = pattern_matches(vault, act["src"])
    if not files:
        raise ValueError(f"맞는 파일이 없어요: {act['src']}")
    if act["kind"] == "옮기기":
        d = vault_path(vault, act["dst"])
        clash = [os.path.basename(f) for f in files if os.path.exists(os.path.join(d, os.path.basename(f)))]
        if clash:
            raise ValueError(f"옮길 폴더에 같은 이름이 이미 있어요: {', '.join(clash[:5])}")
        os.makedirs(d, exist_ok=True)
        for f in files:
            shutil.move(f, os.path.join(d, os.path.basename(f)))
        return f"{len(files)}개 옮김 → {act['dst']}"
    base = os.path.join(TRASH, date.today().strftime("%y%m%d"))
    for f in files:
        dst = os.path.join(base, os.path.relpath(f, root))
        if os.path.exists(dst):
            dst += "_" + datetime.now().strftime("%H%M%S")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(f, dst)
    return f"{len(files)}개 보관함으로 옮김 ({base})"


def execute_action(vault, act):
    """승인된 결재를 실제로 처리. 성공하면 한 줄 설명, 실패하면 ValueError."""
    root = os.path.realpath(vault)
    k = act["kind"]
    if k == "새 폴더":
        p = vault_path(vault, act["src"])
        if os.path.exists(p):
            return f"이미 있는 폴더 ({act['src']})"
        os.makedirs(p)
        return f"폴더 만듦: {act['src']}"
    if any(ch in act["src"] for ch in "*?"):   # 묶음 결재: 한 폴더 안 파일만, 이름 패턴으로
        return execute_pattern(vault, act)
    src = vault_path(vault, act["src"])
    if not os.path.exists(src):
        raise ValueError(f"그 파일이 없어요: {act['src']}")
    if k == "지우기":
        dst = os.path.join(TRASH, date.today().strftime("%y%m%d"), os.path.relpath(src, root))
        if os.path.exists(dst):
            dst += "_" + datetime.now().strftime("%H%M%S")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        return f"보관함으로 옮김 ({dst})"
    if k == "옮기기":
        d = vault_path(vault, act["dst"])
        os.makedirs(d, exist_ok=True)
        target = os.path.join(d, os.path.basename(src))
    else:  # 이름 바꾸기
        name = act["dst"]
        if BAD_NAME.search(name):
            raise ValueError(f"이름에 쓸 수 없는 글자가 있어요: {name}")
        if os.path.isfile(src) and not os.path.splitext(name)[1]:
            name += os.path.splitext(src)[1]
        target = os.path.join(os.path.dirname(src), name)
    if os.path.exists(target):
        raise ValueError(f"같은 이름이 이미 있어요: {os.path.relpath(target, root)}")
    shutil.move(src, target)
    return f"{k} 완료 → {os.path.relpath(target, root)}"


def log_action(eid, act, result):
    lst = read_json(ACTIONS_LOG, [])
    lst.insert(0, {"at": now(), "emp": eid, **act, "result": result})
    write_json(ACTIONS_LOG, lst[:500])


def entry_text(lines, key):
    """업무일지에서 '## key' 항목의 본문만."""
    out, inside = [], False
    for l in lines:
        if l.startswith("## "):
            if inside:
                break
            inside = l[3:].strip() == key
            continue
        if inside:
            out.append(l.rstrip())
    return "\n".join(out).strip()


CODE_FILE = re.compile(r"[\w.-]+\.(?:py|cjs|mjs|js|json|yaml|yml|html|css|bat|ps1)")


def related_report(report, item):
    """보고 전체 대신 결재에 나온 파일 이름이 들어간 줄만 (토큰 절약). 못 찾으면 앞부분만."""
    names = set(CODE_FILE.findall(item))
    hit = [l for l in report.splitlines() if names and any(n in l for n in names) and "결재 대기" not in l]
    return "\n".join(hit) if hit else report[:3000]


def mark_seen(eid, key, on=True):
    """보관함으로 보내기(on) / 결재함으로 꺼내기(off)."""
    with LOCK:
        seen = read_json(SEEN, {})
        lst = seen.setdefault(eid, [])
        if on and key not in lst:
            lst.append(key)
        if not on and key in lst:
            lst.remove(key)
        write_json(SEEN, seen)


def decide(eid, key, item, verdict):
    reg = registry()
    e = find_emp(reg, eid)
    if not e or not e.get("worklog"):
        raise ValueError("업무일지가 없는 직원")
    path = os.path.join(reg["vault"], e["worklog"])
    lines = read_text(path).split("\n")
    idx, in_entry = None, False
    for i, l in enumerate(lines):
        if l.startswith("## "):
            in_entry = l[3:].strip() == key
            continue
        if in_entry and item in l and "사장 승인" not in l and "사장 반려" not in l:
            idx = i
            break
    if idx is None:
        raise ValueError("결재 항목을 찾지 못함")
    today = date.today().isoformat()
    msg = "기록만 남김"
    if verdict == "ok":
        act = parse_action(item)
        if act:
            msg = execute_action(reg["vault"], act)   # 실패하면 여기서 멈추고 승인 표시도 안 함
            log_action(eid, act, msg)
            mark = f" → 사장 승인 ({today}) · 처리됨"
        elif e.get("fix_by"):
            fixer = find_emp(reg, e["fix_by"])
            if not fixer:
                raise ValueError("수리 담당이 명부에 없어요")
            report = related_report(entry_text(lines, key), item)
            task = (f"사장이 승인한 결재 (이것 하나만 고치세요):\n{item}\n\n"
                    f"참고 — 이 결재를 올린 {e['name']}의 보고:\n{report}")
            j = start_job(fixer, task, label=f"결재 수리 — {item}")
            msg = (f"{fixer['name']}{josa_ig(fixer['name'])} 고치기 시작했어요. 끝나면 결재함에 보고가 와요."
                   if j["status"] == "진행 중" else
                   f"{fixer['name']}{josa_ig(fixer['name'])} 앞 일을 하는 중이라 줄을 세웠어요 ({j['ahead']}번째). 앞 일이 끝나면 이어서 고쳐요.")
            mark = f" → 사장 승인 ({today}) · 수리 맡김"
        else:
            mark = f" → 사장 승인 ({today})"
    else:
        mark = f" → 사장 반려 ({today})"
    lines[idx] = lines[idx].rstrip() + mark
    backup(path)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\n".join(lines))
    ent = next((x for x in parse_worklog(path) if x["key"] == key), None)
    if ent and not ent["pending"]:      # 그 항목의 결재를 다 마치면 자동으로 보관함으로
        mark_seen(eid, key)
        msg += " · 이 보고는 보관함으로 옮겼어요"
    return msg


# ------------------------------------------------------------------ 직원 교육 (보고 돌려보내기 → 다시 하기 + 사장님 규칙)
TRAIN = os.path.join(DATA, "training.json")
RULES_HEAD = "## 사장님 규칙 (교육)"
RULES_NOTE = "사장님이 보고를 돌려보내며 남긴 지적이에요. 일할 때마다 꼭 지키세요. 위 규칙과 부딪히면 이 칸을 따릅니다."


def add_rule(e, reason):
    """직원 카드 '사장님 규칙' 칸에 한 줄 더한다(같은 말은 건너뜀). 카드는 일할 때마다 읽으니 다음 일부터 지킨다."""
    p = e.get("card", "")
    if not safe_card_path(p) or not os.path.exists(p):
        return False
    c = parse_card(p)
    text = " ".join(reason.split())
    body = c["body"].rstrip("\n")
    if text in body:
        return False
    lines = body.split("\n")
    h = next((i for i, l in enumerate(lines) if l.strip() == RULES_HEAD), None)
    if h is None:
        lines += ["", RULES_HEAD, RULES_NOTE, ""]
        h = len(lines) - 3
    j = h + 1
    while j < len(lines) and not lines[j].startswith("## "):
        j += 1
    while j > h + 1 and not lines[j - 1].strip():
        j -= 1
    lines.insert(j, f"- {text} ({date.today().isoformat()})")
    write_card(p, {"name": c["name"], "description": c["description"], "tools": c["tools"],
                   "model": c["model"], "body": "\n".join(lines) + "\n"})
    return True


def trained(eid):
    return read_json(TRAIN, {}).get(eid, [])


def redo(reg, eid, key, reason, keep):
    """보고를 돌려보낸다: 지적을 붙여 같은 직원에게 다시 맡기고, 원하면 지적을 카드 규칙으로 남긴다."""
    e = find_emp(reg, eid)
    if not e or e.get("kind") != "card":
        raise ValueError("다시 시키기는 글로 일을 받는 AI 직원만 돼요")
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("무엇이 문제였는지 적어 주세요")
    dirs = []
    if key.startswith("job:"):
        j = next((x for x in jobs_all() if x["id"] == key[4:]), None)
        if not j:
            raise ValueError("원래 일을 찾지 못했어요")
        orig, prev, dirs = j.get("orig") or j.get("full") or j["task"], j.get("result") or "", j.get("dirs", [])
    else:   # 업무일지 칸
        if not e.get("worklog"):
            raise ValueError("업무일지가 없는 직원")
        prev = entry_text(read_text(os.path.join(reg["vault"], e["worklog"])).split("\n"), key)
        orig = key
    ruled = add_rule(e, reason) if keep else False
    with LOCK:
        t = read_json(TRAIN, {})
        t.setdefault(eid, []).append({"at": now(), "reason": reason, "rule": ruled})
        write_json(TRAIN, t)
    task = ("[다시 하기] 사장님이 지난 보고를 돌려보냈어요. 지적한 점을 고쳐 다시 하고, 무엇을 어떻게 고쳤는지 보고하세요. "
            "지난번에 만든 파일이 있으면 새로 만들지 말고 그 파일을 고치세요.\n\n"
            f"<사장님 지적>\n{reason}\n</사장님 지적>\n\n<원래 지시>\n{orig}\n</원래 지시>\n\n<지난 보고>\n{prev[-4000:]}\n</지난 보고>")
    first = orig.strip().splitlines()[0] if orig.strip() else ""
    job = start_job(e, task, label="다시 · " + (first if len(first) <= 40 else first[:39] + "…"), dirs=dirs)
    job["orig"] = orig
    save_job(job)
    mark_seen(eid, key)
    return job, ruled


# ------------------------------------------------------------------ 일 시키기 (jobs)
import subprocess

if sys.platform != "win32":   # 맥: 윈도우 전용 창 플래그는 0 (의미 없음)
    for _f in ("CREATE_NO_WINDOW", "CREATE_NEW_CONSOLE", "DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP"):
        setattr(subprocess, _f, 0)

JOBS = os.path.join(DATA, "jobs.json")
CLAUDE = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe")
if not os.path.exists(CLAUDE):   # 다른 PC: 설치 위치가 다르면 PATH에서 찾는다
    _mac = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude")
    CLAUDE = _mac if os.path.exists(_mac) else (shutil.which("claude") or CLAUDE)
RUNNING = {}   # emp id -> job dict (진행 중)
QUEUE = {}     # emp id -> [(job, target)] 순서 기다리는 일
JOB_SEQ = 0
JOB_TIMEOUT = 30 * 60
FIX_BACKUPS = os.path.join(DATA, "fix-backups")
# 직원 호출 때 사장님의 Claude 메모리(약 1.5만 토큰)를 싣지 않는다 — 직원은 카드만 보면 됨. 호출당 입력 약 77% 절감
JOB_ENV = {**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
# 결재함 보고 양식 — 화면이 '## 결론'을 카드 맨 위에 올리고, 나머지는 문서처럼(제목 크기·굵게) 보여 준다
REPORT_FORM = ("\n\n마지막 답(결재함 보고)은 회사 보고서처럼 아래 모양만 쓰세요. 인사말·'### 점검 결과' 같은 다른 제목·장황한 설명은 빼세요.\n"
               "## 결론\n(한두 문장. 사장님이 이것만 읽어도 되게. 핵심 숫자는 **굵게**)\n"
               "## 주요 내용\n- (3~5줄. 한 줄에 한 가지. 심각도가 있으면 [높음]/[중간]/[낮음]을 앞에)\n"
               "## 조치 필요\n- (사장님이 할 일·결재할 것. 없으면 '없음')")
HEADLESS_NOTE = ("\n\n(사장님은 지금 자리에 없어서 질문에 답할 수 없어요. 모르는 건 지어내지 말고 '사장 확인 필요'로 남기세요. "
                 "카드의 보고 규칙대로 업무일지에 적고, 마지막에 무엇을 했는지 보고하세요.)" + REPORT_FORM)


HEADLESS_NOTE_NOLOG = ("\n\n(사장님은 지금 자리에 없어서 질문에 답할 수 없어요. 업무일지는 없으니 적지 말고, "
                       "마지막 답에만 보고하세요.)" + REPORT_FORM)


def limit_of(e):
    """한 일의 시간 제한(초). 채점처럼 긴 일은 명부의 timeout_min으로 늘린다."""
    return int(e.get("timeout_min") or JOB_TIMEOUT // 60) * 60


def josa_ig(name):
    """받침 있으면 '이', 없으면 '가'."""
    c = name[-1:]
    return "이" if c and "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 else "가"


def jobs_all():
    return read_json(JOBS, [])


def save_job(job):
    with LOCK:
        lst = [j for j in jobs_all() if j["id"] != job["id"]]
        lst.insert(0, job)
        write_json(JOBS, lst[:100])


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _finish(eid, job):
    job["ended"] = now()
    save_job(job)
    with LOCK:
        RUNNING.pop(eid, None)
        nxt = QUEUE.get(eid, [])
        if not nxt:
            return
        job2, target = nxt.pop(0)
        job2.update(status="진행 중", started=now())
        job2.pop("ahead", None)
        RUNNING[eid] = job2
    save_job(job2)
    threading.Thread(target=target, daemon=True).start()


def run_card(e, job, task):
    card = parse_card(e.get("card"))
    tools = ",".join(card["tools"])
    args = [CLAUDE, "-p", "--agent", card["name"], "--tools", tools, "--allowedTools", tools,
            "--output-format", "json", "--no-session-persistence",
            "--strict-mcp-config", "--disable-slash-commands"]   # 직원에겐 커넥터·스킬 목록이 필요 없음
    for d in e.get("add_dirs", []) + job.get("dirs", []):   # 볼트 밖 작업 폴더(보안팀) + 사장님이 놓고 간 파일 폴더
        args += ["--add-dir", d]
    bdir = None
    if e.get("fix_hook"):             # 수리 담당: 고치기 직전 원본 자동 백업 + 회사 앱 폴더 밖은 막기
        bdir = os.path.join(FIX_BACKUPS, job["id"])
        os.makedirs(bdir, exist_ok=True)
        py = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        py = py if os.path.exists(py) else sys.executable
        cmd = f'"{py}" "{os.path.join(ROOT, "fix_backup.py")}" "{bdir}"'.replace("\\", "/")
        sp = os.path.join(bdir, "settings.json")
        write_json(sp, {"hooks": {"PreToolUse": [{"matcher": "Edit|Write|MultiEdit|NotebookEdit",
                                                  "hooks": [{"type": "command", "command": cmd}]}]}})
        args += ["--settings", sp]
    try:
        note = HEADLESS_NOTE if e.get("worklog") else HEADLESS_NOTE_NOLOG
        p = subprocess.run(args, input=task + note, capture_output=True, text=True, encoding="utf-8",
                           cwd=registry()["vault"], timeout=limit_of(e), creationflags=subprocess.CREATE_NO_WINDOW,
                           env=JOB_ENV)
        try:
            out = json.loads(p.stdout)
            # 전역 답변 머리(--- / ## 답변)는 보고 칸에선 군더더기라 뗀다
            job["result"] = re.sub(r"^\s*---\s*\n\s*## 답변\s*\n", "", out.get("result", "") or "").strip()
            job["cost"] = out.get("total_cost_usd")
            job["status"] = "실패" if out.get("is_error") else "완료"
        except json.JSONDecodeError:
            job["status"] = "실패"
            job["result"] = (p.stdout or "")[-2000:] + "\n" + (p.stderr or "")[-2000:]
    except subprocess.TimeoutExpired:
        job["status"], job["result"] = "실패", f"{limit_of(e) // 60}분이 지나 멈췄어요."
    except Exception as ex:  # noqa
        job["status"], job["result"] = "실패", str(ex)
    if bdir:
        lst = os.path.join(bdir, "목록.txt")
        if os.path.exists(lst):
            files = sorted(set(read_text(lst).split()))
            job["result"] += f"\n\n고치기 전 원본 백업: {bdir}\n" + "\n".join(f"- {f}" for f in files)
        else:
            job["result"] += "\n\n(고친 파일 없음)"
    _finish(e["id"], job)


def run_app(e, job):
    r = e["run"]
    flags = subprocess.CREATE_NEW_CONSOLE if r["type"] == "console" else subprocess.CREATE_NO_WINDOW
    try:
        p = subprocess.Popen(r["cmd"], cwd=r["cwd"], creationflags=flags, shell=False)
        code = p.wait(timeout=JOB_TIMEOUT)
        job["status"] = "완료" if code == 0 else "실패"
        job["result"] = "끝났어요." if code == 0 else f"종료 코드 {code}"
        if e["id"] == "news":
            n = news_status(e)
            if n:
                job["result"] = n["fields"]["한 일"][0]
    except Exception as ex:  # noqa
        job["status"], job["result"] = "실패", str(ex)
    _finish(e["id"], job)


def start_job(e, task, label=None, dirs=None, runner=None):
    """일을 맡긴다. 카드 직원이 이미 일하는 중이면 줄을 세워 앞 일이 끝나면 이어서 한다(동시에 같은 파일을 고치지 않게).
    dirs = 이 일에만 더 열어 줄 폴더(놓고 간 파일), runner = 직원 대신 돌릴 함수(입자 분석처럼 Claude 없는 일)."""
    global JOB_SEQ
    if e.get("dept") == L.ROOF:
        raise ValueError(f"{e['name']}{josa_ig(e['name'])} 옥상 정원에 발령 중이에요 — 복귀시킨 뒤 일을 시켜 주세요")
    if e.get("kind") == "helper":
        lead = find_emp(registry(), e.get("lead", ""))
        raise ValueError(f"{e['name']}{josa_ig(e['name'])} {lead['name'] if lead else '팀장'}이 일할 때 함께 일해요 — 팀장에게 시켜 주세요")
    with LOCK:
        JOB_SEQ += 1
        jid = datetime.now().strftime("%y%m%d%H%M%S") + f"{JOB_SEQ % 100:02d}"
    job = {"id": jid, "emp": e["id"], "task": label or task, "status": "진행 중",
           "started": now(), "ended": "", "result": "", "cost": None}
    if label and task:
        job["full"] = task          # 다시 시키기 때 원래 지시 전문을 쓰려고 보관
    if dirs:
        job["dirs"] = list(dirs)
    if e["id"] in RUNNING and e["kind"] != "card":
        raise ValueError(f"{e['name']}{josa_ig(e['name'])} 이미 일하는 중이에요")
    if runner:
        target = lambda: _run_custom(e, job, runner)  # noqa
    elif e["kind"] == "card":
        if not parse_card(e.get("card")).get("exists"):
            raise ValueError("아직 채용 전이라 일을 시킬 수 없어요")
        if not task.strip():
            raise ValueError("시킬 일을 적어 주세요")
        target = lambda: run_card(e, job, task.strip())  # noqa
    else:
        r = e.get("run", {})
        if r.get("type") not in ("cmd", "console"):
            raise ValueError("이 직원은 앱 화면에서 일해요")
        job["task"] = r.get("label", "출근")
        target = lambda: run_app(e, job)  # noqa
    with LOCK:
        if e["id"] in RUNNING:
            job["status"] = "순서 기다림"
            QUEUE.setdefault(e["id"], []).append((job, target))
            job["ahead"] = len(QUEUE[e["id"]])      # 내 앞에 남은 일 수(지금 하는 일 포함)
            save_job(job)
            return job
        RUNNING[e["id"]] = job
    save_job(job)
    threading.Thread(target=target, daemon=True).start()
    return job


def _run_custom(e, job, runner):
    try:
        runner(job)
    except Exception as ex:  # noqa
        job["status"], job["result"] = "실패", str(ex)[:2000]
    _finish(e["id"], job)


def recover_jobs():
    """서버가 꺼질 때 진행 중이던 일은 '중단됨'으로."""
    lst = jobs_all()
    for j in lst:
        if j["status"] == "진행 중":
            j["status"], j["result"] = "중단됨", "사무실 앱이 꺼져서 결과를 받지 못했어요."
        elif j["status"] == "순서 기다림":
            j["status"], j["result"] = "중단됨", "순서를 기다리다 사무실 앱이 꺼져서 시작하지 못했어요. 필요하면 다시 시켜 주세요."
    if lst:
        write_json(JOBS, lst)


def job_title(task):
    """목록 제목은 짧게: '결재 수리 — 앱 · 무엇 (파일) — …' → '수리 · 앱 · 무엇'."""
    t = task.strip().splitlines()[0] if task.strip() else ""
    if t.startswith("결재 수리 — "):
        t = "수리 · " + re.split(r" \(| — ", t[len("결재 수리 — "):])[0]
    elif re.match(r"^(다시|파일|비서) · ", t):
        pass
    else:
        t = "지시 · " + t
    return t if len(t) <= 46 else t[:45] + "…"


def job_items(eid):
    out = []
    for j in jobs_all():
        if j["emp"] != eid or j["status"] in ("진행 중", "순서 기다림"):
            continue
        out.append({"key": "job:" + j["id"], "title": f"{j['started']} · {job_title(j['task'])}",
                    "fields": {"지시": [j["task"]], "결과": [j["result"]]}, "status": j["status"],
                    "cost": j.get("cost"), "pending": [], "decided": [], "job": True})
    return out[:10]


# ------------------------------------------------------------------ 실험노트 담당: AI 정리(직원 일로 기록 → 비용·애니메이션)
EXP_ID = "expnote"


def tidy_job(vault, name, request="", model=""):
    """model: 사장님이 실험 노트 화면에서 고른 머리(haiku·sonnet·opus). 비우면 카드에 적힌 모델."""
    model = model if model in MODELS else ""
    with LOCK:
        if EXP_ID in RUNNING:
            raise ValueError("실험노트 담당이 다른 노트를 정리하는 중이에요 — 끝나면 다시 눌러 주세요")
        inp = EX.tidy_input(vault, name, request)
        label = f"노트 정리 · {name[:-3]}" + (f" ({model})" if model else "") + \
            (f" — 요청: {request.strip()[:60]}" if request.strip() else "")
        job = {"id": datetime.now().strftime("%y%m%d%H%M%S") + "ex", "emp": EXP_ID, "task": label,
               "status": "진행 중", "started": now(), "ended": "", "result": "", "cost": None, "note": name,
               "model": model}
        RUNNING[EXP_ID] = job
    save_job(job)

    def go():
        try:
            args = [CLAUDE, "-p", "--agent", "expnote-writer", "--tools", "", "--output-format", "json",
                    "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands"] + \
                (["--model", model] if model else [])
            p = subprocess.run(args, input=inp, capture_output=True, text=True, encoding="utf-8", cwd=ROOT,
                               timeout=10 * 60, creationflags=subprocess.CREATE_NO_WINDOW, env=JOB_ENV)
            out = json.loads(p.stdout)
            job["cost"] = out.get("total_cost_usd")
            if out.get("is_error"):
                raise ValueError((out.get("result") or "실패")[:300])
            title, body = EX.tidy_parse(out.get("result") or "")
            job.update(status="완료", result=f"정리 완료 (저장 전) → {title}", proposal={"title": title, "body": body})
        except json.JSONDecodeError:
            job.update(status="실패", result=((p.stdout or "")[-300:] + (p.stderr or "")[-300:]).strip())
        except subprocess.TimeoutExpired:
            job.update(status="실패", result="10분이 지나 멈췄어요.")
        except Exception as ex:  # noqa
            job.update(status="실패", result=str(ex)[:500])
        _finish(EXP_ID, job)
    threading.Thread(target=go, daemon=True).start()
    return job


def last_tidy():
    return next((j for j in jobs_all() if j["emp"] == EXP_ID), None)


# ------------------------------------------------------------------ 출근·퇴근 (사장이 버튼으로 정함, 일하는 중이면 자동 출근)
DUTY = os.path.join(DATA, "duty.json")


def duty_all():
    return read_json(DUTY, {})


def set_duty(eid, on):
    d = duty_all()
    if bool(d.get(eid)) != bool(on):
        d[eid] = bool(on)
        os.makedirs(DATA, exist_ok=True)
        write_json(DUTY, d)


# ------------------------------------------------------------------ 발령 (옥상 정원) — 퇴사 말고 책상만 빼 두기
def transfer(reg, eid):
    """책상을 빼고 옥상 정원 선베드로. 카드·업무일지·기록은 그대로, 언제든 복귀."""
    e = find_emp(reg, eid)
    if e.get("dept") == L.ROOF:
        raise ValueError("이미 옥상 정원에 있어요")
    if eid in RUNNING or QUEUE.get(eid):
        raise ValueError(f"{e['name']}{josa_ig(e['name'])} 일하는 중이에요 — 끝난 뒤 발령해 주세요")
    boss = [o["name"] for o in reg["employees"] if o.get("fix_by") == eid and o.get("dept") != L.ROOF]
    if boss:
        raise ValueError(f"{', '.join(boss)}의 결재 수리를 맡고 있어요 — 발령하면 수리를 못 해요")
    used = {o["slot"] for o in reg["employees"] if o.get("dept") == L.ROOF}
    free = [k for k in range(len(L.LOUNGERS)) if k not in used]
    if not free:
        raise ValueError(f"옥상 선베드가 꽉 찼어요({len(L.LOUNGERS)}자리) — 먼저 한 명을 복귀시켜 주세요")
    backup(REG)
    home, old = e["dept"], e["slot"]
    for o in reg["employees"]:                      # 그 부서 뒷자리 직원은 한 칸씩 당겨 앉음
        if o.get("dept") == home and o["slot"] > old:
            o["slot"] -= 1
    dep = next((d for d in reg["departments"] if d["id"] == home), None)
    if dep:
        dep["desks"] = max(0, dep.get("desks", 2) - 1)   # 책상 빼기
    e.update(dept=L.ROOF, slot=free[0], home=home, roof_since=date.today().isoformat())
    write_json(REG, reg)
    set_duty(eid, False)
    redraw()
    return e["name"]


def recall(reg, eid, dept):
    """옥상에서 복귀: 고른 부서(기본 = 원래 부서)에 책상을 잡고 바로 출근."""
    e = find_emp(reg, eid)
    if e.get("dept") != L.ROOF:
        raise ValueError("옥상 정원에 있지 않아요")
    ids = [d["id"] for d in reg["departments"]]
    dept = dept if dept in ids else e.get("home") if e.get("home") in ids else ids[0]
    backup(REG)
    e["dept"], e["slot"] = dept, -1
    e["slot"] = free_slot(reg, dept)               # 빈 책상이 없으면 하나 늘림
    e.pop("home", None)
    e.pop("roof_since", None)
    write_json(REG, reg)
    set_duty(eid, True)
    redraw()
    return next(d["name"] for d in reg["departments"] if d["id"] == dept)


def remove_desk(reg, dept, slot):
    """빈 책상 하나 없애기 — 뒤 번호 직원은 한 칸씩 당겨 앉힌다."""
    dep = next((d for d in reg["departments"] if d["id"] == dept), None)
    if not dep or not (0 <= slot < dep.get("desks", 2)):
        raise ValueError("책상을 찾지 못했어요")
    if any(e["dept"] == dept and e["slot"] == slot for e in reg["employees"]):
        raise ValueError("직원이 있는 자리는 없앨 수 없어요")
    backup(REG)
    for e in reg["employees"]:
        if e["dept"] == dept and e["slot"] > slot:
            e["slot"] -= 1
    dep["desks"] = dep.get("desks", 2) - 1
    write_json(REG, reg)
    redraw()


# ------------------------------------------------------------------ 아침 브리핑 (토큰 0 — 있는 노트·기록만 모음)
NEWS_DIR = os.path.join("취업준비", "제약바이오_뉴스")


def briefing():
    reg = registry()
    V = reg["vault"]
    out = {"date": DL.label(date.today())}
    # 오늘 할 일
    try:
        v = DL.view(V, roll_ok=reg.get("daily_roll_on_open", True))
        todo = [(s["title"], i["text"].split("\n")[0]) for s in v.get("sections", []) for i in s["items"] if not i["done"]]
        out["todo"] = [{"sec": a, "text": b} for a, b in todo[:8]]
        out["todoLeft"], out["todoDone"] = v.get("left", 0), v.get("finished", 0)
    except Exception:  # noqa
        out["todo"], out["todoLeft"], out["todoDone"] = [], 0, 0
    # 어제 끝낸 일
    y = date.today() - timedelta(days=1)
    while y.weekday() >= 5 and (date.today() - y).days < 4:   # 월요일이면 지난 금요일
        y -= timedelta(days=1)
    done = []
    p = DL.note_path(V, y)
    if os.path.exists(p):
        for line in DL.read(p).split("\n"):
            m = DL.ITEM.match(line)
            if m and m.group(2) in "xX" and m.group(3).strip():
                done.append(m.group(3).strip())
    out["yesterday"], out["yesterdayLabel"] = done[:8], DL.label(y)
    # 결재함
    box = inbox()
    out["pending"] = [{"who": b["name"], "what": re.sub(r"\s+—.*$", "", p_)[:80]}
                      for b in box for it in b["items"] for p_ in it["pending"]]
    reps = [it for b in box for it in b["items"]]
    out["reports"], out["unread"] = len(reps), sum(1 for it in reps if not it["seen"])
    # 오늘(없으면 가장 최근) 뉴스 제목 3개
    nd, news = os.path.join(V, NEWS_DIR), None
    if os.path.isdir(nd):
        cands = []
        for root, _, files in os.walk(nd):
            cands += [os.path.join(root, f) for f in files if f.endswith("제약바이오 뉴스.md")]
        if cands:
            news = max(cands, key=os.path.basename)
    if news:
        heads = [re.sub(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", lambda m: m.group(2) or m.group(1), l[4:]).replace("후속: ", "").strip()
                 for l in read_text(news).splitlines() if l.startswith("### ")]
        out["news"], out["newsDate"] = heads[:3], os.path.basename(news)[:8]
    else:
        out["news"], out["newsDate"] = [], ""
    # 이번 달 비용
    month = datetime.now().strftime("%Y-%m")
    out["monthCost"] = round(sum(j.get("cost") or 0 for j in jobs_all() if j["started"].startswith(month)), 2)
    return out


# ------------------------------------------------------------------ 파일 맡기기 (직원 책상에 끌어다 놓기)
# 명부의 "drop": {"accept": [확장자], "how": "card"|"expnote", "hint": 놓으면 무엇을 하는지, "ask": 메모 칸 안내}
DROPS = os.path.join(DATA, "drops")
MAX_DROP = 3 * 1024 ** 3
BATCH = re.compile(r"^[\w-]{4,40}$")


def drop_dir(eid, batch):
    if not BATCH.match(batch or "") or not re.match(r"^[\w-]+$", eid or ""):
        raise ValueError("잘못된 파일 묶음")
    return os.path.join(DROPS, eid, batch)


def save_drop(reg, eid, batch, name, rfile, length):
    """올라온 파일 하나를 data/drops/<직원>/<묶음>/ 에 그대로 저장(조금씩 받아 씀)."""
    e = find_emp(reg, eid)
    acc = ((e or {}).get("drop") or {}).get("accept", [])
    if not acc:
        raise ValueError("이 직원은 파일을 받지 않아요")
    name = BAD_NAME.sub("_", os.path.basename(name.replace("\\", "/")).strip()) or "file"
    if os.path.splitext(name)[1].lower() not in acc:
        raise ValueError(f"{e['name']}{josa_ig(e['name'])} {' · '.join(acc)} 파일만 받아요")
    if length > MAX_DROP:
        raise ValueError("파일이 너무 커요 (3 GB까지)")
    d = drop_dir(eid, batch)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "wb") as f:
        left = length
        while left > 0:
            chunk = rfile.read(min(1 << 20, left))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    if left > 0:
        raise ValueError("파일을 다 받지 못했어요 — 다시 놓아 주세요")
    return name


def start_drop(reg, eid, batch, memo):
    """놓고 간 파일로 일 시작 — 직원마다 다르게."""
    e = find_emp(reg, eid)
    how = ((e or {}).get("drop") or {}).get("how")
    if not how:
        raise ValueError("이 직원은 파일을 받지 않아요")
    if e.get("dept") == L.ROOF:
        raise ValueError(f"{e['name']}{josa_ig(e['name'])} 옥상 정원에 발령 중이에요 — 복귀시킨 뒤 맡겨 주세요")
    d = drop_dir(eid, batch)
    files = sorted(f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))) if os.path.isdir(d) else []
    if not files:
        raise ValueError("받은 파일이 없어요")
    memo = (memo or "").strip()[:3000]
    names = ", ".join(files[:3]) + (f" 외 {len(files) - 3}개" if len(files) > 3 else "")
    # 실험노트 담당은 사무실 책상에서 파일을 받지 않는다 — 실험 노트 화면에서 노트에 바로 올린다 (26.12.04)
    # AI 직원: 파일 위치를 알려 주고 이 폴더만 더 열어 준다
    task = (memo or e["drop"].get("default", "놓고 간 파일을 읽고 카드의 역할대로 처리해 주세요.")) + \
        "\n\n사장님이 놓고 간 파일 (이 폴더 안에서 읽고, 결과는 카드에 정한 곳에 두세요):\n" + \
        "\n".join(f"- {os.path.join(d, f)}" for f in files) + f"\n(폴더: {d})"
    return start_job(e, task, label=f"파일 · {names}" + (f" — {memo.splitlines()[0][:40]}" if memo else ""), dirs=[d])


# ------------------------------------------------------------------ 비서 업무 지시 (사장님 한마디 → 알맞은 직원에게)
SEC_PROMPT = """너는 'AI 사무실'의 비서다. 사장님 말을 읽고, 직원 명부에서 그 일을 맡을 직원을 골라 지시문을 만든다.
반드시 JSON 객체 하나만 답한다. 다른 글이나 코드블록 표시는 쓰지 않는다.
{"assign": [{"id": "직원 id", "task": "그 직원에게 줄 지시"}], "say": "사장님께 드릴 한두 문장"}
규칙:
- 직원은 명부의 '하는 일'로만 고른다. 맞는 직원이 없으면 assign을 빈 배열로 두고, say에 이유와 함께 직원 채용을 권한다.
- 한 말에 일이 여러 개면 직원마다 나눈다. 같은 직원에게는 지시 하나로 합친다.
- task에는 사장님 말의 내용(회사 이름·날짜·폴더·조건)을 빠짐없이 옮긴다. 사장님이 하지 않은 요구를 지어내지 않는다.
- 종류가 '앱(버튼)'인 직원은 글을 못 받으니 task를 빈 문자열로 둔다.
- 종류가 '앱 화면'인 직원은 사장님이 직접 써야 하니 task를 빈 문자열로 두고, say에 그 앱을 열어 드리겠다고 말한다.
- 파일이 있어야 하는 일(사진 zip, 제출물 zip 같은 것)은 assign하지 말고, say에 그 직원 책상에 파일을 끌어다 놓아 달라고 안내한다.
- say는 존댓말 한두 문장. 느낌표와 이모지는 쓰지 않는다."""


def roster_text(reg):
    lines = []
    for e in reg["employees"]:
        if e.get("kind") == "helper" or e.get("dept") == L.ROOF:   # 발령 직원은 비서가 고르지 않음
            continue
        if e["kind"] == "card":
            c = parse_card(e.get("card"))
            if not c.get("exists"):
                continue
            kind, what = "AI 직원(글로 지시를 받음)", c["description"]
        else:
            r = e.get("run", {})
            kind = "앱(버튼)" if r.get("type") in ("cmd", "console") else "앱 화면"
            what = (e.get("badge") or {}).get("하는 일", e.get("title", ""))
        ex = " / ".join(e.get("examples", [])[:3])
        drop = (e.get("drop") or {}).get("hint")
        lines.append(f"- id={e['id']} | {e['name']} | 종류: {kind} | 하는 일: {' '.join(what.split())[:300]}"
                     + (f" | 예: {ex}" if ex else "") + (f" | 파일을 책상에 놓으면: {drop}" if drop else ""))
    return "\n".join(lines)


def assign(reg, text):
    """비서(haiku, 도구 없음)가 사장님 말을 읽고 직원을 골라 → 사무실이 바로 일을 맡긴다."""
    text = (text or "").strip()
    if not text:
        raise ValueError("무엇을 시킬지 적어 주세요")
    args = [CLAUDE, "-p", "--model", "haiku", "--system-prompt", SEC_PROMPT, "--tools", "", "--output-format", "json",
            "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands"]
    inp = f"<직원 명부>\n{roster_text(reg)}\n</직원 명부>\n\n<사장님 말>\n{text[:3000]}\n</사장님 말>"
    p = subprocess.run(args, input=inp, capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=180,
                       creationflags=subprocess.CREATE_NO_WINDOW, env=JOB_ENV)
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise ValueError("비서가 답하지 못했어요: " + ((p.stderr or p.stdout or "")[-200:]).strip())
    raw = out.get("result") or ""
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        plan = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        plan = {}
    if not plan:
        plan = {"assign": [], "say": raw.strip()[:300] or "지시를 이해하지 못했어요. 조금 더 자세히 말씀해 주세요."}
    started, opens, errors = [], [], []
    for a in (plan.get("assign") or [])[:5]:
        e = find_emp(reg, str(a.get("id", "")))
        if not e or e.get("kind") == "helper":
            continue
        r = e.get("run", {})
        try:
            if e["kind"] == "card":
                j = start_job(e, (a.get("task") or text).strip())
                started.append({"id": e["id"], "name": e["name"], "task": a.get("task") or text, "status": j["status"]})
            elif r.get("type") in ("cmd", "console"):
                j = start_job(e, "")
                started.append({"id": e["id"], "name": e["name"], "task": r.get("label", "실행"), "status": j["status"]})
            elif r.get("type") == "url":
                opens.append({"id": e["id"], "name": e["name"], "label": r.get("label", "앱 열기")})
        except ValueError as ex:
            errors.append(f"{e['name']}: {ex}")
    say = str(plan.get("say") or "").strip()
    save_job({"id": datetime.now().strftime("%y%m%d%H%M%S") + "se", "emp": "secretary", "status": "완료",
              "task": "비서 · " + text.splitlines()[0][:40], "started": now(), "ended": now(),
              "result": say + "".join(f"\n- {s['name']}: {s['task']}" for s in started), "cost": out.get("total_cost_usd")})
    return {"say": say, "started": started, "opens": opens, "errors": errors, "cost": out.get("total_cost_usd")}


# ------------------------------------------------------------------ 사원증 (입사일·출입 구역)
def joined_of(e, mine):
    """입사일: 명부에 적힌 날 → 직원 카드가 생긴 날 → 첫 일 기록. 모르면 빈칸(창립 멤버)."""
    if e.get("joined"):
        return e["joined"]
    p = e.get("card", "")
    if p and os.path.exists(p):
        return datetime.fromtimestamp(os.path.getctime(p)).strftime("%Y-%m-%d")
    return mine[-1]["started"][:10] if mine else ""


def access_of(e, vault):
    """이 직원이 들어갈 수 있는 곳(사원증 '출입 구역')."""
    short = lambda p: p.replace(os.path.expanduser("~"), "~")  # noqa: E731
    if e.get("kind") == "card":
        out = ["옵시디언 볼트"] + [short(d) for d in e.get("add_dirs", [])]
        tools = parse_card(e.get("card")).get("tools", [])
        if "WebSearch" in tools or "WebFetch" in tools:
            out.append("인터넷 검색")
        return out
    if e.get("kind") == "helper":
        return ["팀장이 연 작업 폴더만"]
    r = e.get("run", {})
    return [short(r["cwd"])] if r.get("cwd") else ["자기 앱 화면"]


# ------------------------------------------------------------------ state
def state():
    reg = registry()
    lay = L.compute(reg)
    box = {b["id"]: b for b in inbox()}
    jobs, month = jobs_all(), datetime.now().strftime("%Y-%m")   # 이번 달 직원별 비용(지난 일의 기록을 더할 뿐, 토큰 0)
    emps, duty = [], duty_all()
    for e in reg["employees"]:
        d = {k: v for k, v in e.items() if k not in ("look",)}
        if e["kind"] == "card":
            d["cardInfo"] = parse_card(e.get("card"))
        if e.get("dept") == L.ROOF:                   # 발령: 옥상 선베드
            d["pos"], d["deskXY"], d["roof"] = L.roof_spot(e["slot"]), None, True
        else:
            desk = L.seat(lay, e) or lay["desks"][0]
            d["pos"] = [desk["x"] + 9, desk["y"] - 16]
            d["deskXY"] = [desk["x"], desk["y"]]
        d["unseen"] = box.get(e["id"], {}).get("unseen", 0)
        d["pending"] = box.get(e["id"], {}).get("pending", 0)
        d["working"] = RUNNING.get(e["id"])
        if e.get("kind") == "helper" and RUNNING.get(e.get("lead")):   # 팀원: 팀장이 일하면 같이 일함
            d["working"] = dict(RUNNING[e["lead"]], helper=True)
        if d["working"] and not duty.get(e["id"]):   # 일 시키면 알아서 출근
            set_duty(e["id"], True)
            duty[e["id"]] = True
        d["duty"] = bool(duty.get(e["id"]))
        d["queue"] = [j["task"] for j, _ in QUEUE.get(e["id"], [])]
        mine = [j for j in jobs if j["emp"] == e["id"]]
        d["monthCost"] = round(sum(j.get("cost") or 0 for j in mine if j["started"].startswith(month)), 4)
        d["monthJobs"] = sum(1 for j in mine if j["started"].startswith(month))
        d["lastJob"] = mine[0]["started"] if mine else ""
        d["trained"] = len(trained(e["id"]))
        d["joined"] = joined_of(e, mine)
        d["access"] = access_of(e, reg["vault"])
        if e["id"] == "news":
            n = news_status(e)
            d["lastRun"] = n["kst"] if n else ""
        emps.append(d)
    used = {(e["dept"], e["slot"]) for e in reg["employees"]}
    desks = [dict(dk, used=(dk["dept"], dk["slot"]) in used) for dk in lay["desks"]]
    return {"employees": emps, "desks": desks, "departments": lay["departments"], "toolLabels": TOOL_LABELS,
            "models": MODELS, "bossDuty": bool(duty.get("boss")), "entrances": lay.get("entrances", []), "vaultName": reg.get("vault_name", ""), "W": lay["W"], "H": lay["H"],
            "hall": lay["hall"], "corridors": lay["corridors"], "lounges": lay["lounges"], "bossX": lay["bossX"], "split": lay["split"],
            "elev": L.ELEV, "roof": {"door": L.ROOF_DOOR, "hut": L.ROOF_HUT, "loungers": L.LOUNGERS, "lane": L.ROOF_LANE, "sky": L.ROOF_SKY}}


# ------------------------------------------------------------------ 채용
REPORTS = os.path.join(ROOT, "reports")
SLUG = re.compile(r"^[a-z][a-z0-9-]{2,30}$")


def shade(hexcol, f):
    """색을 밝게(f>1)·어둡게(f<1)"""
    h = hexcol.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    c = lambda v: max(0, min(255, int(v * f if f < 1 else v + (255 - v) * (f - 1))))  # noqa
    return "#%02x%02x%02x" % (c(r), c(g), c(b))


def free_slot(reg, dept):
    """그 부서의 빈 책상 번호. 없으면 책상을 하나 늘린다."""
    dep = next(d for d in reg["departments"] if d["id"] == dept)
    used = {e["slot"] for e in reg["employees"] if e["dept"] == dept}
    for k in range(dep.get("desks", 2)):
        if k not in used:
            return k
    dep["desks"] = dep.get("desks", 2) + 1
    return dep["desks"] - 1


def card_text(slug, name, title, role, folders, web, model, vault, worklog):
    tools = ["Read", "Glob", "Grep", "Edit", "Write"] + (["WebSearch", "WebFetch"] if web else [])
    area = "\n".join(f"  - `{f}`" for f in folders) if folders else "  - 사장이 지시에서 짚어 준 폴더만"
    desc = f"{name}(사장님 회사 직원). {title}. " + " ".join(role.split())[:160]
    return f"""---
name: {slug}
description: {desc}
tools: {", ".join(tools)}
model: {model}
---

# 직원 카드 — {name}

## 역할
{role.strip()}

## 담당 구역
- 볼트: `{vault}`
- 일하는 곳 (볼트 기준 경로, 이 안에서만 읽고 쓴다):
{area}
- 업무일지: `{worklog}`
- 볼트 전체를 한꺼번에 검색하지 않는다. OneDrive가 볼트 전체를 내려받는 사고가 있었다. 검색은 위 폴더 안에서만 한다.

## 규칙
- 모든 글은 한국어로 쓴다.
- **보고는 짧게, 핵심만.** '한 일'은 한 줄(60자 이내)로 결과만 쓴다 (예: '맨 위 칸 파일 610개 분류안 작성'). 읽은 파일 목록·과정은 쓰지 않는다. '사장 확인 필요'는 꼭 사장이 알아야 할 것만, 한 건에 한 줄.
- 원문에 없는 내용은 지어내지 않는다. 모르는 것은 `[사장 확인 필요]`로 남긴다.
- 파일 이름에 `:` 같은 윈도우 금지 문자를 쓰지 않는다 (1:3 → 1대3).
- 노트 내용 고치기·새 노트 만들기는 혼자 해도 된다.
- **사장 결재가 필요한 일:** 파일 옮기기, 이름 바꾸기, 지우기, 새 폴더 만들기. 직접 하지 말고 업무일지 "결재 대기"에 아래 형식으로 한 줄에 하나씩 적는다. 사장이 승인하면 사무실 앱이 그대로 처리한다.
  - 옮기기: `원래 경로` → `옮길 폴더`
  - 이름 바꾸기: `원래 경로` → `새 이름`
  - 지우기: `경로`  (볼트 밖 보관함으로 옮겨져 되살릴 수 있다)
  - 새 폴더: `경로`
  - 경로는 볼트 기준 (예: `취업준비/자소서/옛 메모.md`). 왜 필요한지는 같은 줄 끝에 ` — 이유`로 짧게 붙인다.
  - 한 폴더 안의 여러 파일은 이름 패턴 한 줄로 묶는다: 옮기기: `폴더/BASIC*.csv` → `옮길 폴더` (지우기도 같음, `*`는 마지막 이름에만, 하위 폴더는 안 들어감)

## 보고
일이 끝날 때마다 업무일지 맨 위(제목 줄 바로 아래)에 적고, 채팅으로도 짧게 답한다.
```
## YYYY-MM-DD · 업무 이름   (시각은 쓰지 않는다)
- 한 일: 만든·고친 노트 [[링크]]
- 사장 확인 필요: … (없으면 "없음")
- 결재 대기:
  - 옮기기: `…` → `…` — 이유
  (없으면 "없음")
```
"""


def hire(reg, req):
    name = (req.get("name") or "").strip()[:20]
    title = (req.get("title") or "").strip()[:40]
    role = (req.get("role") or "").strip()
    if not name or not role:
        raise ValueError("이름과 맡길 역할은 꼭 적어 주세요")
    if BAD_NAME.search(name):
        raise ValueError("이름에 쓸 수 없는 글자가 있어요")
    slug = (req.get("slug") or "").strip().lower()
    if not slug:   # 자동 이름: staff-날짜시각, 겹치면 -2, -3 …
        base = slug = "staff-" + datetime.now().strftime("%y%m%d%H%M")
        n = 2
        while os.path.exists(os.path.join(AGENTS, slug + ".md")) or find_emp(reg, slug):
            slug, n = f"{base}-{n}", n + 1
    if not SLUG.match(slug):
        raise ValueError("영문 이름은 소문자·숫자·-만, 3~31자")
    card = os.path.join(AGENTS, slug + ".md")
    if os.path.exists(card) or find_emp(reg, slug):
        raise ValueError("같은 영문 이름의 직원이 이미 있어요")
    folders = []
    for f in req.get("folders", []):
        f = f.strip().strip("\\/")
        if f:
            if not os.path.isdir(vault_path(reg["vault"], f)):   # 볼트 안의 실제 폴더인지 확인
                raise ValueError(f"볼트에 없는 폴더예요: {f} — 볼트 전체를 맡기려면 비워 두세요")
            folders.append(f.replace("\\", "/"))
    dept = req.get("dept")
    if dept == "__new__":
        dn = (req.get("newDept") or "").strip()[:12]
        if not dn:
            raise ValueError("새 부서 이름을 적어 주세요")
        dept = "d" + datetime.now().strftime("%y%m%d%H%M%S")
        reg["departments"].append({"id": dept, "name": dn, "desks": 2})
    if not any(d["id"] == dept for d in reg["departments"]):
        raise ValueError("부서를 골라 주세요")
    model = req.get("model") if req.get("model") in MODELS else "sonnet"
    os.makedirs(REPORTS, exist_ok=True)
    worklog = os.path.join(REPORTS, f"{name} 업무일지.md")
    if not os.path.exists(worklog):
        with open(worklog, "w", encoding="utf-8") as f:
            f.write(f"# {name} 업무일지\n")
    with open(card, "w", encoding="utf-8", newline="\n") as f:
        f.write(card_text(slug, name, title, role, folders, bool(req.get("web")), model, reg["vault"], worklog))
    lk = req.get("look", {})
    hair, top = lk.get("hair", "#6b3e22"), lk.get("top", "#5b8dd6")
    look = {"palette": {"h": hair, "H": shade(hair, 1.35), "c": top, "C": shade(top, .72),
                        "t": lk.get("tie", "#ffffff"), "p": "#3b3f55", "q": "#c9ced6", "Q": "#eef1f5",
                        "g": "#2a2633", "k": "#111015", "plaid": bool(lk.get("plaid"))},
            "extras": [x for x in lk.get("extras", []) if x in ("glasses", "sunglasses", "headset", "long_hair")]}
    reg["employees"].append({"id": slug, "name": name, "title": title, "kind": "card", "card": card,
                             "worklog": worklog, "add_dirs": [REPORTS], "dept": dept,
                             "slot": free_slot(reg, dept), "examples": [], "look": look,
                             "joined": date.today().isoformat()})
    backup(REG)
    write_json(REG, reg)
    redraw()
    return slug


def fire(reg, eid):
    """퇴사: 명부에서 빼고 카드는 data/retired로 옮겨 둔다(되돌릴 수 있게). 업무일지는 그대로 둔다."""
    e = find_emp(reg, eid)
    if eid in RUNNING or QUEUE.get(eid):
        raise ValueError(f"{e['name']}{josa_ig(e['name'])} 일하는 중이에요 — 끝난 뒤 퇴사시켜 주세요")
    boss = [o["name"] for o in reg["employees"] if o.get("fix_by") == eid]
    if boss:
        raise ValueError(f"{', '.join(boss)}의 결재 수리를 맡고 있어요 — 먼저 그 일을 넘겨야 해요")
    stamp = datetime.now().strftime("%y%m%d%H%M%S")
    rdir = os.path.join(DATA, "retired", f"{stamp}-{eid}")
    os.makedirs(rdir, exist_ok=True)
    p = e.get("card", "")
    if e["kind"] == "card" and safe_card_path(p) and os.path.exists(p):
        shutil.move(p, os.path.join(rdir, os.path.basename(p)))   # 카드를 치워야 claude가 더 못 부름
    write_json(os.path.join(rdir, "employee.json"), e)            # 명부 한 줄도 보관 → 재입사 때 씀
    backup(REG)
    reg["employees"] = [o for o in reg["employees"] if o["id"] != eid]
    write_json(REG, reg)
    redraw()
    return e["name"]


def redraw():
    subprocess.run([sys.executable, os.path.join(ROOT, "art", "draw.py")], cwd=ROOT,
                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=60)


# ------------------------------------------------------------------ http
class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=STATIC, **kw)

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/state":
            return self.send(state())
        if path == "/api/briefing":
            return self.send(briefing())
        if path == "/api/inbox":
            return self.send(inbox())
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
        try:
            V = registry()["vault"]
            if path == "/api/expnote/list":
                return self.send({"notes": EX.listing(V), "running": RUNNING.get(EXP_ID), "last": last_tidy()})
            if path == "/api/expnote/get":
                return self.send(EX.get(V, q.get("name", "")))
            if path == "/api/expnote/file":   # 노트 칸 아래 그림 미리보기 (노트가 링크한 그림만)
                src = EX.image_of(V, q.get("name", ""), q.get("t", ""))
                with open(src, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(src)[0] or "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                return self.wfile.write(data)
            if path == "/api/expnote/zip":   # 노션 '가져오기'용 파일(노트 + 그림)
                data, fn, _ = EX.notion_zip(V, q.get("name", ""))
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(fn))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            if path == "/api/daily":
                with LOCK:
                    # 이 PC에서 창을 열 때 오늘 노트를 만들지(daily_roll_on_open, 기본 켬) — 두 PC가 같은 볼트를 쓸 때 끌 수 있음
                    return self.send(DL.view(V, roll_ok=registry().get("daily_roll_on_open", True)))
        except Exception as ex:  # noqa
            return self.send({"error": str(ex)}, 400)
        return super().do_GET()

    def do_POST(self):
        # 다른 사이트가 이 서버에 쓰기 요청을 못 보내게 출처 확인
        origin = self.headers.get("Origin", "")
        if origin and origin not in (f"http://{HOST}:{PORT}", f"http://localhost:{PORT}"):
            return self.send({"error": "허용되지 않은 출처"}, 403)
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/drop":   # 파일 올리기 (본문 = 파일 바이트 그대로, 이름은 주소에) — 큰 파일이라 잠금 밖에서
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
            try:
                n = int(self.headers.get("Content-Length", 0))
                return self.send({"ok": True, "name": save_drop(registry(), q.get("id", ""), q.get("batch", ""),
                                                                q.get("name", ""), self.rfile, n)})
            except Exception as ex:  # noqa
                self.close_connection = True
                return self.send({"error": str(ex)}, 400)
        if path == "/api/expnote/upload":   # 실험 노트에 파일 올리기 → 실험 노트/첨부/<노트>/ (본문 = 파일 바이트)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
            try:
                n = int(self.headers.get("Content-Length", 0))
                return self.send({"ok": True, **EX.save_attach(registry()["vault"], q.get("name", ""), q.get("file", ""),
                                                               self.rfile, n)})
            except Exception as ex:  # noqa
                self.close_connection = True
                return self.send({"error": str(ex)}, 400)
        try:
            req = self.body()
            if path == "/api/assign":   # 비서 업무 지시 — 비서가 생각하는 동안 다른 요청을 막지 않게 잠금 밖에서
                return self.send({"ok": True, **assign(registry(), req.get("text", ""))})
            with LOCK:
                reg = registry()
                if path == "/api/duty":    # 출근·퇴근
                    if req.get("id") != "boss" and not find_emp(reg, req.get("id")):
                        return self.send({"error": "직원을 찾지 못함"}, 400)
                    if (find_emp(reg, req.get("id")) or {}).get("dept") == L.ROOF and req.get("on"):
                        return self.send({"error": "옥상 정원에 발령 중이에요 — 복귀시키면 출근해요"}, 400)
                    set_duty(req["id"], bool(req.get("on")))
                    return self.send({"ok": True})
                if path == "/api/desk/remove":   # 빈 자리 없애기
                    remove_desk(reg, req.get("dept"), int(req.get("slot", -1)))
                    return self.send({"ok": True})
                if path == "/api/redraw":  # 책상 배치가 바뀌면 그림 다시 생성
                    redraw()
                    return self.send({"ok": True})
                if path == "/api/hire":    # 채용: 카드·업무일지·자리·그림을 한 번에
                    return self.send({"ok": True, "id": hire(reg, req)})
                if path == "/api/dept":   # 부서 이름 바꾸기
                    dep = next((d for d in reg["departments"] if d["id"] == req.get("dept")), None)
                    if not dep or not req.get("name", "").strip():
                        return self.send({"error": "부서를 찾지 못함"}, 400)
                    dep["name"] = req["name"].strip()[:12]
                    backup(REG)
                    write_json(REG, reg)
                    return self.send({"ok": True})
                V = reg["vault"]
                if path == "/api/expnote/new":
                    return self.send({"ok": True, "name": EX.new(V, req.get("title", ""))})
                if path == "/api/expnote/save":
                    return self.send({"ok": True, "name": EX.save(V, req["name"], req.get("title"),
                                                                  req.get("meta"), req.get("body", ""))})
                if path == "/api/expnote/tidy":
                    if req.get("body") is not None:   # 화면에 쓴 것을 먼저 저장하고 정리
                        req["name"] = EX.save(V, req["name"], req.get("title"), req.get("meta"), req["body"])
                    return self.send({"ok": True, "job": tidy_job(V, req["name"], str(req.get("request", ""))[:2000],
                                                                  str(req.get("model", "")))})
                if path == "/api/expnote/delete":   # 휴지통으로
                    run = RUNNING.get(EXP_ID)
                    if run and run.get("note") == req.get("name"):
                        return self.send({"error": "AI가 정리하는 중인 노트예요 — 끝난 뒤 지워 주세요"}, 400)
                    EX.delete(V, req["name"])
                    return self.send({"ok": True})
                if path == "/api/expnote/openfolder":   # 이 노트 첨부 폴더를 탐색기로
                    EX.open_attach(V, req["name"])
                    return self.send({"ok": True})
                if path == "/api/expnote/copy":   # 노션 붙여넣기용 글(그림은 자리 표시)
                    md, _, missing = EX.to_notion(V, req["name"], False)
                    return self.send({"ok": True, "text": md, "missing": missing})
                if path == "/api/daily/add":
                    DL.add(V, req.get("section", -1), req.get("text", ""))
                    return self.send({"ok": True})
                if path == "/api/daily/toggle":
                    DL.toggle(V, req["line"], req["text"])
                    return self.send({"ok": True})
                if path == "/api/daily/edit":
                    DL.edit(V, req["line"], req["old"], req.get("text", ""))
                    return self.send({"ok": True})
                if path == "/api/daily/rename":
                    DL.rename(V, req["line"], req["old"], req.get("title", ""))
                    return self.send({"ok": True})
                if path == "/api/daily/remove":
                    DL.remove(V, req["line"], req["text"])
                    return self.send({"ok": True})
                e = find_emp(reg, req.get("id", ""))
                if not e:
                    return self.send({"error": "없는 직원"}, 404)
                if path == "/api/open":   # 앱 직원 열기: 꺼져 있으면 그 앱의 시작 파일로 켠다(앱이 창을 스스로 염)
                    r = e.get("run", {})
                    if r.get("type") != "url":
                        return self.send({"error": "열 앱이 없는 직원"}, 400)
                    if e.get("dept") == L.ROOF:
                        return self.send({"error": f"{e['name']}{josa_ig(e['name'])} 옥상 정원에 발령 중이에요 — 복귀시킨 뒤 열어 주세요"}, 400)
                    with socket.socket() as so:
                        alive = so.connect_ex(("127.0.0.1", int(r["port"]))) == 0
                    if not alive:   # 사무실 앱이 꺼져도 계속 돌도록 떼어서 실행
                        subprocess.Popen(r["start"], cwd=r["cwd"], env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                         start_new_session=(sys.platform != "win32"),
                                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
                        for _ in range(30):   # 최대 15초 켜지기를 기다림
                            time.sleep(0.5)
                            with socket.socket() as so:
                                if so.connect_ex(("127.0.0.1", int(r["port"]))) == 0:
                                    break
                    return self.send({"ok": True, "url": r["url"], "started": not alive,
                                      "opensSelf": (not alive) and r.get("opens_self", False)})
                if path == "/api/transfer":   # 발령 (옥상 정원)
                    return self.send({"ok": True, "name": transfer(reg, e["id"])})
                if path == "/api/recall":     # 복귀
                    return self.send({"ok": True, "dept": recall(reg, e["id"], req.get("dept"))})
                if path == "/api/fire":   # 퇴사
                    return self.send({"ok": True, "name": fire(reg, e["id"])})
                if path == "/api/run":
                    return self.send({"ok": True, "job": start_job(e, req.get("task", ""))})
                if path == "/api/redo":   # 보고 돌려보내기 → 다시 하기 (+ 규칙으로 남기기)
                    j, ruled = redo(reg, e["id"], req.get("key", ""), req.get("reason", ""), bool(req.get("keep", True)))
                    return self.send({"ok": True, "job": j, "ruled": ruled})
                if path == "/api/drop/go":   # 놓고 간 파일로 일 시작
                    return self.send({"ok": True, "job": start_drop(reg, e["id"], req.get("batch", ""), req.get("memo", ""))})
                if path == "/api/profile":
                    e["name"] = req["name"].strip()[:20] or e["name"]
                    e["title"] = req["title"].strip()[:40]
                    nd = req.get("dept")
                    moved = False
                    if nd and nd != e["dept"] and any(d["id"] == nd for d in reg["departments"]):
                        e["dept"], e["slot"] = nd, -1          # 부서 이동 = 그 부서 빈 책상(없으면 책상 늘림)
                        e["slot"] = free_slot(reg, nd)
                        moved = True
                    if e["kind"] == "app" and isinstance(req.get("badge"), dict):
                        e["badge"] = {k: str(v)[:400] for k, v in req["badge"].items()}
                    backup(REG)
                    write_json(REG, reg)
                    if moved:
                        redraw()
                    return self.send({"ok": True, "moved": moved})
                if path == "/api/card":
                    p = e.get("card", "")
                    if e["kind"] != "card" or not safe_card_path(p) or not os.path.exists(p):
                        return self.send({"error": "고칠 수 있는 카드가 없음"}, 400)
                    old = parse_card(p)
                    write_card(p, {"name": old["name"], "description": req["description"],
                                   "tools": req["tools"], "model": req["model"], "body": req["body"]})
                    return self.send({"ok": True, "card": parse_card(p)})
                if path == "/api/seen":   # 보관하기 (back=True면 결재함으로 꺼내기)
                    mark_seen(e["id"], req["key"], not req.get("back"))
                    return self.send({"ok": True})
                if path == "/api/decide":
                    return self.send({"ok": True, "msg": decide(e["id"], req["key"], req["item"], req["verdict"])})
            return self.send({"error": "없는 주소"}, 404)
        except Exception as ex:  # noqa
            return self.send({"error": str(ex)}, 500)


def port_busy():
    with socket.socket() as s:
        return s.connect_ex((HOST, PORT)) == 0


def main():
    os.makedirs(DATA, exist_ok=True)
    url = f"http://{HOST}:{PORT}/"
    if port_busy():  # 이미 켜져 있으면 창만 연다
        webbrowser.open(url)
        return
    recover_jobs()
    srv = ThreadingHTTPServer((HOST, PORT), H)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    print("AI 사무실:", url)
    srv.serve_forever()


if __name__ == "__main__":
    main()
