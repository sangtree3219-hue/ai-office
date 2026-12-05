"""AI 사무실 설치 — 저장소 맨 위에서 한 번 실행:  python install.py

하는 일
1. 예시 볼트(examples/demo-vault)를 my-vault/ 로 복사해 사무실이 쓸 볼트로 정한다
   (내 옵시디언 볼트를 쓰려면: python install.py --vault "<볼트 경로>")
2. 직원 명부(app/employees.template.json)의 {{자리}}를 이 컴퓨터 경로로 채워 app/employees.json 을 만든다
3. 직원 카드(agents/*.md)의 {{자리}}를 채워 ~/.claude/agents/ 에 복사한다
   (같은 이름의 카드가 이미 있으면 건너뛴다. 덮어쓰려면 --force, 원래 카드는 .bak 으로 남긴다)
"""
import argparse
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(ROOT, "app")
JOBS = os.path.join(ROOT, "job-tracker")
HOME = os.path.expanduser("~")
AGENTS = os.path.join(HOME, ".claude", "agents")


def slash(p):
    return p.replace("\\", "/")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", help="쓸 옵시디언 볼트 경로 (기본: 예시 볼트를 복사한 my-vault)")
    ap.add_argument("--force", action="store_true", help="같은 이름의 직원 카드를 덮어쓴다(.bak 백업)")
    a = ap.parse_args()

    if sys.version_info < (3, 10):
        sys.exit("파이썬 3.10 이상이 필요합니다. 지금: " + sys.version.split()[0])

    if a.vault:
        vault = os.path.abspath(os.path.expanduser(a.vault))
        if not os.path.isdir(vault):
            sys.exit("볼트 폴더가 없습니다: " + vault)
    else:
        vault = os.path.join(ROOT, "my-vault")
        if not os.path.exists(vault):
            shutil.copytree(os.path.join(ROOT, "examples", "demo-vault"), vault)
            print("✅ 예시 볼트 복사 → my-vault/")
        else:
            print("ℹ️  my-vault/ 가 이미 있어 그대로 씁니다")

    py = sys.executable
    if os.name == "nt" and os.path.basename(py).lower() == "python.exe":   # 앱을 창 없이 켜도록
        w = os.path.join(os.path.dirname(py), "pythonw.exe")
        py = w if os.path.exists(w) else py
    fill = {"{{APP}}": slash(APP), "{{JOBS}}": slash(JOBS), "{{PYTHON}}": slash(py), "{{VAULT}}": slash(vault),
            "{{DOWNLOADS}}": slash(os.path.join(HOME, "Downloads")), "{{AGENTS}}": slash(AGENTS)}

    def put(s):
        for k, v in fill.items():
            s = s.replace(k, v)
        return s

    # 명부
    tpl = open(os.path.join(APP, "employees.template.json"), encoding="utf-8").read()
    reg = json.loads(put(tpl))
    with open(os.path.join(APP, "employees.json"), "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=2)
    print("✅ 직원 명부 → app/employees.json (볼트: %s)" % vault)

    # 직원 업무일지(볼트 밖, app/reports/)와 채점 결과를 둘 다운로드 폴더
    os.makedirs(os.path.join(HOME, "Downloads"), exist_ok=True)
    for e in reg["employees"]:
        w = e.get("worklog", "")
        if w and os.path.isabs(w) and not os.path.exists(w):
            os.makedirs(os.path.dirname(w), exist_ok=True)
            with open(w, "w", encoding="utf-8") as f:
                f.write(f"# {e['name']} 업무일지\n")
    print("✅ 업무일지 준비 → app/reports/")

    # 사무실 그림을 이 명부(부서·책상 수)에 맞게 다시 그린다
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(APP, "art", "draw.py")], cwd=APP,
                       capture_output=True, text=True, encoding="utf-8")
    print("✅ 사무실 그림 생성" if r.returncode == 0 else "⚠️  사무실 그림을 못 만들었어요(Pillow 설치 확인): " + r.stderr[-300:])

    # 카드
    os.makedirs(AGENTS, exist_ok=True)
    src = os.path.join(ROOT, "agents")
    for n in sorted(os.listdir(src)):
        if not n.endswith(".md"):
            continue
        text = put(open(os.path.join(src, n), encoding="utf-8").read())
        dst = os.path.join(AGENTS, n)
        if os.path.exists(dst):
            if open(dst, encoding="utf-8").read() == text:
                print("   같은 카드 있음: " + n)
                continue
            if not a.force:
                print("⚠️  이미 다른 내용의 카드가 있어 건너뜀: %s  (덮어쓰려면 --force)" % n)
                continue
            shutil.copy(dst, dst + ".bak")
        with open(dst, "w", encoding="utf-8") as f:
            f.write(text)
        print("✅ 직원 카드 → ~/.claude/agents/" + n)

    print("\n다음: python tools/check.py 로 점검한 뒤 start-office 로 켭니다 (README 참고).")


if __name__ == "__main__":
    main()
