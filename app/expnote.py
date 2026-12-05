"""실험 노트: 옵시디언 '실험 노트' 폴더의 노트를 읽고·저장하고·노션용으로 바꾼다(토큰 0).
AI 정리(claude 호출)만 server.py가 직원 일로 돌린다."""
import io
import os
import sys
import re
import shutil
import urllib.parse
import zipfile
from datetime import datetime

FOLDER = "실험 노트"
STATUS = ["작성 중", "정리됨", "완료"]
NOTION_STATUS = {"작성 중": "In progress", "정리됨": "In progress", "완료": "Done"}
BAD = re.compile(r'[:*?"<>|\\/\n\r\t]')
NAME = re.compile(r"^(\d{4}-\d{2}-\d{2}) (.+)\.md$")
TEMPLATE = """## Purpose


## Experiment


## Raw data


## Analysis


## Result


## Conclusion


---
## Appendix
"""


def folder(vault):
    p = os.path.join(vault, FOLDER)
    os.makedirs(p, exist_ok=True)
    return p


def path_of(vault, name):
    """앱이 넘긴 이름은 이 폴더 안의 .md 파일 이름이어야 한다."""
    if not name or os.path.basename(name) != name or not name.endswith(".md"):
        raise ValueError("노트 이름이 이상해요")
    p = os.path.join(folder(vault), name)
    if not os.path.exists(p):
        raise ValueError("노트를 찾지 못했어요 — 옵시디언에서 이름을 바꿨다면 목록을 새로 고쳐 주세요")
    return p


def split(text):
    """(속성 dict, 본문)"""
    meta, body = {}, text
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        body = text[m.end():]
    return meta, body.lstrip("\n")


def join(meta, body):
    keys = ["status", "assign", "start", "end", "subject"]
    lines = [f"{k}: {meta.get(k, '')}".rstrip() for k in keys] + \
            [f"{k}: {v}".rstrip() for k, v in meta.items() if k not in keys]
    return "---\n" + "\n".join(lines) + "\n---\n" + body.strip("\n") + "\n"


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def write(p, text):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    try:
        os.replace(tmp, p)
    except PermissionError:   # OneDrive가 파일을 잡고 있으면 바꿔치기가 막힘 → 직접 덮어씀
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.remove(tmp)


def title_of(name):
    m = NAME.match(name)
    return (m.group(1), m.group(2)) if m else ("", name[:-3])


def listing(vault):
    out = []
    for n in os.listdir(folder(vault)):
        if not n.endswith(".md") or n.startswith("_"):
            continue
        p = os.path.join(folder(vault), n)
        meta, body = split(read(p))
        d, t = title_of(n)
        out.append({"name": n, "date": d or meta.get("start", ""), "title": t,
                    "status": meta.get("status", "작성 중") or "작성 중",
                    "mtime": datetime.fromtimestamp(os.path.getmtime(p)).strftime("%m-%d %H:%M")})
    out.sort(key=lambda x: (x["date"], x["mtime"]), reverse=True)
    return out


def get(vault, name):
    meta, body = split(read(path_of(vault, name)))
    d, t = title_of(name)
    return {"name": name, "date": d, "title": t, "meta": meta, "body": body, "files": attachments(vault, name)}


# ------------------------------------------------------------------ 첨부 파일: 노트마다 '실험 노트/첨부/<노트 이름>/'에 모은다
ATT = "첨부"
LINK_BAD = re.compile(r'[:*?"<>|\\/\n\r\t#^\[\]]')   # 파일 이름에 못 쓰는 글자 + 옵시디언 링크를 깨는 글자
MAX_ATT = 1024 ** 3


def attach_dir(vault, name):
    path_of(vault, name)   # 있는 노트인지 확인
    return os.path.join(folder(vault), ATT, name[:-3])


def link_of(name, fname):
    """볼트 기준 경로 — 다른 폴더에 같은 이름 파일이 있어도 헷갈리지 않게."""
    return f"{FOLDER}/{ATT}/{name[:-3]}/{fname}"


def attachments(vault, name):
    d = os.path.join(folder(vault), ATT, name[:-3])
    if not os.path.isdir(d):
        return []
    out = []
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        if os.path.isfile(p):
            out.append({"file": f, "link": link_of(name, f), "size": os.path.getsize(p),
                        "image": f.lower().endswith(IMG_EXT)})
    return out


def save_attach(vault, name, fname, rfile, length):
    """올린 파일 하나를 이 노트의 첨부 폴더에 저장(조금씩 받아 씀). 같은 이름이 있으면 (2)를 붙인다."""
    if length > MAX_ATT:
        raise ValueError("파일이 너무 커요 (1 GB까지)")
    fname = LINK_BAD.sub("_", os.path.basename((fname or "").replace("\\", "/"))).strip(" .") or "file"
    d = attach_dir(vault, name)
    os.makedirs(d, exist_ok=True)
    base, ext = os.path.splitext(fname)
    final, i = fname, 2
    while os.path.exists(os.path.join(d, final)):
        final, i = f"{base} ({i}){ext}", i + 1
    p = os.path.join(d, final)
    with open(p, "wb") as f:
        left = length
        while left > 0:
            chunk = rfile.read(min(1 << 20, left))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    if left > 0:
        os.remove(p)
        raise ValueError("파일을 다 받지 못했어요 — 다시 올려 주세요")
    return {"file": final, "link": link_of(name, final), "size": length, "image": final.lower().endswith(IMG_EXT)}


def open_attach(vault, name):
    """첨부 폴더를 탐색기로 연다 (없으면 만들고)."""
    d = attach_dir(vault, name)
    os.makedirs(d, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(d)
    else:   # 맥: Finder로 연다
        import subprocess
        subprocess.run(["open", d], timeout=30)


def clean_title(t):
    t = BAD.sub(" ", t or "").strip(" .")
    return re.sub(r"\s+", " ", t)[:80] or "새 실험 노트"


def unique(vault, name, old=None):
    base, i = name[:-3], 2
    while os.path.exists(os.path.join(folder(vault), name)) and name != old:
        name, i = f"{base} ({i}).md", i + 1
    return name


def new(vault, title=""):
    d = datetime.now().strftime("%Y-%m-%d")
    name = unique(vault, f"{d} {clean_title(title)}.md")
    meta = {"status": "작성 중", "assign": "", "start": d, "end": "", "subject": ""}
    write(os.path.join(folder(vault), name), join(meta, TEMPLATE))
    return name


def save(vault, name, title, meta, body):
    p = path_of(vault, name)
    old_meta, _ = split(read(p))
    old_meta.update({k: str(v).replace("\n", " ").strip() for k, v in (meta or {}).items()})
    if old_meta.get("status") == "완료" and not old_meta.get("end"):
        old_meta["end"] = datetime.now().strftime("%Y-%m-%d")
    d, t = title_of(name)
    new_name = name
    if title is not None and clean_title(title) != t:
        new_name = unique(vault, f"{d or datetime.now().strftime('%Y-%m-%d')} {clean_title(title)}.md", name)
    old_att = os.path.join(folder(vault), ATT, name[:-3])
    new_att = os.path.join(folder(vault), ATT, new_name[:-3])
    move_att = new_name != name and os.path.isdir(old_att) and not os.path.exists(new_att)
    if move_att:   # 제목이 바뀌면 첨부 폴더도 같이 이름을 바꾸고, 본문의 링크 경로도 고친다
        body = body.replace(f"{FOLDER}/{ATT}/{name[:-3]}/", f"{FOLDER}/{ATT}/{new_name[:-3]}/")
    write(p, join(old_meta, body))
    if new_name != name:
        os.replace(p, os.path.join(folder(vault), new_name))
        if move_att:
            try:
                os.replace(old_att, new_att)
            except OSError:   # 폴더가 잡혀 있어 못 옮기면 링크를 되돌려 둔다 (그림이 안 깨지게)
                p2 = os.path.join(folder(vault), new_name)
                write(p2, read(p2).replace(f"{FOLDER}/{ATT}/{new_name[:-3]}/", f"{FOLDER}/{ATT}/{name[:-3]}/"))
    return new_name


def delete(vault, name):
    """노트를 윈도우 휴지통으로 보낸다(되살릴 수 있게)."""
    import subprocess
    p = path_of(vault, name)
    ps = ("Add-Type -AssemblyName Microsoft.VisualBasic; "
          "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($env:EXP_DEL, 'OnlyErrorDialogs', 'SendToRecycleBin')")
    if sys.platform == "win32":
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=dict(os.environ, EXP_DEL=p),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=60)
    else:   # 맥: Finder 휴지통으로 (되살릴 수 있음)
        subprocess.run(["osascript", "-e", 'on run a', "-e", 'tell application "Finder" to delete (POSIX file (item 1 of a) as alias)',
                        "-e", "end run", p], capture_output=True, timeout=60)
    if os.path.exists(p):
        raise ValueError("휴지통으로 옮기지 못했어요 — 옵시디언에서 지워 주세요")


# ------------------------------------------------------------------ AI 정리 입출력
def tidy_input(vault, name, request=""):
    g = get(vault, name)
    req = (request or "").strip()
    ask = (f"\n\n<사장님 요청>\n{req}\n</사장님 요청>\n위 요청을 꼭 반영하세요. 요청이 기본 규칙과 부딪히면 요청을 따르되, "
           "출력 모양(TITLE/=====/본문)은 지키고 메모에 없는 측정값은 지어내지 마세요.") if req else ""
    return (f"지금 제목: {g['title']}\n\n아래 메모를 규칙대로 실험 노트 본문으로 다듬어 주세요.\n\n"
            f"<메모>\n{g['body'].strip()}\n</메모>{ask}")


def tidy_parse(result):
    """AI 답 → (제목, 본문). 파일엔 쓰지 않는다 — 사장님이 화면에서 보고 '저장'을 눌러야 옵시디언에 반영."""
    m = re.search(r"TITLE:\s*(.+?)\s*\n=+\s*\n(.*)", result, re.S)
    if not m:
        raise ValueError("정리 결과 모양이 달라 적용하지 않았어요")
    title, body = clean_title(m.group(1)), m.group(2).strip()
    body = re.sub(r"^```(?:markdown)?\n|\n```$", "", body).strip()
    body = re.sub(r"(?m)^(#{2,6} )\*{3,}", r"\1**", body)   # '#### ****제목**' 같은 별표 겹침 정리
    if "## " not in body:
        raise ValueError("정리 결과에 섹션이 없어 적용하지 않았어요")
    return title, body


# ------------------------------------------------------------------ 노션 변환 (토큰 0)
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp")


def find_file(vault, note_dir, fname, target=""):
    """그림 찾기: 링크에 적힌 볼트 경로 → 노트 폴더 → 볼트 맨 위(옵시디언 기본 첨부 위치) → 노트 폴더/첨부. 볼트 전체는 뒤지지 않는다."""
    if "/" in target:
        p = os.path.normpath(os.path.join(vault, target))
        if p.startswith(os.path.normpath(vault)) and os.path.isfile(p):
            return p
    for d in (note_dir, vault, os.path.join(note_dir, "첨부")):
        p = os.path.join(d, fname)
        if os.path.isfile(p):
            return p
    return None


def image_of(vault, name, target):
    """미리보기용: 노트가 링크한 그림 파일 경로. 그림 확장자만, 볼트 안에서만 찾는다."""
    p = path_of(vault, name)
    target = (target or "").split("|", 1)[0].strip()
    fname = os.path.basename(target)
    if not fname.lower().endswith(IMG_EXT):
        raise ValueError("그림 파일이 아니에요")
    src = find_file(vault, os.path.dirname(p), fname, target)
    if not src:
        raise ValueError("그림을 찾지 못했어요")
    return src


def _callouts(lines, for_zip):
    out, i = [], 0
    while i < len(lines):
        m = re.match(r"^> \[!(\w+)\][-+]?\s*(.*)$", lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        head, inner = m.group(2), []
        i += 1
        while i < len(lines) and lines[i].startswith(">"):
            inner.append(re.sub(r"^> ?", "", lines[i]))
            i += 1
        if for_zip:
            out += ["<aside>", "💡", ""] + ([head, ""] if head else []) + inner + ["</aside>"]
        else:
            out += [f"> 💡 **{head}**" if head else "> 💡"] + [f"> {x}" for x in inner]
    return out


def to_notion(vault, name, for_zip):
    """노션용 마크다운과 들어갈 그림 목록. for_zip=False(복사)면 그림 자리는 글자로 표시."""
    p = path_of(vault, name)
    g = get(vault, name)
    imgs, missing = [], []

    def emb(m):
        target, cap = (m.group(1).split("|", 1) + [""])[:2]
        fname = os.path.basename(target.strip())
        if not fname.lower().endswith(IMG_EXT):
            return f"📎 {fname}"
        src = find_file(vault, os.path.dirname(p), fname, target.strip())
        if not src:
            missing.append(fname)
        elif for_zip:
            imgs.append((fname, src))
        alt = cap if cap and not cap.isdigit() else ""
        if for_zip and src:
            return f"![{alt}]({urllib.parse.quote(fname)})"
        return f"*[그림: {fname} — 노션에 직접 끌어다 넣기]*"

    body = re.sub(r"%%.*?%%", "", g["body"], flags=re.S)
    body = re.sub(r"!\[\[([^\]]+)\]\]", emb, body)
    body = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", body)
    # 첨부 파일 링크([[…/data.csv]])는 파일 이름만 📎로, 노트 링크([[노트]])는 이름 그대로
    body = re.sub(r"\[\[([^\]]+)\]\]", lambda m: f"📎 {os.path.basename(m.group(1))}"
                  if re.search(r"\.(?!md$)[A-Za-z0-9]{1,6}$", m.group(1)) else m.group(1), body)
    body = re.sub(r"==([^=\n]+)==", r"**\1**", body)
    body = "\n".join(_callouts(body.split("\n"), for_zip))
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    head = [f"# {g['title']}", ""]
    if for_zip:   # 노션 가져오기는 제목 아래 'Key: Value' 줄을 데이터베이스 속성으로 읽는다
        meta = g["meta"]
        kd = lambda s: (lambda dt: f"{dt.year}년 {dt.month}월 {dt.day}일")(datetime.strptime(s, "%Y-%m-%d")) \
            if re.match(r"^\d{4}-\d{2}-\d{2}$", s or "") else ""  # noqa
        props = [("Status", NOTION_STATUS.get(meta.get("status", ""), "In progress")),
                 ("Assign", meta.get("assign", "")), ("Starting date", kd(meta.get("start", ""))),
                 ("End date", kd(meta.get("end", ""))), ("Subject", meta.get("subject", ""))]
        head += [f"{k}: {v}" for k, v in props if v] + [""]
    return "\n".join(head) + "\n" + body + "\n", imgs, missing


def notion_zip(vault, name):
    md, imgs, missing = to_notion(vault, name, True)
    g = get(vault, name)
    fn = clean_title(g["title"]) + ".md"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(fn, md)
        for f, src in dict(imgs).items():
            z.write(src, f)
    return buf.getvalue(), clean_title(g["title"]) + ".zip", missing
