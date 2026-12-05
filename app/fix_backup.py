"""수리 담당 훅(PreToolUse): 코드를 고치기 직전 원본을 백업하고, 회사 앱 폴더 밖은 막는다.

server.py 가 수리 담당을 부를 때 이 파일을 훅으로 건다:  python fix_backup.py <백업 폴더>
표준 입력 = Claude Code 훅 JSON (tool_input.file_path)
- 회사 앱 폴더(이 저장소) 밖 파일 → 종료 코드 2 (Claude Code가 그 수정을 막는다)
- 안쪽 파일 → 백업 폴더에 원본 복사 + 목록.txt 에 경로 한 줄
"""
import json
import os
import shutil
import sys

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def main():
    bdir = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    ti = data.get("tool_input") or {}
    p = ti.get("file_path") or ti.get("notebook_path") or ""
    if not p:
        return 0
    rp = os.path.realpath(p)
    if os.path.commonpath([rp, ROOT]) != ROOT:
        print(f"회사 앱 폴더({ROOT}) 밖의 파일은 고칠 수 없어요: {p}", file=sys.stderr)
        return 2
    if bdir and os.path.isfile(rp):
        os.makedirs(bdir, exist_ok=True)
        rel = os.path.relpath(rp, ROOT)
        dst = os.path.join(bdir, rel.replace(os.sep, "__"))
        if not os.path.exists(dst):            # 같은 일에서 처음 고치기 직전 것만 남긴다
            shutil.copy2(rp, dst)
        with open(os.path.join(bdir, "목록.txt"), "a", encoding="utf-8") as f:
            f.write(rel.replace(os.sep, "/") + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
