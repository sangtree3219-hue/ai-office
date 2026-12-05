"""AI 사무실 그림 생성기 — 외부 그림 0, 점을 하나씩 찍어 그린다.
실행: python art/draw.py   →  static/art/ 아래에 층별 PNG를 만든다.
  bg.png      바닥·벽·파티션·의자·서버랙 (직원 뒤)
  fg.png      책상·모니터·화분 (직원 앞)
  char_<id>.png  직원 2프레임(보통 | 눈 깜빡) 가로로 붙임, 한 프레임 16x23
  bubble_<kind>.png  말풍선 (dots, alert, check)
좌표 단위는 192x134 격자 한 칸. 부서·책상 자리는 employees.json 에서 읽는다.
"""
from PIL import Image
import json
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(ROOT, "static", "art")
import sys
sys.path.insert(0, ROOT)
import layout as L                      # 부서·책상 배치 계산 (서버와 같이 씀)
SCALE = 5
W, STAFF_W, BOSS_X, WALL_H, CORR_H = L.W, L.STAFF_W, L.BOSS_X, L.WALL_H, L.CORR_H
H = L.MIN_H          # main()에서 배치에 맞춰 바꿈
LAY = None           # main()에서 채움
OUT = "#2a2633"
MID_X = 95           # 좌우 부서 사이 파티션 x


def in_corridor(y):
    return any(c + 2 <= y < c + CORR_H for c in LAY["corridors"])


def hexc(h):
    if not isinstance(h, str):
        return h
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        self.px = self.img.load()

    def put(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[x, y] = hexc(c)

    def rect(self, x0, y0, w, h, c):
        for y in range(y0, y0 + h):
            for x in range(x0, x0 + w):
                self.put(x, y, c)

    def box(self, x0, y0, w, h, fill, line=OUT):
        self.rect(x0, y0, w, h, line)
        self.rect(x0 + 1, y0 + 1, w - 2, h - 2, fill)

    def save(self, name, scale=SCALE):
        self.img.resize((self.w * scale, self.h * scale), Image.NEAREST).save(os.path.join(OUTDIR, name))


# ---------------------------------------------------------------- 부서별 분위기
# floor = (타일 A, 타일 B, 줄눈, 얼룩점, 타일 크기) / desk = (윗면, 앞판) / prop = 책상 소품
THEMES = {
    "info":     {"floor": ("#7f97b2", "#7891ac", "#6a819b", "#8ea6c0", 8),  "desk": ("#eef0f3", "#a9b1bc"), "prop": "news"},
    "career":   {"floor": ("#bda687", "#b69f80", "#a58e70", "#c9b294", 8),  "desk": ("#e6c79f", "#b08558"), "prop": "books"},
    "research": {"floor": ("#e3e9ec", "#dae1e5", "#c5ced3", "#f1f5f7", 10), "desk": ("#ffffff", "#bcc9d1"), "prop": "flask"},
    "security": {"floor": ("#3d4451", "#383f4b", "#262b33", "#4b5363", 10), "desk": ("#555c69", "#30353e"), "prop": "lock"},
    "admin":    {"floor": ("#9bb08f", "#94a988", "#80957a", "#a9bd9d", 8),  "desk": ("#dcc59e", "#9a7448"), "prop": "grade"},
}
DEFAULT_THEME = {"floor": ("#7d8ba0", "#75839a", "#6f7d93", "#6c7a90", 8), "desk": ("#eef0f3", "#a9b1bc"), "prop": None}


def theme_at(x, y):
    for d in LAY["departments"]:
        x0, y0, w, h = d["zone"]
        if x0 <= x < x0 + w and y0 - 6 <= y < y0 + h:
            return THEMES.get(d["id"], DEFAULT_THEME)
    return DEFAULT_THEME


def dept_theme(dept_id):
    return THEMES.get(dept_id, DEFAULT_THEME)


# ---------------------------------------------------------------- 바닥·벽
def floor(cv):
    for y in range(WALL_H + 3, H):
        for x in range(W):
            if in_corridor(y) and x < BOSS_X:   # 복도: 밝은 회색 바닥재
                c = "#d3d7de" if ((x // 12) + (y // 6)) % 2 else "#cbd0d8"
                if x % 12 == 0:
                    c = "#bcc2cc"
            elif any(lx <= x < lx + lw and ly <= y < ly + lh for lx, ly, lw, lh in LAY["lounges"]):
                row = (y - WALL_H) // 5                # 휴게실: 밝은 원목 마루
                c = ("#c9a173", "#c29a6c", "#ceA77a")[row % 3].lower()
                if (y - WALL_H) % 5 == 4 or (x + row * 13) % 30 == 0:
                    c = "#a07a50"
            else:                                      # 부서마다 다른 바닥
                a, b, line, speck, t = theme_at(x, y)["floor"]
                tx, ty = x // t, (y - WALL_H) // t
                c = a if (tx + ty) % 2 else b
                if (x * 5 + y * 7) % 29 == 0:
                    c = speck
                if x % t == 0 or (y - WALL_H) % t == 0:
                    c = line
                if t == 10 and a.startswith("#3") and x % t in (4, 6) and (y - WALL_H) % t in (4, 6):
                    c = line                           # 보안팀: 이중마루 통풍 구멍
            cv.put(x, y, c)


def wall(cv, deps):
    rect, box, put = cv.rect, cv.box, cv.put
    rect(0, 0, W, WALL_H, "#e9ecf1")
    for x in range(0, W, 16):
        rect(x, 1, 1, WALL_H - 2, "#dde1e7")
    rect(0, 0, W, 1, "#cfd4dc")
    rect(0, WALL_H, W, 3, "#7d8592")      # 걸레받이
    rect(0, WALL_H, W, 1, "#959dab")
    rect(0, WALL_H + 2, W, 1, "#5d6470")
    # 블라인드 창문
    for wx in (58, 156):
        box(wx, 3, 30, 15, "#bfe3f5", "#6d7682")
        for y in range(4, 17, 2):
            rect(wx + 1, y, 28, 1, "#eef3f7")
        rect(wx + 14, 4, 2, 13, "#6d7682")
        rect(wx - 1, 17, 32, 2, "#9aa2ad")
    # 시계 (가운데 파티션 위 벽)
    for (dx, dy) in [(-2, -3), (-1, -3), (0, -3), (1, -3), (2, -3), (-3, -2), (3, -2), (-3, -1), (3, -1), (-3, 0),
                     (3, 0), (-3, 1), (3, 1), (-3, 2), (3, 2), (-2, 3), (-1, 3), (0, 3), (1, 3), (2, 3)]:
        put(96 + dx, 9 + dy, OUT)
    rect(94, 7, 5, 5, "#ffffff")
    put(96, 8, OUT); put(96, 9, OUT); put(97, 9, OUT)


def plates(cv, deps):
    """부서 표지판 바탕 (글자는 화면이 올린다). 파티션 위에 그린다."""
    rect, box = cv.rect, cv.box
    for d in deps:
        x, y, w, h = d["plate"]
        box(x, y, w, h, "#2f3e57", "#1c2536")
        rect(x + 1, y + 1, w - 2, 1, "#4a5d7e")
        rect(x + 2, y + h - 2, w - 4, 1, "#d9b45a")   # 금색 밑줄


def partitions(cv):
    """파란 천 파티션(위에서 본 모습): 밝은 윗면 + 천 + 어두운 그림자."""
    def hseg(x0, x1, y):
        cv.rect(x0, y, x1 - x0, 1, "#c7d0dc")      # 알루미늄 윗면
        cv.rect(x0, y + 1, x1 - x0, 1, "#5f7aa0")  # 천
        cv.rect(x0, y + 2, x1 - x0, 1, "#3a4c68")
        cv.rect(x0, y + 3, x1 - x0, 1, "#66748a")  # 바닥 그림자

    def vseg(x, y0, y1):
        cv.rect(x, y0, 1, y1 - y0, "#c7d0dc")
        cv.rect(x + 1, y0, 1, y1 - y0, "#5f7aa0")
        cv.rect(x + 2, y0, 1, y1 - y0, "#3a4c68")

    gaps = L.DOOR_GAPS                             # 부서 출입구
    for c in LAY["corridors"]:
        for y in (c, c + CORR_H - 4):
            xs = [0] + [v for g in gaps for v in g] + [STAFF_W]
            for i in range(0, len(xs), 2):
                hseg(xs[i], xs[i + 1], y)
            for (g0, g1) in gaps:                   # 출입구 기둥
                for gx in (g0 - 1, g1):
                    cv.rect(gx, y - 1, 1, 5, "#9aa6b6")
    for b in LAY["bands"]:
        if b["cols"] == 2:
            vseg(MID_X, b["y"], b["y"] + b["h"])
        else:                                       # 오른쪽 칸이 빈 띠: 빈 공간 표시
            vseg(MID_X, b["y"], b["y"] + b["h"])
    for lx, ly, lw, lh in LAY["lounges"]:           # 부서 | 휴게실 칸막이
        hseg(lx, lx + lw, ly - 2)
    for d in LAY["departments"]:                    # 위 부서 | 아래에 붙인 부서 칸막이
        if d.get("stacked"):
            x0, y0, w, _ = d["zone"]
            hseg(x0, x0 + w, y0 - 2)


def chair(cv, x0, y0):
    cv.box(x0 + 9, y0 - 15, 16, 12, "#2b2e36", "#15171c")
    cv.rect(x0 + 10, y0 - 14, 14, 2, "#454a59")
    cv.rect(x0 + 16, y0 - 3, 2, 3, "#15171c")


def server_rack(cv, x0, y0):
    cv.box(x0, y0, 16, 34, "#2c313b", "#14161b")
    cv.rect(x0 + 1, y0 + 1, 14, 1, "#4a5160")
    for i in range(6):
        yy = y0 + 3 + i * 5
        cv.box(x0 + 2, yy, 12, 4, "#3b4250", "#1c2027")
        cv.put(x0 + 4, yy + 1, "#5ee08a" if i % 3 else "#f2c14e")
        cv.put(x0 + 6, yy + 1, "#5ee08a")
        cv.rect(x0 + 8, yy + 2, 5, 1, "#20242c")


def water_cooler(cv, x0, y0):
    cv.box(x0, y0, 8, 16, "#e9edf2")
    cv.rect(x0 + 1, y0 + 1, 6, 6, "#8fc7ef")
    cv.rect(x0 + 2, y0 + 2, 2, 3, "#cbe8fb")


def bottom_wall(cv):
    """아래 바깥벽 + 출입문 자리(문짝은 화면이 그려서 여닫는다)."""
    y0 = H - L.BOTTOM
    for x in range(W):
        if any(a <= x < b for a, b in L.ENTRANCES):
            continue
        cv.rect(x, y0, 1, 1, "#c7ccd4"); cv.rect(x, y0 + 1, 1, 2, "#8a919c"); cv.rect(x, y0 + 3, 1, 1, "#5d6470")
    for a, b in L.ENTRANCES:                       # 문틀 + 매트
        cv.rect(a - 1, y0 - 1, 1, L.BOTTOM + 1, "#3a3f4a"); cv.rect(b, y0 - 1, 1, L.BOTTOM + 1, "#3a3f4a")
        cv.rect(a, y0 - 5, b - a, 4, "#5b4a3a"); cv.rect(a + 1, y0 - 4, b - a - 2, 2, "#6e5a46")


def draw_bg(cv, reg):
    floor(cv)
    wall(cv, LAY["departments"])
    partitions(cv)
    plates(cv, LAY["departments"])
    for d in LAY["desks"]:
        chair(cv, d["x"], d["y"])
    for lg in LAY["lounges"]:
        lounge_bg(cv, *lg)
    hall_bg(cv)
    boss_room_bg(cv)
    bottom_wall(cv)


# ---------------------------------------------------------------- 로비 복도 (출퇴근 길)
HX0, HX1 = L.HALL
REC_DOOR = (146, 172)          # 로비 → 비서실 문 (y)


def wall_openings():
    """직원 공간 오른쪽 벽(192~196)에서 로비로 열린 곳: 부서 복도들 + 휴게실 문."""
    ops = [(c + 2, c + CORR_H) for c in LAY["corridors"]]
    for lx, ly, lw, lh in LAY["lounges"]:
        if lx + lw >= STAFF_W:
            ops.append((ly + lh // 2 - 8, ly + lh // 2 + 8))
    for d in LAY["departments"]:                    # 아래에 붙인 부서의 로비 쪽 문
        if d.get("door"):
            ops.append(tuple(d["door"]))
    return ops


def hall_bg(cv):
    rect, put = cv.rect, cv.put
    marble(cv, HX0, WALL_H + 3, HX1 + 4, H, 10, ("#5b6170", "#585e6c", "#5e6473"),
           ("#7a8191", "#4b505c", "#6a7080"), "#454a55", seed=7)
    # 정문에서 올라오는 남색 러너 카펫(금색 테)
    top = LAY["corridors"][0] - 2 if LAY["corridors"] else WALL_H + 10
    rect(HX0 + 4, top, HX1 - HX0 - 8, H - top, "#2f3e66")
    for yy in range(top, H):
        put(HX0 + 4, yy, "#d9b45a"); put(HX1 - 5, yy, "#d9b45a")
        if (yy - top) % 6 == 0:
            rect(HX0 + 7, yy, HX1 - HX0 - 14, 1, "#3a4c7a")
    # 직원 공간 쪽 벽(192~196) — 복도·휴게실 자리만 트임
    ops = wall_openings()
    for yy in range(0, H):
        if any(a <= yy < b for a, b in ops):
            continue
        rect(STAFF_W, yy, 4, 1, "#8a919c"); put(STAFF_W, yy, "#a9b0ba"); put(STAFF_W + 3, yy, "#5d6470")
    for a, b in ops:                                # 트인 곳 문틀
        rect(STAFF_W, a, 4, 1, "#3a3f4a"); rect(STAFF_W, b - 1, 4, 1, "#3a3f4a")
    # 사장 구역 쪽 벽(216~220) — 비서실 유리문만 트임
    for yy in range(0, H):
        if REC_DOOR[0] <= yy < REC_DOOR[1]:
            continue
        rect(HX1, yy, 4, 1, "#7a5a3c"); put(HX1, yy, "#9a7652"); put(HX1 + 3, yy, "#4a3020")
    rect(HX1, REC_DOOR[0], 4, 1, "#2a160b"); rect(HX1, REC_DOOR[1] - 1, 4, 1, "#2a160b")
    rect(HX1 + 3, REC_DOOR[0] + 1, 1, 10, "#9fd3ee")      # 열린 유리문
    # 로비 윗벽 + 엘리베이터 (옥상 정원 가는 길)
    rect(HX0, 0, HX1 - HX0, WALL_H, "#dfe3ea")
    rect(HX0, WALL_H, HX1 - HX0, 3, "#5d6470")
    elevator(cv, *L.ELEV)
    ex, _, ew, _ = L.ELEV
    rect(ex, WALL_H + 3, ew, 4, "#3a3f4a"); rect(ex + 1, WALL_H + 4, ew - 2, 2, "#4a505c")   # 발매트


def hall_fg(cv):
    """로비 위쪽 끝은 엘리베이터 앞이라 비워 둔다 (정수기·화분은 26.12.04 뺌)."""
    return


# ---------------------------------------------------------------- 책상·화분
def desk(cv, x0, y0, on=True, theme=None):
    box, rect, put = cv.box, cv.rect, cv.put
    th = theme or DEFAULT_THEME
    top, front = th["desk"]
    box(x0, y0, 34, 15, top)
    rect(x0 + 1, y0 + 1, 32, 1, "#ffffff" if top != "#555c69" else "#6b7382")
    rect(x0 + 1, y0 + 7, 32, 7, front)               # 앞판 (이름표 자리)
    rect(x0 + 1, y0 + 7, 32, 1, "#7f8894" if top != "#555c69" else "#1c1f26")
    prop = th["prop"]
    rect(x0 + 2, y0 + 14, 2, 2, OUT); rect(x0 + 30, y0 + 14, 2, 2, OUT)
    # 모니터 뒷면 + 받침
    box(x0 + 10, y0 - 4, 14, 7, "#3a3f4a", "#1c1f26")
    rect(x0 + 11, y0 - 3, 12, 1, "#565d6b")
    rect(x0 + 16, y0 - 1, 2, 1, "#6b7382" if on else "#4a505c")
    rect(x0 + 15, y0 + 3, 4, 2, "#565d6b")
    # 키보드 옆 소품 — 부서 성격대로
    if prop == "news":            # 정보수집: 신문 + 형광펜 + 머그
        box(x0 + 2, y0 + 1, 7, 5, "#f4f1e8", "#6b7382")
        rect(x0 + 3, y0 + 2, 5, 1, "#2a2633"); rect(x0 + 3, y0 + 4, 4, 1, "#9aa2ad")
        rect(x0 + 9, y0 + 2, 1, 3, "#f2e14e")
        box(x0 + 27, y0 + 1, 4, 5, "#ffffff"); rect(x0 + 28, y0 + 2, 2, 1, "#6b3e22")
    elif prop == "books":         # 취업지원: 책 더미 + 메모지
        for i, c in enumerate(("#c0473a", "#3f6fc4", "#2e9b4f")):
            rect(x0 + 2 + (i % 2), y0 + 4 - i * 1, 7, 1, c)
        rect(x0 + 2, y0 + 5, 8, 1, "#5e3b22")
        box(x0 + 26, y0 + 1, 5, 5, "#fff3a8", "#c9b35a")
    elif prop == "flask":         # 연구지원: 삼각 플라스크 + 시험관 꽂이
        put(x0 + 4, y0 + 1, "#9fb4c0"); put(x0 + 5, y0 + 1, "#9fb4c0")
        rect(x0 + 3, y0 + 2, 4, 1, "#cfe7f2"); rect(x0 + 2, y0 + 3, 6, 2, "#5ee08a")
        rect(x0 + 2, y0 + 5, 6, 1, "#2e9b4f")
        box(x0 + 25, y0 + 3, 8, 3, "#e9edf2", "#6b7382")
        for i, c in enumerate(("#e0352b", "#3f6fc4", "#f2c14e")):
            rect(x0 + 26 + i * 2, y0 + 1, 1, 3, c)
    elif prop == "grade":         # 채점: 답안지 더미(빨간 동그라미) + 빨간 펜
        for i in range(3):
            box(x0 + 2 + i, y0 + 1 + i, 8, 5, "#fbfaf4", "#9aa2ad")
        rect(x0 + 5, y0 + 4, 4, 1, "#9aa2ad")
        put(x0 + 8, y0 + 3, "#e0352b"); put(x0 + 9, y0 + 4, "#e0352b"); put(x0 + 10, y0 + 3, "#e0352b")
        rect(x0 + 25, y0 + 2, 1, 5, "#e0352b"); put(x0 + 25, y0 + 1, "#2a2633")
        box(x0 + 27, y0 + 1, 5, 6, "#2f5d3a", "#1c3624"); rect(x0 + 28, y0 + 3, 3, 1, "#e8efe4")
    elif prop == "lock":          # 보안: 보조 모니터(초록 화면) + 자물쇠
        box(x0 + 2, y0 + 1, 8, 5, "#0f2a1a", "#14161b")
        rect(x0 + 3, y0 + 2, 4, 1, "#5ee08a"); rect(x0 + 3, y0 + 4, 5, 1, "#5ee08a")
        box(x0 + 27, y0 + 3, 5, 4, "#f2c14e", "#7a5a1e")
        put(x0 + 28, y0 + 2, "#9aa2ad"); put(x0 + 31, y0 + 2, "#9aa2ad"); rect(x0 + 28, y0 + 1, 4, 1, "#9aa2ad")
    else:
        box(x0 + 27, y0 + 1, 4, 5, "#ffffff")
        rect(x0 + 28, y0 + 2, 2, 1, "#6b3e22")
        rect(x0 + 2, y0 + 2, 6, 4, "#ffffff")
        rect(x0 + 3, y0 + 3, 4, 1, "#b8c0cc")


def lab_bench(cv, x0, y0):
    """연구지원팀 빈 칸: 실험대(현미경·비커·싱크)."""
    box, rect, put = cv.box, cv.rect, cv.put
    box(x0, y0 - 8, 36, 20, "#f4f6f8", "#4a5160")
    rect(x0 + 1, y0 - 7, 34, 1, "#ffffff")
    rect(x0 + 1, y0 + 6, 34, 5, "#c8d2d8"); rect(x0 + 1, y0 + 6, 34, 1, "#2e9b4f")   # 초록 안전선
    box(x0 + 3, y0 - 5, 9, 7, "#bcc9d1", "#6b7382"); rect(x0 + 5, y0 - 3, 5, 3, "#8fc7ef")   # 싱크
    # 현미경
    box(x0 + 16, y0 - 1, 8, 3, "#3a3f4a", "#1c1f26")
    rect(x0 + 19, y0 - 7, 2, 6, "#e9edf2"); rect(x0 + 18, y0 - 8, 4, 2, "#3a3f4a"); put(x0 + 22, y0 - 4, "#3a3f4a")
    # 비커 둘
    for bx, c in ((x0 + 27, "#8fc7ef"), (x0 + 31, "#f19c8c")):
        rect(bx, y0 - 5, 3, 1, "#cfe7f2"); rect(bx, y0 - 4, 3, 3, c); rect(bx, y0 - 1, 3, 1, "#9fb4c0")


def lounge_fg(cv, x0, y0, w, h):
    """휴게실 가구: 소파·낮은 탁자·커피머신·정수기·화분 (로비 쪽 문으로 드나듦)."""
    box, rect, put = cv.box, cv.rect, cv.put
    x1, y1 = x0 + w, y0 + h
    # 아래쪽 긴 소파
    sx, sy = x0 + 8, y1 - 14
    box(sx, sy, 44, 11, "#4f6b8f", "#22324a")
    rect(sx + 1, sy + 1, 42, 3, "#3d5676")
    for i in range(3):
        rect(sx + 2 + i * 14, sy + 5, 12, 4, "#6684aa"); rect(sx + 2 + i * 14, sy + 5, 12, 1, "#86a3c6")
    # 낮은 원목 탁자 + 머그·잡지
    tx, ty = x0 + 18, y1 - 28
    box(tx, ty, 24, 9, "#b88a5c", "#5e3b22"); rect(tx + 1, ty + 1, 22, 1, "#d6aa78")
    box(tx + 3, ty + 2, 4, 4, "#ffffff"); rect(tx + 4, ty + 3, 2, 1, "#6b3e22")
    rect(tx + 12, ty + 3, 8, 4, "#e9e2cf"); rect(tx + 13, ty + 4, 6, 1, "#c0473a")
    # 오른쪽 아래: 정수기 + 화분 (커피 받으러 오가는 길 아래쪽)
    water_cooler(cv, x1 - 12, y1 - 18)
    plant(cv, x0 + 3, y0 + 4)
    plant(cv, x1 - 25, y1 - 18)


def lounge_bg(cv, x0, y0, w, h):
    """휴게실 커피 카운터 — 사람이 그 앞에 서므로 뒤 층에 그린다."""
    box, rect, put = cv.box, cv.rect, cv.put
    cx = x0 + w - 24
    box(cx, y0 + 6, 20, 10, "#d9dde3", "#5f6670"); rect(cx + 1, y0 + 7, 18, 1, "#f5f7fa")
    box(cx + 2, y0 + 1, 8, 9, "#2f343d", "#14161b"); put(cx + 4, y0 + 3, "#e0352b"); rect(cx + 5, y0 + 7, 2, 1, "#6b3e22")
    box(cx + 12, y0 + 3, 4, 5, "#ffffff"); box(cx + 16, y0 + 3, 3, 5, "#ffffff")


def marble(cv, x0, y0, x1, y1, tile, base, veins, grout, seed=0):
    """대리석 타일: 타일마다 결 방향이 다른 물결무늬 + 얇은 줄눈 + 비스듬한 윤기."""
    for yy in range(y0, y1):
        for xx in range(x0, x1):
            lx, ly = (xx - x0) % tile, (yy - y0) % tile
            tx, ty = (xx - x0) // tile, (yy - y0) // tile
            s = (tx * 73 + ty * 151 + seed) % 97
            c = base[s % len(base)]
            a = lx + ly * (0.35 + (s % 5) * 0.3) + 2.4 * math.sin((ly + s) / 3.0)
            if abs((a + s) % 21 - 10.5) < 0.6:
                c = veins[0]
            elif abs((a * 0.7 + s * 3) % 33 - 16.5) < 0.5:
                c = veins[1]
            elif (lx - ly) % tile in (2,) and (s % 3 == 0):
                c = veins[2]                               # 윤기
            if lx == 0 or ly == 0:
                c = grout
            cv.put(xx, yy, c)


def plant(cv, x0, y0):
    pts = [(2, 0), (1, 1), (3, 1), (0, 2), (2, 2), (4, 2), (1, 3), (3, 3), (2, 4)]
    for (a, b) in pts:
        cv.rect(x0 + a * 2 - 1, y0 + b * 2, 3, 3, "#2f6b3a")
    for (a, b) in pts:
        cv.rect(x0 + a * 2, y0 + b * 2, 2, 2, "#4f9a5a")
    cv.box(x0, y0 + 10, 10, 7, "#e9edf2")
    cv.rect(x0 + 1, y0 + 11, 8, 1, "#ffffff")


def admin_corner(cv, x0, y0):
    """사무행정팀 빈 칸: 복합기 + 서류 보관함."""
    box, rect, put = cv.box, cv.rect, cv.put
    box(x0 + 1, y0 - 10, 18, 24, "#e9edf2", "#4a5160")              # 복합기 몸통
    rect(x0 + 2, y0 - 9, 16, 4, "#cfd6de"); rect(x0 + 3, y0 - 8, 14, 1, "#9aa2ad")   # 원고 덮개
    box(x0 + 4, y0 - 4, 7, 3, "#2a3a4a", "#1c1f26"); put(x0 + 5, y0 - 3, "#5ee08a")   # 조작판
    put(x0 + 14, y0 - 3, "#f2c14e")
    rect(x0 + 3, y0 + 2, 14, 2, "#ffffff"); rect(x0 + 3, y0 + 4, 14, 1, "#9aa2ad")    # 나온 종이
    rect(x0 + 3, y0 + 8, 14, 1, "#9aa2ad"); rect(x0 + 3, y0 + 11, 14, 1, "#9aa2ad")  # 용지함
    box(x0 + 23, y0 - 14, 13, 28, "#8a919c", "#3a3f4a")             # 서류 보관함
    for i in range(3):
        yy = y0 - 12 + i * 9
        box(x0 + 24, yy, 11, 8, "#a9b0ba", "#5d6470"); rect(x0 + 27, yy + 3, 5, 1, "#3a3f4a")
        rect(x0 + 25, yy + 1, 4, 2, "#fbfaf4")                        # 이름표
    rect(x0 + 24, y0 - 16, 6, 2, "#d9b45a"); rect(x0 + 30, y0 - 17, 5, 3, "#3f6fc4")  # 위에 놓인 바인더


def draw_fg(cv, reg, occupied):
    for d in LAY["desks"]:
        desk(cv, d["x"], d["y"], on=(d["dept"], d["slot"]) in occupied, theme=dept_theme(d["dept"]))
    # 부서 안 남는 칸(책상 없는 자리)엔 부서 성격에 맞는 가구
    for dep in LAY["departments"]:
        x0, y0, w, h = dep["zone"]
        used = sum(1 for d in LAY["desks"] if d["dept"] == dep["id"])
        rows = max(1, (h - L.DESK_Y0 - 17 - L.BAND_PAD) // L.ROW_PITCH + 1)
        for k in range(used, rows * 2):
            fx, fy = L.desk_xy(dep["col"], y0, k)
            if dep["id"] == "research":
                lab_bench(cv, fx - 1, fy)
            elif dep["id"] == "admin":
                admin_corner(cv, fx - 1, fy)
    for b in LAY["bands"]:                          # 빈 칸(부서가 홀수일 때)엔 화분
        if b["cols"] == 1:
            plant(cv, 150, b["y"] + 20)
    for lg in LAY["lounges"]:                       # 부서가 짧아 남는 칸 = 휴게실
        lounge_fg(cv, *lg)
    hall_fg(cv)
    boss_room_fg(cv)


# ---------------------------------------------------------------- 직원
BASE = [
    "....oooooooo....",
    "...ohhhhhhhho...",
    "..ohHHhhhhhhho..",
    "..ohhhhhhhhhho..",
    "..ohssssssssho..",
    "..ossssssssssO..",
    ".oSssessssessSo.",
    ".oSssessssessSo.",
    "..osrssmmssrso..",
    "..oSssssssssSo..",
    "...oSSSSSSSSo...",
    "..occcwttwccco..",
    ".occccwttwcccco.",
    ".occccCttCcccco.",
    ".occccCttCcccco.",
    ".occcccCCccccco.",
    ".osccccccccccso.",
    "..occcccccccco..",
    "...opppoopppo...",
    "...opppoopppo...",
    "...opppoopppo...",
    "...obbboobbbo...",
    "....ooo..ooo....",
]
BASE = [r.replace("O", "o") for r in BASE]
DEFAULT = {"o": OUT, "s": "#f6c7a1", "S": "#dc9c74", "e": "#1d1b24", "l": "#d7ecf7", "r": "#f19c8c",
           "m": "#b5654f", "w": "#ffffff", "b": "#3a3440"}


def long_hair(g):
    for y in range(4, 13):
        for x in (1, 2, 13, 14):
            if g[y][x] in ".oSs":
                g[y][x] = "o" if x in (1, 14) else "h"


def glasses(g):
    for (l, r) in ((3, 6), (9, 12)):
        for x in range(l, r + 1):
            g[5][x] = "g"
            g[8][x] = "g" if g[8][x] == "s" else g[8][x]
        for y in (6, 7):
            g[y][l] = "g"; g[y][r] = "g"
            for x in range(l + 1, r):
                if g[y][x] != "e":
                    g[y][x] = "l"
    g[6][7] = "g"; g[6][8] = "g"


def sunglasses(g):
    for y in (6, 7):
        for x in range(4, 12):
            g[y][x] = "k"


def headset(g):
    for x in range(3, 13):
        g[1][x] = "q" if g[1][x] == "h" else g[1][x]
    for y in range(5, 9):
        for x in (1, 2, 13, 14):
            g[y][x] = "Q"
    g[4][2] = "q"; g[4][13] = "q"


EXTRAS = {"long_hair": long_hair, "glasses": glasses, "sunglasses": sunglasses, "headset": headset}


def blink(g):
    for y in (6, 7):
        for x in range(16):
            if g[y][x] == "e":
                g[y][x] = "s" if y == 6 else "e"


def draw_char(look):
    pal = look["palette"]
    cv = Canvas(32, 23)
    for f in range(2):
        g = [list(r) for r in BASE]
        for name in look.get("extras", []):
            EXTRAS[name](g)
        if f == 1 and "sunglasses" not in look.get("extras", []):
            blink(g)
        for y, row in enumerate(g):
            for x, k in enumerate(row):
                if k == ".":
                    continue
                c = pal.get(k, DEFAULT.get(k))
                if k == "c" and pal.get("plaid") and (x % 3 == 0 or y % 3 == 0):
                    c = pal["C"]
                cv.put(f * 16 + x, y, c)
    return cv


def draw_bubble(kind):
    cv = Canvas(17, 13)
    x0, y0 = 0, 1
    cv.box(x0, y0, 11, 10, "#ffffff")
    cv.put(x0 + 4, y0 + 10, OUT); cv.put(x0 + 5, y0 + 10, OUT); cv.put(x0 + 5, y0 + 11, OUT)
    cv.put(x0 + 4, y0 + 9, "#ffffff")
    if kind == "alert":
        cv.rect(x0 + 4, y0 + 2, 2, 4, "#e0352b"); cv.rect(x0 + 4, y0 + 7, 2, 1, "#e0352b")
    elif kind == "dots":
        for i in range(3):
            cv.put(x0 + 2 + i * 3, y0 + 5, OUT)
    elif kind == "check":
        for (a, b) in [(0, 2), (1, 3), (2, 4), (3, 3), (4, 2), (5, 1), (6, 0)]:
            cv.put(x0 + 2 + a, y0 + 2 + b, "#2e9b4f"); cv.put(x0 + 2 + a, y0 + 3 + b, "#2e9b4f")
    elif kind == "coffee":                       # 김 나는 머그
        cv.put(x0 + 3, y0 + 1, "#b8c0cc"); cv.put(x0 + 4, y0 + 2, "#b8c0cc"); cv.put(x0 + 5, y0 + 1, "#b8c0cc")
        cv.box(x0 + 2, y0 + 3, 6, 5, "#c0473a")
        cv.rect(x0 + 3, y0 + 4, 4, 1, "#6b3e22")
        cv.put(x0 + 8, y0 + 4, OUT); cv.put(x0 + 9, y0 + 5, OUT); cv.put(x0 + 8, y0 + 6, OUT)
    return cv


# ---------------------------------------------------------------- 사장실
BOSS = {"char": (266, 34), "desk": (250, 52), "tray": (252, 47), "plate": (223, 5, 22, 10)}
SEC = {"desk": (284, 122)}
SEC_LOOK = {"palette": {"h": "#6b3e22", "H": "#8a5a36", "c": "#f4f6f8", "C": "#c9d2de", "t": "#c0473a",
                        "p": "#2e3140"}, "extras": ["long_hair"]}
BOSS_LOOK = {"palette": {"h": "#2b2230", "H": "#4a3b52", "c": "#2f3e66", "C": "#1f2b4a", "t": "#d9a441",
                         "p": "#262c40"}, "extras": []}
SPLIT = L.BOSS_SPLIT          # 위 사장실 | 아래 비서실 사이 벽 (SPLIT ~ SPLIT+4)
INNER_DOOR = (222, 244)        # 비서실 → 사장실 문 (x)


def boss_room_bg(cv):
    rect, box, put = cv.rect, cv.box, cv.put
    y_top, y_bot = WALL_H + 3, H - L.BOTTOM
    # 사장실 바닥: 크림색 대리석 큰 타일 + 짙은 녹색 대리석 테두리 + 금색 상감선
    marble(cv, BOSS_X, y_top, W, SPLIT, 14, ("#f4f0e8", "#f1ece2", "#eee8dd"),
           ("#b9ab95", "#d8cfbf", "#fbf8f2"), "#d3c8b5", seed=3)
    for yy in range(y_top, SPLIT):
        for xx in range(BOSS_X, W):
            e = min(xx - BOSS_X, W - 1 - xx, yy - y_top, SPLIT - 1 - yy)
            if e < 3:
                put(xx, yy, "#24473d" if (xx * 3 + yy * 5) % 11 else "#3f6b5e")
            elif e == 3:
                put(xx, yy, "#c9a04a")
    # 비서실 바닥: 밝은 회색 대리석
    marble(cv, BOSS_X, SPLIT + 4, W, y_bot, 12, ("#e9eaec", "#e4e6e9", "#eceef0"),
           ("#a9adb5", "#cdd0d6", "#f6f7f9"), "#c3c7ce", seed=11)
    # 벽(따뜻한 색) + 창 두 개
    rect(BOSS_X, 0, W - BOSS_X, WALL_H, "#efe6d8")
    for x in range(BOSS_X, W, 14):
        rect(x, 1, 1, WALL_H - 2, "#e2d6c3")
    rect(BOSS_X, WALL_H, W - BOSS_X, 3, "#6e4a2e")
    rect(BOSS_X, WALL_H, W - BOSS_X, 1, "#8a6040")
    for wx in (250, 290):
        box(wx, 3, 28, 15, "#bfe3f5", "#6e4a2e")
        for y in range(4, 17, 2):
            rect(wx + 1, y, 26, 1, "#eef3f7")
        rect(wx + 13, 4, 2, 13, "#6e4a2e")
        rect(wx - 1, 17, 30, 2, "#8a6040")
    # 금색 문패 바탕 (글자는 화면이 올린다)
    x, y, w, h = BOSS["plate"]
    box(x, y, w, h, "#d6b25e", "#7a5a1e")
    rect(x + 1, y + 1, w - 2, 1, "#f0d58c")
    # 사장실 | 비서실 사이 원목 벽 + 문(금색 문턱)
    for xx in range(BOSS_X, W):
        if INNER_DOOR[0] <= xx < INNER_DOOR[1]:
            continue
        rect(xx, SPLIT, 1, 1, "#9a7652"); rect(xx, SPLIT + 1, 1, 2, "#6e4a2e"); put(xx, SPLIT + 3, "#3a2214")
    for gx in (INNER_DOOR[0] - 1, INNER_DOOR[1]):
        rect(gx, SPLIT - 2, 1, 7, "#2a160b")
    rect(INNER_DOOR[0], SPLIT + 1, INNER_DOOR[1] - INNER_DOOR[0], 2, "#c9a04a")
    # 사장실: 러그 + 손님 의자 + 탁자
    box(248, 73, 54, 23, "#8e2f34", "#5c1d22")
    rect(250, 75, 50, 19, "#a3383e")
    for xx in range(251, 299):
        put(xx, 76, "#d9b45a"); put(xx, 92, "#d9b45a")
    for yy in range(76, 93):
        put(251, yy, "#d9b45a"); put(298, yy, "#d9b45a")
    for ax in (253, 285):
        box(ax, 76, 13, 16, "#7a4128", "#3a1d12")
        rect(ax + 1, 77, 11, 4, "#9a5636"); rect(ax + 2, 82, 9, 8, "#8a4b2f")
    box(268, 80, 14, 9, "#cfe7f2", "#3a3f4a"); rect(269, 81, 12, 1, "#eef8fd")
    box(272, 82, 4, 3, "#ffffff")
    # 사장 의자 (높은 가죽 등받이)
    cx, cy = BOSS["char"][0] - 2, 30
    box(cx, cy, 20, 20, "#5a2f22", "#2a140d")
    rect(cx + 1, cy + 1, 18, 3, "#7a4330")
    for (dx, dy) in [(4, 7), (9, 7), (14, 7), (6, 11), (11, 11), (4, 15), (9, 15), (14, 15)]:
        put(cx + dx, cy + dy, "#3d1f15")
    # 책장 (오른쪽 위)
    box(304, 24, 18, 24, "#6b4226", "#2a160b")
    for i in range(3):
        by = 26 + i * 7
        rect(305, by + 5, 16, 1, "#2a160b")
        for j, c in enumerate(("#c0473a", "#3f6fc4", "#2e9b4f", "#d9b45a", "#7a4a8a", "#e9e2cf")):
            if (i + j) % 4 != 3:
                rect(306 + j * 2 + (j > 2), by + 1 + (j % 2), 2, 4 - (j % 2), c)
    # 비서 의자
    sx, sy = SEC["desk"]
    box(sx + 9, sy - 15, 16, 12, "#3a2a22", "#1a110c")
    rect(sx + 10, sy - 14, 14, 2, "#5a4234")
    # 비서실 손님 소파 (아래)
    box(250, 166, 40, 12, "#7a4128", "#3a1d12")
    rect(251, 167, 38, 3, "#9a5636")
    rect(252, 171, 17, 5, "#a86a46"); rect(271, 171, 17, 5, "#a86a46")


def boss_room_fg(cv):
    rect, box, put = cv.rect, cv.box, cv.put
    x0, y0 = BOSS["desk"]
    box(x0, y0, 48, 17, "#7a4a2a", "#2a160b")
    rect(x0 + 1, y0 + 1, 46, 1, "#a06a42")
    rect(x0 + 1, y0 + 8, 46, 8, "#5c361d")
    rect(x0 + 1, y0 + 8, 46, 1, "#d9b45a")      # 금색 테
    rect(x0 + 2, y0 + 16, 3, 2, OUT); rect(x0 + 43, y0 + 16, 3, 2, OUT)
    # 노트북(열린 뒷면)
    box(x0 + 18, 45, 14, 9, "#d9dde3", "#5f6670")
    rect(x0 + 19, 46, 12, 1, "#f5f7fa")
    rect(x0 + 24, 48, 2, 2, "#aeb5bf")
    # 결재 서류함: 검은 철망 트레이 (서류 더미는 화면이 결재 개수만큼 쌓는다)
    tx, ty = BOSS["tray"]
    box(tx, ty + 3, 13, 6, "#2f343d", "#14161b")
    rect(tx + 1, ty + 4, 11, 1, "#4a5160")
    rect(tx + 1, ty + 6, 11, 1, "#4a5160")
    # 도장 + 펜꽂이
    box(x0 + 37, 49, 4, 5, "#c0392b", "#5c1d17")
    rect(x0 + 36, 54, 6, 1, "#5c1d17")
    box(x0 + 42, 48, 4, 6, "#3a3f4a")
    put(x0 + 43, 47, "#e0352b"); put(x0 + 44, 46, "#3f6fc4")
    plant(cv, 310, 76)
    # 비서 책상(밝은 원목) + 서류철
    sx, sy = SEC["desk"]
    box(sx, sy, 34, 15, "#c99b6b", "#4a2c16")
    rect(sx + 1, sy + 1, 32, 1, "#e0b888")
    rect(sx + 1, sy + 7, 32, 7, "#9a6e45")
    rect(sx + 1, sy + 7, 32, 1, "#d9b45a")
    rect(sx + 2, sy + 14, 2, 2, OUT); rect(sx + 30, sy + 14, 2, 2, OUT)
    box(sx + 10, sy - 4, 14, 7, "#3a3f4a", "#1c1f26")
    rect(sx + 15, sy + 3, 4, 2, "#565d6b")
    for i, c in enumerate(("#3f6fc4", "#c0473a", "#2e9b4f")):
        box(sx + 26 + i * 2, sy - 1, 2, 6, c)
    # 서류 캐비닛 + 화분 (비서실 오른쪽 아래)
    box(308, 148, 12, 20, "#8a919c", "#3a3f4a")
    for i in range(3):
        rect(309, 150 + i * 6, 10, 1, "#5d6470"); rect(313, 152 + i * 6, 2, 1, "#d9dde3")
    plant(cv, 294, 164)


def draw_tree():
    """12월 장식: 비서실 크리스마스트리 (화면이 12월에만 올린다)."""
    cv = Canvas(20, 29)
    cv.rect(9, 0, 2, 1, "#f2c14e"); cv.rect(8, 1, 4, 1, "#f2c14e"); cv.rect(9, 2, 2, 1, "#f2c14e")   # 별
    rows = [(3, 2), (4, 4), (5, 6), (6, 8), (7, 4), (8, 8), (9, 10), (10, 12), (11, 6), (12, 10), (13, 12),
            (14, 14), (15, 16), (16, 8), (17, 12), (18, 14), (19, 16), (20, 18), (21, 20)]
    for y, w in rows:
        x0 = 10 - w // 2
        cv.rect(x0, y, w, 1, "#2f7a4c")
        cv.put(x0, y, "#1d4f31"); cv.put(x0 + w - 1, y, "#1d4f31")
        if w > 4:
            cv.rect(x0 + 1, y, max(1, w // 3), 1, "#3f9a62")
    cv.rect(1, 22, 18, 1, "#1d4f31")
    for x, y, c in [(9, 5, "#e0352b"), (7, 9, "#5b8dd6"), (12, 10, "#f2c14e"), (6, 13, "#f2c14e"), (11, 14, "#e0352b"),
                    (14, 15, "#5b8dd6"), (4, 18, "#e0352b"), (9, 18, "#f2c14e"), (15, 19, "#e0352b"), (7, 20, "#5b8dd6"),
                    (12, 21, "#f2c14e")]:
        cv.put(x, y, c)
    for x, y in [(8, 7), (9, 8), (10, 8), (11, 9), (12, 16), (11, 16), (10, 17), (9, 17), (8, 17), (7, 18)]:   # 금색 줄
        cv.put(x, y, "#ffe08a")
    cv.rect(8, 23, 4, 2, "#6b3e22")                                         # 줄기
    cv.box(5, 25, 10, 4, "#c0473a", "#7a2a22"); cv.rect(6, 26, 8, 1, "#d9b45a")   # 화분
    return cv


# ---------------------------------------------------------------- 엘리베이터 (1층 로비 윗벽 · 옥상 기계실 앞면)
def elevator(cv, x0, y0, w, h):
    """엘리베이터 벽 홈(그림자)만. 문틀·층 표시창·호출 버튼·미닫이 문·안쪽 칸은 화면(app.js elevEl)이 높은 해상도로 덮어 그린다."""
    rect = cv.rect
    rect(x0 - 2, y0 - 3, w + 4, h + 3, "#23262d")
    rect(x0, y0, w, h, "#9aa3ae")                    # 화면이 안 그려질 때 대비한 문
    rect(x0 + w // 2, y0, 1, h, "#4a5160")


# ---------------------------------------------------------------- 옥상 정원 (발령층)
LOUNGE_COLORS = [("#3f9bb8", "#2f7f99", "#9fd3e6"), ("#e8836b", "#c9614a", "#f6c2b3"),
                 ("#f2c14e", "#c8962a", "#fbe3a0"), ("#5b7fc9", "#3f5fa8", "#b9c9ee")]
TOWELS = [("#f4f1e8", "#e0352b"), ("#f4f1e8", "#2f9bb3"), ("#fff3a8", "#e07b2a"), ("#f4f1e8", "#5aa07a")]


def mix(a, b, t):
    a, b = hexc(a), hexc(b)
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)


def parasol_spots():
    """선베드 두 개마다 사이에 파라솔 하나 (가운데 x, 캐노피 중심 y)"""
    out = []
    for ly in sorted({y for _, y in L.LOUNGERS}):
        xs = sorted(x for x, y in L.LOUNGERS if y == ly)
        for i in range(0, len(xs) - 1, 2):
            out.append(((xs[i] + 18 + xs[i + 1]) // 2, ly - 4, i // 2))
    return out


def lounger(cv, lx, ly, k, used):
    box, rect, put = cv.box, cv.rect, cv.put
    a, b, hi = LOUNGE_COLORS[k % 4]
    rect(lx + 3, ly + 3, 18, 34, "#8a5d3b")                 # 그림자
    box(lx, ly, 18, 34, "#f4f1e8", "#5d6470")               # 흰 틀
    rect(lx + 2, ly + 2, 14, 11, hi)                         # 세운 등받이
    for yy in range(ly + 3, ly + 13, 2):
        rect(lx + 2, yy, 14, 1, a)
    rect(lx + 1, ly + 13, 16, 1, "#9aa2ad")                  # 접히는 곳
    rect(lx + 2, ly + 14, 14, 18, a)                         # 방석
    for yy in (ly + 20, ly + 26):
        rect(lx + 2, yy, 14, 1, b)
    rect(lx + 3, ly + 3, 12, 1, "#ffffff")
    tx, ty = lx + 21, ly + 16                                # 옆 탁자 + 주스
    box(tx, ty, 6, 6, "#fbf6ec", "#8a919c")
    rect(tx + 2, ty + 2, 2, 3, "#f2a03c"); put(tx + 4, ty + 1, "#e0352b"); put(tx + 3, ty + 1, "#e0352b")
    if not used:                                             # 빈 선베드: 개어 둔 수건
        c1, c2 = TOWELS[k % 4]
        box(lx + 3, ly + 23, 12, 7, c1, "#9aa2ad"); rect(lx + 4, ly + 25, 10, 1, c2); rect(lx + 4, ly + 27, 10, 1, c2)


def blanket(cv, lx, ly, k):
    """누운 직원 위에 덮은 비치 타월 (그림 앞 장)"""
    c1, c2 = TOWELS[k % 4]
    cv.box(lx + 1, ly + 9, 16, 22, c1, "#8a919c")
    for yy in range(ly + 14, ly + 30, 5):
        cv.rect(lx + 2, yy, 14, 2, c2)
    cv.rect(lx + 2, ly + 10, 14, 2, "#ffffff")              # 접어 내린 윗단


def parasol(cv, cx, cy, c1, c2, shadow=False):
    r, ry = 11, 9
    for dy in range(-ry, ry + 1):
        for dx in range(-r, r + 1):
            q = (dx / r) ** 2 + (dy / ry) ** 2
            if q > 1:
                continue
            if shadow:
                cv.put(cx + dx + 3, cy + dy + 7, "#8a5d3b")
                continue
            seg = int((math.atan2(dy, dx) + math.pi) / (math.pi / 4)) % 2
            c = c1 if seg else c2
            if q > .78:
                c = mix(c, "#2a2633", .35)
            elif dy < -ry * .3 and dx < 0:
                c = mix(c, "#ffffff", .25)                    # 윗면 빛
            cv.put(cx + dx, cy + dy, c)
    cv.rect(cx - 1, cy - 1, 2, 2, "#5d6470")


def roof_bg(cv, used):
    rect, box, put = cv.rect, cv.box, cv.put
    S = L.ROOF_SKY
    for y in range(S):                                       # 하늘 (시간대 색은 화면이 덧칠)
        rect(0, y, W, 1, mix("#8ccdf0", "#d4edf9", y / S))
    for cx, cy, w in ((24, 5, 16), (96, 3, 22), (150, 7, 14), (246, 4, 20), (296, 9, 14)):
        rect(cx + 2, cy - 1, w - 6, 1, "#ffffff"); rect(cx, cy, w, 2, "#ffffff"); rect(cx + 1, cy + 2, w - 3, 1, "#e6f3fb")
    x, k = 0, 0                                              # 먼 도시 빌딩
    while x < W:
        bw, bh = 7 + (k * 5) % 9, 5 + (k * 7) % 11
        col = ("#7d8fa8", "#6f829c", "#8899b0")[k % 3]
        rect(x, S - bh, bw, bh, col)
        rect(x, S - bh, bw, 1, mix(col, "#ffffff", .25))
        for yy in range(S - bh + 2, S - 1, 3):
            for xx in range(x + 2, x + bw - 1, 3):
                put(xx, yy, "#c9d6e6")
        if k % 4 == 1:
            rect(x + bw // 2, S - bh - 3, 1, 3, col)
        x += bw + 1 + (k % 2)
        k += 1
    for xx in range(0, W, 12):                               # 유리 난간
        rect(xx, S - 6, 1, 6, "#9aa0aa")
    rect(0, S - 6, W, 1, "#b9c2cc")
    rect(0, S, W, 2, "#e1e4e9"); rect(0, S + 2, W, 3, "#a4aab4"); rect(0, S + 5, W, 1, "#6d737e")
    y0 = S + 6                                               # 나무 데크
    for y in range(y0, H):
        r = (y - y0) // 4
        for xx in range(W):
            c = ("#bf8a58", "#b7824f", "#c48e5d")[r % 3]
            if (y - y0) % 4 == 3:
                c = "#a06d43"                                # 판자 사이 (옅게 — 벽돌처럼 안 보이게)
            elif (xx + r * 37) % 96 == 0:
                c = "#a87447"
            elif (xx * 7 + y * 3) % 41 == 0 or (xx * 5 + y * 11) % 53 == 0:
                c = "#b07a4a"                                # 나뭇결
            put(xx, y, c)
    hx, _, hw, hh = L.ROOF_HUT                               # 가운데 돌길 (엘리베이터 → 선베드)
    for y in range(hh, H - 4):
        for xx in range(hx + 4, hx + hw - 4):
            tx, ty = (xx - hx - 4) // 7, (y - hh) // 6
            c = ("#cfc8ba", "#c4bdae")[(tx + ty) % 2]
            if (xx - hx - 4) % 7 == 6 or (y - hh) % 6 == 5:
                c = "#8f8a7f"
            put(xx, y, c)
    box(hx, 0, hw, 10, "#9aa2ad", "#4a5160")                 # 엘리베이터 기계실: 지붕
    rect(hx + 1, 1, hw - 2, 1, "#c7ced8")
    for xx in range(hx + 4, hx + hw - 4, 6):                 # 환기구
        rect(xx, 4, 4, 3, "#6d7682"); rect(xx, 5, 4, 1, "#4a5160")
    rect(hx, 10, hw, hh - 10, "#e2ddd2")                     # 앞면 (스투코)
    for yy in range(12, hh - 1, 4):
        rect(hx + 1, yy, hw - 2, 1, "#d8d2c5")
    rect(hx, 10, hw, 1, "#8a8f99"); rect(hx, hh - 1, hw, 1, "#7a756b")
    rect(hx, 10, 1, hh - 10, "#a49e92"); rect(hx + hw - 1, 10, 1, hh - 10, "#a49e92")
    elevator(cv, *L.ROOF_DOOR)
    for lx in (hx + 3, hx + hw - 5):                         # 벽등
        box(lx, 27, 3, 4, "#fff3c4", "#7a756b")
    # 온수 풀
    px0, py0, px1, py1 = 230, 34, 318, 96
    rect(px0 + 3, py0 + 3, px1 - px0, py1 - py0, "#8a5d3b")
    box(px0, py0, px1 - px0, py1 - py0, "#eef1f5", "#8a919c")
    for xx in range(px0 + 2, px1 - 1, 4):
        put(xx, py0 + 1, "#cfd6de"); put(xx, py1 - 2, "#cfd6de")
    rect(px0 + 3, py0 + 3, px1 - px0 - 6, py1 - py0 - 6, "#4fb8e0")
    rect(px0 + 3, py0 + 3, px1 - px0 - 6, 4, "#2f86ad")
    for y in range(py0 + 10, py1 - 5, 5):
        for xx in range(px0 + 6 + (y * 3) % 9, px1 - 10, 13):
            rect(xx, y, 5, 1, "#8fdcf5")
    for xx in (px1 - 16, px1 - 11):                          # 사다리
        rect(xx, py0 - 2, 1, 12, "#c7ced8")
    for yy in range(py0 + 1, py0 + 10, 3):
        rect(px1 - 15, yy, 4, 1, "#e9edf2")
    for dy in range(-4, 5):                                  # 튜브
        for dx in range(-4, 5):
            q = dx * dx + dy * dy
            if 5 <= q <= 18:
                put(252 + dx, 64 + dy, "#e0352b" if (dx > 0) == (dy > 0) else "#fbf6ec")
    # 바비큐 + 테이블
    box(236, 114, 16, 12, "#2a2e36", "#111015")
    for xx in range(238, 250, 2):
        rect(xx, 116, 1, 8, "#6b7382")
    rect(240, 118, 3, 2, "#c0473a"); rect(245, 120, 3, 2, "#c0473a")   # 고기
    rect(238, 126, 1, 4, "#111015"); rect(249, 126, 1, 4, "#111015")
    box(262, 110, 22, 14, "#fbf6ec", "#8a919c")
    rect(266, 113, 2, 3, "#5ee08a"); rect(272, 114, 3, 2, "#f2a03c"); rect(278, 112, 2, 3, "#f19c8c")
    for sx in (258, 284):
        box(sx, 125, 6, 5, "#3f9bb8", "#2f5d73")
    # 화단 (아래쪽)
    for x0, x1 in ((4, 186), (228, 320)):
        box(x0, H - 17, x1 - x0, 13, "#7a5233", "#4a3020")
        rect(x0 + 1, H - 16, x1 - x0 - 2, 3, "#5a3d26")
        for xx in range(x0 + 2, x1 - 4, 5):
            rect(xx, H - 19, 5, 5, ("#3f8f4f", "#2f7a4c")[(xx // 5) % 2])
            rect(xx + 1, H - 20, 3, 1, "#5aa86a")
            if (xx // 5) % 3 == 0:
                put(xx + 2, H - 18, ("#f2c14e", "#e0352b", "#f7b9cc")[(xx // 15) % 3])
    for cx, cy, _ in parasol_spots():                         # 파라솔 그림자
        parasol(cv, cx, cy, None, None, shadow=True)
    for k, (lx, ly) in enumerate(L.LOUNGERS):
        lounger(cv, lx, ly, k, k in used)
    # 큰 화분 야자수 (풀 옆)
    box(300, 104, 14, 12, "#c0473a", "#7a2a22"); rect(301, 105, 12, 2, "#5a3d26")


def roof_fg(cv, used):
    for k, (lx, ly) in enumerate(L.LOUNGERS):
        if k in used:
            blanket(cv, lx, ly, k)
    for cx, cy, i in parasol_spots():
        a, b = (("#e0352b", "#fbf6ec"), ("#2f9bb3", "#fbf6ec"))[i % 2]
        parasol(cv, cx, cy, a, b)
    cv.rect(306, 94, 2, 10, "#7a5233")                        # 야자수 줄기 + 잎
    for dx, dy in ((-6, 0), (0, -4), (6, 0), (-9, 4), (9, 4), (-3, -2), (3, -2)):
        cv.rect(307 + dx - 2, 92 + dy, 5, 2, "#2f7a4c")
        cv.rect(307 + dx - 1, 92 + dy - 1, 3, 1, "#5aa86a")


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    with open(os.path.join(ROOT, "employees.json"), encoding="utf-8") as f:
        reg = json.load(f)
    global LAY, H
    LAY = L.compute(reg)
    H = LAY["H"]
    occupied = {(e["dept"], e["slot"]) for e in reg["employees"]}
    bg = Canvas(W, H); draw_bg(bg, reg); bg.save("bg.png")
    fg = Canvas(W, H); draw_fg(fg, reg, occupied); fg.save("fg.png")
    for e in reg["employees"]:
        draw_char(e["look"]).save(f"char_{e['id']}.png")
    draw_char(BOSS_LOOK).save("char_boss.png")
    draw_char(SEC_LOOK).save("char_secretary.png")
    draw_tree().save("deco_tree.png")
    used = {e["slot"] for e in reg["employees"] if e.get("dept") == L.ROOF}   # 옥상 정원 (발령층)
    rb = Canvas(W, H); roof_bg(rb, used); rb.save("roof_bg.png")
    rf = Canvas(W, H); roof_fg(rf, used); rf.save("roof_fg.png")
    for k in ("dots", "alert", "check"):
        draw_bubble(k).save(f"bubble_{k}.png")
    print("그림 생성 완료 →", OUTDIR)


if __name__ == "__main__":
    main()
