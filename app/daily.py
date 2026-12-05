"""데일리 노트 비서(토큰 0).
- roll: 오늘 노트가 없으면 가장 최근 노트를 복사해 만들고, 체크한 항목([x])은 빼서 월별 완료 기록에 모은다.
- 앱 화면용: 오늘 노트 읽기·체크 토글·항목 추가·지우기.
명령줄: pythonw daily.py --roll   (작업 스케줄러가 매일 아침 부름)
"""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

FOLDER = "데일리 노트"
WD = "월화수목금토일"
ITEM = re.compile(r"^(\s*)- \[( |x|X)\] ?(.*)$")
HEAD = re.compile(r"^(#{2,6})\s+(.*)$")
NOTION_KEYS = ("NotionID-obs", "link-obs", "autosync-database")


def ind(s):
    return len(s.replace("\t", "    "))


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def write(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    try:
        os.replace(tmp, p)
    except PermissionError:   # OneDrive가 파일을 잡고 있으면 바꿔치기가 막힘 → 직접 덮어씀
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.remove(tmp)


def note_path(vault, d):
    return os.path.join(vault, FOLDER, f"{d:%Y-%m}", f"{d:%Y-%m-%d}.md")


def done_path(vault, d):
    return os.path.join(vault, FOLDER, f"{d:%Y-%m}", f"{d:%Y-%m} 완료 기록.md")


def label(d):
    return f"{d:%Y-%m-%d} ({WD[d.weekday()]})"


def body_of(text):
    m = re.match(r"^---\n.*?\n---\n?", text, re.S)
    return text[m.end():] if m else text


def latest_before(vault, d):
    root = os.path.join(vault, FOLDER)
    if not os.path.isdir(root):
        return None
    for mon in sorted((x for x in os.listdir(root) if re.match(r"^\d{4}-\d{2}$", x)), reverse=True):
        if mon > f"{d:%Y-%m}":
            continue
        days = sorted((x for x in os.listdir(os.path.join(root, mon)) if re.match(r"^\d{4}-\d{2}-\d{2}\.md$", x)),
                      reverse=True)
        for x in days:
            if x[:-3] < f"{d:%Y-%m-%d}":
                return datetime.strptime(x[:-3], "%Y-%m-%d").date()
    return None


def strip_top(body):
    """옛 머리(# 📅 날짜, 요약 줄, 바로 뒤 구분선)를 떼어 낸다."""
    lines = body.split("\n")
    while lines and (not lines[0].strip() or lines[0].startswith("# 📅") or lines[0].startswith("> [!summary]")
                     or lines[0].strip() == "---"):
        lines.pop(0)
    return lines


def carry(lines):
    """체크한 항목과 그 아래 들여쓴 줄을 뺀다 → (남길 줄, 끝낸 항목 글)"""
    keep, done, i = [], [], 0
    while i < len(lines):
        m = ITEM.match(lines[i])
        if m and m.group(2) in "xX":
            base = ind(m.group(1))
            if m.group(3).strip():
                done.append(m.group(3).strip())
            i += 1
            while i < len(lines) and lines[i].strip() and ind(re.match(r"^\s*", lines[i]).group(0)) > base:
                i += 1
            continue
        keep.append(lines[i])
        i += 1
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip("\n")
    return text, done


def header(d, done_n, prev):
    link = f"[[{prev:%Y-%m} 완료 기록]]" if prev else ""
    s = f"> [!summary] 어제({prev:%m-%d}) 끝낸 일 {done_n}개 → {link}" if prev and done_n else ""
    return (f"---\ndate: {d:%Y-%m-%d}\ntags:\n  - daily\n---\n# 📅 {label(d)}\n" + (s + "\n" if s else "") + "\n---\n\n")


def log_done(vault, d, items):
    if not items:
        return
    p = done_path(vault, d)
    text = read(p) if os.path.exists(p) else f"# {d:%Y-%m} 완료 기록\n"
    head = f"## {d:%m-%d} ({WD[d.weekday()]})"
    if head in text:
        return
    text = text.rstrip("\n") + f"\n\n{head}\n" + "\n".join(f"- ✅ {x}" for x in items) + "\n"
    write(p, text)


TEMPLATE_BODY = "## ✅ 할 일\n- [ ] \n"


def roll(vault, today=None):
    d = today or date.today()
    p = note_path(vault, d)
    if os.path.exists(p):
        return {"created": False, "path": p}
    prev = latest_before(vault, d)
    if prev:
        kept, done = carry(strip_top(body_of(read(note_path(vault, prev)))))
        log_done(vault, prev, done)
    else:
        kept, done = TEMPLATE_BODY, []
    write(p, header(d, len(done), prev) + kept + "\n")
    return {"created": True, "path": p, "prev": str(prev or ""), "done": len(done)}


# ------------------------------------------------------------------ 앱 화면용
def view(vault, d=None, roll_ok=True):
    d = d or date.today()
    roll(vault, d) if d == date.today() and roll_ok else None
    p = note_path(vault, d)
    if not os.path.exists(p):
        return {"date": label(d), "sections": [], "exists": False}
    lines = read(p).split("\n")
    start = len(lines) - len(body_of("\n".join(lines)).split("\n"))
    secs = [{"title": "오늘", "line": -1, "items": []}]
    summary = ""
    for n in range(start, len(lines)):
        s = lines[n]
        if s.startswith("> [!summary]"):
            summary = re.sub(r"^> \[!summary\]\s*", "", s).replace("[[", "").replace("]]", "")
        h = HEAD.match(s)
        if h:
            secs.append({"title": h.group(2).strip(), "level": len(h.group(1)), "line": n, "items": []})
            continue
        m = ITEM.match(s)
        if m:
            secs[-1]["items"].append({"line": n, "text": m.group(3), "done": m.group(2) in "xX",
                                      "depth": ind(m.group(1)) // 4})
        elif s.strip() and not s.startswith(("#", ">", "---")) and secs[-1]["items"] and s[:1] in (" ", "\t"):
            secs[-1]["items"][-1]["text"] += "\n" + s.strip()   # 들여쓴 메모 줄은 위 항목에 붙여 보여 줌
    secs = [x for x in secs if x["items"] or x["line"] >= 0]
    left = sum(1 for x in secs for i in x["items"] if not i["done"])
    fin = sum(1 for x in secs for i in x["items"] if i["done"])
    rel = os.path.relpath(p, vault).replace("\\", "/")
    return {"date": label(d), "sections": secs, "summary": summary, "left": left, "finished": fin,
            "file": rel, "exists": True}


def _check_line(lines, n, text):
    if not (0 <= n < len(lines)):
        raise ValueError("노트가 바뀌었어요 — 새로 고쳐 주세요")
    m = ITEM.match(lines[n])
    if not m or m.group(3) != text:
        raise ValueError("노트가 옵시디언에서 바뀌었어요 — 새로 고친 뒤 다시 눌러 주세요")
    return m


def toggle(vault, n, text):
    p = note_path(vault, date.today())
    lines = read(p).split("\n")
    m = _check_line(lines, n, text)
    mark = " " if m.group(2) in "xX" else "x"
    lines[n] = f"{m.group(1)}- [{mark}] {m.group(3)}"
    write(p, "\n".join(lines))


def remove(vault, n, text):
    p = note_path(vault, date.today())
    lines = read(p).split("\n")
    m = _check_line(lines, n, text)
    base, j = ind(m.group(1)), n + 1
    while j < len(lines) and lines[j].strip() and ind(re.match(r"^\s*", lines[j]).group(0)) > base:
        j += 1
    del lines[n:j]
    write(p, "\n".join(lines))


def edit(vault, n, old, text):
    """항목 글 고치기. 첫 줄 = 할 일, 둘째 줄부터 = 아래 들여쓴 세부 내용."""
    rows = [r.rstrip() for r in (text or "").replace("\r", "").split("\n")]
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows or not rows[0].strip():
        raise ValueError("할 일을 적어 주세요")
    p = note_path(vault, date.today())
    lines = read(p).split("\n")
    m = _check_line(lines, n, old)
    pad, j = m.group(1), n + 1
    while j < len(lines) and lines[j].strip() and not ITEM.match(lines[j]) \
            and ind(re.match(r"^\s*", lines[j]).group(0)) > ind(pad):   # 바로 밑 메모 줄만 (하위 할 일은 그대로)
        j += 1
    new = [f"{pad}- [{m.group(2)}] {rows[0].strip()}"]
    for r in rows[1:]:
        r = r.strip()
        if r:
            new.append(f"{pad}\t{r if r.startswith(('- ', '* ')) else '- ' + r}")
    lines[n:j] = new
    write(p, "\n".join(lines))


def rename(vault, n, old, title):
    title = " ".join((title or "").split())
    if not title:
        raise ValueError("제목을 적어 주세요")
    p = note_path(vault, date.today())
    lines = read(p).split("\n")
    h = HEAD.match(lines[n]) if 0 <= n < len(lines) else None
    if not h or h.group(2).strip() != old:
        raise ValueError("노트가 옵시디언에서 바뀌었어요 — 새로 고친 뒤 다시 해 주세요")
    lines[n] = f"{h.group(1)} {title}"
    write(p, "\n".join(lines))


def add(vault, sec_line, text):
    text = " ".join((text or "").split())
    if not text:
        raise ValueError("할 일을 적어 주세요")
    roll(vault)
    p = note_path(vault, date.today())
    lines = read(p).split("\n")
    start = len(lines) - len(body_of("\n".join(lines)).split("\n"))
    if sec_line is None or sec_line < 0:      # 첫 제목 앞 '오늘' 칸
        a = start
    else:
        if not (0 <= sec_line < len(lines)) or not HEAD.match(lines[sec_line]):
            raise ValueError("칸이 바뀌었어요 — 새로 고쳐 주세요")
        a = sec_line + 1
    e = next((n for n in range(a, len(lines)) if HEAD.match(lines[n])), len(lines))
    for n in range(a, e):                      # 빈 체크칸이 있으면 그 자리에 채운다
        m = ITEM.match(lines[n])
        if m and not m.group(3).strip():
            lines[n] = f"{m.group(1)}- [ ] {text}"
            write(p, "\n".join(lines))
            return
    pos = None
    for n in range(a, e):                      # 마지막 항목(들여쓴 줄 포함) 바로 아래
        if ITEM.match(lines[n]) or (pos is not None and lines[n].strip() and lines[n][:1] in (" ", "\t")):
            pos = n
    if pos is None:
        seps = [n for n in range(a, e) if lines[n].strip() == "---"]
        pos = seps[-1] if seps else a - 1
    lines.insert(pos + 1, f"- [ ] {text}")
    write(p, "\n".join(lines))

# ------------------------------------------------------------------ 한 번만: 노션 동기화 속성 지우기
def clean_notion_meta(vault):
    root, changed = os.path.join(vault, FOLDER), []
    for dp, _, files in os.walk(root):
        for f in files:
            if not re.match(r"^\d{4}-\d{2}-\d{2}\.md$", f):
                continue
            p = os.path.join(dp, f)
            text = read(p)
            m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
            if not m or not any(k in m.group(1) for k in NOTION_KEYS):
                continue
            out, skip = [], False
            for line in m.group(1).split("\n"):
                key = line.split(":", 1)[0].strip()
                if not line.startswith((" ", "\t", "-")):
                    skip = key in NOTION_KEYS
                if not skip:
                    out.append(line)
            d = f[:-3]
            if not any(x.startswith("date:") for x in out):
                out.insert(0, f"date: {d}")
            if not any(x.startswith("tags:") for x in out):
                out += ["tags:", "  - daily"]
            write(p, "---\n" + "\n".join(out) + "\n---\n" + text[m.end():])
            changed.append(f)
    return changed


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "employees.json"), encoding="utf-8") as fh:
        V = json.load(fh)["vault"]
    if "--clean-notion" in sys.argv:
        c = clean_notion_meta(V)
        print(len(c), "개 노트에서 노션 속성 지움")
    else:
        r = roll(V)
        print(r)
