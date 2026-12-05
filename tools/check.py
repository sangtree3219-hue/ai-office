"""AI 사무실 설치 점검 — 꾸러미 폴더에서 `python tools/check.py` 로 실행.
노트 내용은 읽지 않는다(폴더·파일이 있는지만 본다)."""
import json
import os
import shutil
import socket
import sys

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(KIT, "app")
HOME = os.path.expanduser("~")
ok_all = True


def say(ok, msg):
    global ok_all
    ok_all &= bool(ok)
    print(("✅ " if ok else "❌ ") + msg)


say(sys.version_info >= (3, 10), f"파이썬 {sys.version.split()[0]} (3.10 이상)")
try:
    import PIL  # noqa: F401
    say(True, "Pillow 있음 (사무실 그림 만들기)")
except ImportError:
    say(False, "Pillow 없음 → pip install -r requirements.txt")

exe = os.path.join(HOME, ".local", "bin", "claude.exe")
exe = exe if os.path.exists(exe) else (shutil.which("claude") or next((p for p in [os.path.join(HOME, ".local", "bin", "claude")] if os.path.exists(p)), None))
say(exe, f"Claude Code: {exe or '못 찾음'}")

reg_p = os.path.join(APP, "employees.json")
reg = json.load(open(reg_p, encoding="utf-8"))
v = reg.get("vault", "")
say(os.path.isdir(os.path.join(v, ".obsidian")), f"볼트: {v}")
print(f"ℹ️  창을 열 때 오늘 데일리 노트 만들기(daily_roll_on_open): {reg.get('daily_roll_on_open', True)}")

# 명부 안 절대 경로가 이 PC에 있는지
missing = []


def walk(x, who):
    if isinstance(x, dict):
        for k, y in x.items():
            walk(y, who)
    elif isinstance(x, list):
        for y in x:
            walk(y, who)
    elif isinstance(x, str) and len(x) > 3 and (x[1:3] == ":\\" or x.startswith("/")) and not x.startswith("http"):
        if not os.path.exists(x):
            missing.append((who, x))


for e in reg["employees"]:
    walk({k: e[k] for k in e if k not in ("look",)}, e["name"])
if missing:
    say(False, f"이 PC에 없는 경로 {len(missing)}개:")
    for who, p in missing:
        print(f"     - {who}: {p}")
else:
    say(True, "명부의 경로가 모두 이 PC에 있음")

cards = [os.path.basename(e["card"]) for e in reg["employees"] if e.get("card")] + ["expnote-writer.md"]
lack = [c for c in cards if not os.path.exists(os.path.join(HOME, ".claude", "agents", c))]
say(not lack, "직원 카드(~/.claude/agents): " + ("모두 있음" if not lack else "없음 → " + ", ".join(lack)))

s = socket.socket()
busy = s.connect_ex(("127.0.0.1", 8126)) == 0
s.close()
print("ℹ️  8126 포트: " + ("사용 중(사무실이 켜져 있음)" if busy else "비어 있음"))
print("\n" + ("모두 준비됨" if ok_all else "❌ 항목을 고친 뒤 다시 돌려 주세요"))
