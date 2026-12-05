"""채용공고 앱: 결과 페이지를 보여 주고, 페이지의 '공고 갱신' 버튼으로 파이프라인을 돌린다.

- 내 PC 안에서만 열린다(127.0.0.1). 자동 갱신은 없다. 버튼을 누를 때만 수집·분류가 돈다.
- 주소: http://127.0.0.1:8125
사용: python scripts/app_server.py [--no-browser]
"""
import json
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from common import DATA, LOGS, ROOT, load_json, log, today

HOST, PORT = "127.0.0.1", 8125
WEB = ROOT / "web"
STEP_NAMES = [("사람인 목록", "사람인 목록:"), ("고용24 목록", "고용24 목록:"), ("바이오스펙테이터", "바이오스펙테이터 목록:"),
              ("회사 사이트", "회사 사이트 목록:"), ("후보 추리기", "점수화:"), ("원문 읽기", "원문 수집:"),
              ("분류", "분류: 정독"), ("표에 합치기", "병합:"), ("페이지 만들기", "페이지 생성:"), ("점검", "자동 점검:")]
state = {"proc": None, "started": "", "result": ""}
lock = threading.Lock()


def run_lines():
    """오늘 로그에서 마지막 '파이프라인 시작' 이후 줄만."""
    path = LOGS / f"{today()}.log"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if "=== 파이프라인 시작" in lines[i]:
            return lines[i:]
    return []


def status():
    proc = state["proc"]
    running = proc is not None and proc.poll() is None
    if proc is not None and not running and not state["result"]:
        state["result"] = "끝" if proc.returncode == 0 else f"실패(종료코드 {proc.returncode})"
    lines = run_lines() if (running or state["result"]) else []
    done = [name for name, mark in STEP_NAMES if any(mark in ln for ln in lines)]
    batches = sum(1 for ln in lines if "분류 묶음" in ln)
    now = next((name for name, _ in STEP_NAMES if name not in done), "") if running else ""
    runs = load_json(DATA / "runs.json", [])
    return {"running": running, "result": state["result"], "started": state["started"],
            "step": now + (f" (묶음 {batches}개 처리)" if now == "분류" and batches else ""),
            "done": len(done), "total": len(STEP_NAMES), "tail": [ln[22:160] for ln in lines[-4:]],
            "last_run": runs[-1]["date"] if runs else "", "rows": len(load_json(DATA / "postings.json", []))}


def start_run():
    with lock:
        if state["proc"] is not None and state["proc"].poll() is None:
            return False
        state["result"], state["started"] = "", today()
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        exe = sys.executable.replace("pythonw.exe", "python.exe")
        state["proc"] = subprocess.Popen([exe, str(ROOT / "scripts" / "run_pipeline.py")], cwd=str(ROOT),
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def local_only(self):
        """다른 웹사이트가 내 PC의 이 주소로 요청을 보내 갱신을 일으키지 못하게 한다."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin", "")
        return host in (f"{HOST}:{PORT}", f"localhost:{PORT}") and origin in ("", f"http://{host}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if not self.local_only():
            return self.send(403, "forbidden", "text/plain")
        if path in ("/", "/index.html"):
            html = (WEB / "index.html").read_text(encoding="utf-8")
            return self.send(200, html.replace("</body>", '<script src="/runner.js"></script>\n</body>'), "text/html; charset=utf-8")
        if path in ("/data.js", "/runner.js"):
            return self.send(200, (WEB / path[1:]).read_bytes(), "text/javascript; charset=utf-8")
        if path == "/api/status":
            return self.send(200, json.dumps(status(), ensure_ascii=False), "application/json; charset=utf-8")
        self.send(404, "not found", "text/plain")

    def do_POST(self):
        if not self.local_only() or self.headers.get("X-Job-Tracker") != "1":
            return self.send(403, "forbidden", "text/plain")
        if self.path == "/api/run":
            started = start_run()
            if started:
                log("앱에서 '공고 갱신' 누름")
            return self.send(200, json.dumps({"started": started}), "application/json")
        self.send(404, "not found", "text/plain")


def main():
    url = f"http://{HOST}:{PORT}"
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:                               # 이미 떠 있으면 창만 연다
        webbrowser.open(url)
        return
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
