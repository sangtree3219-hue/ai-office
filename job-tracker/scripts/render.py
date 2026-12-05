"""⑩ 결과 페이지 생성: data/*.json → web/data.js. 페이지는 앱(app_server.py)이 web/ 에서 바로 보여 준다.

index.html은 data.js를 <script src>로 읽으므로 더블클릭(file://)으로 열어도 동작한다.
"""
import json
from common import DATA, ROOT, load_json, log


def main():
    postings = load_json(DATA / "postings.json", [])
    runs = load_json(DATA / "runs.json", [])
    web = ROOT / "web"
    (web / "data.js").write_text(
        "window.POSTINGS = " + json.dumps(postings, ensure_ascii=False) + ";\n"
        "window.RUNS = " + json.dumps(runs, ensure_ascii=False) + ";\n", encoding="utf-8")
    log(f"페이지 생성: 공고 {len(postings)}건·점검 기록 {len(runs)}회 → {web / 'index.html'}")


if __name__ == "__main__":
    main()
