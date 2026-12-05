"""파이프라인 ①~⑩을 순서대로 실행한다. 한 단계가 실패하면 멈추고 로그에 남긴다.

사용:
  python scripts/run_pipeline.py                 # 전체 실행
  python scripts/run_pipeline.py --test          # 작은 규모 시험(키워드 4·회사 2·원문 12건)
  python scripts/run_pipeline.py --from classify # 중간 단계부터 다시
"""
import argparse
import pathlib
import subprocess
import sys

import datetime as dt

from common import DATA, WORK, load_json, log

HERE = pathlib.Path(__file__).resolve().parent
STEPS = ["collect_saramin", "collect_work24", "collect_biospectator", "collect_company_sites", "score", "fetch_detail", "classify", "merge", "render", "check"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--from", dest="start", default=STEPS[0], choices=STEPS)
    args = ap.parse_args()
    extra = {}
    if args.test:
        extra = {"collect_saramin": ["--max-keywords", "4", "--max-companies", "2", "--pages", "1"],
                 "collect_work24": ["--max-keywords", "4", "--pages", "1"],
                 "fetch_detail": ["--limit", "12"]}
    else:
        # PC가 꺼져 며칠 건너뛰었으면 그만큼 목록을 더 깊이 읽는다(등록순 목록이라 뒤쪽에 밀린 공고를 놓치지 않게)
        runs = load_json(DATA / "runs.json", [])
        gap = (dt.date.today() - dt.date.fromisoformat(runs[-1]["date"][:10])).days if runs else 0
        if gap >= 2:
            extra = {"collect_saramin": ["--pages", str(min(3 * gap, 6))],
                     "collect_work24": ["--pages", str(min(2 * gap, 4))]}
            log(f"마지막 실행 {runs[-1]['date'][:10]} 이후 {gap}일 지남 → 목록을 더 깊이 읽음 {extra}")
    WORK.mkdir(parents=True, exist_ok=True)
    log("=== 파이프라인 시작" + (" (시험 규모)" if args.test else "") + " ===")
    for step in STEPS[STEPS.index(args.start):]:
        cmd = [sys.executable, str(HERE / f"{step}.py"), *extra.get(step, [])]
        code = subprocess.run(cmd).returncode
        if code != 0:
            log(f"=== 중단: {step} 단계 실패(종료코드 {code}) ===")
            sys.exit(code)
    log("=== 파이프라인 끝 ===")


if __name__ == "__main__":
    main()
