"""사무실 배치 계산 — 부서 수·책상 수에 맞춰 자리를 자동으로 늘린다.
그림 생성기(art/draw.py)와 서버(server.py)가 같이 쓴다.

부서는 2개씩 한 줄(띠)로 놓고, 띠 사이에 복도를 둔다.
부서 하나 = 책상 2개씩 한 줄, 책상이 늘면 줄이 늘어난다.
"""
import math

STAFF_W = 192         # 직원 공간 폭 (192~196 = 벽)
HALL = (196, 216)     # 출퇴근 복도(로비) — 정문에서 올라와 부서 복도·비서실로 갈라짐
BOSS_X = 220          # 사장 구역 시작 x (216~220 = 벽)
W = 324               # 전체 폭 (사장 구역 220~324: 위 사장실 + 아래 비서실)
BOSS_SPLIT = 98       # 사장실 | 비서실 사이 벽 y (98~102)
WALL_H = 20           # 벽 높이
TOP = WALL_H + 3      # 바닥 시작
COLS = [(0, 95), (98, 94)]   # (시작 x, 폭) — 가운데 95~98 = 파티션
DESK_Y0 = 29          # 띠 시작 → 첫 책상 y
ROW_PITCH = 44        # 책상 줄 간격
BAND_PAD = 6          # 띠 아래 여백
CORR_H = 12           # 복도(위아래 파티션 포함)
MIN_H = 180           # 사장실 + 비서실이 들어갈 최소 높이
DOOR_GAPS = [(42, 52), (140, 150)]   # 띠 아래 파티션의 출입구 (왼쪽·오른쪽 부서)
BOTTOM = 4            # 아래 바깥벽 두께
ENTRANCES = [(198, 214)]   # 정문 하나 — 출퇴근은 모두 로비 복도로 (부서를 가로지르지 않음)


# 발령층 = 옥상 정원 (1층과 같은 크기). 엘리베이터는 1층 로비 맨 위 벽, 옥상에선 기계실 앞면 — 같은 x
ROOF = "roof"                     # 발령된 직원의 dept 값 (slot = 선베드 번호)
ELEV = [199, 3, 14, 18]           # 1층 로비 윗벽 엘리베이터 문 (x, y, w, h)
ROOF_SKY = 22                     # 옥상 위쪽 하늘 띠 높이 (그 아래 난간)
ROOF_HUT = [188, 0, 36, 44]       # 옥상 엘리베이터 기계실 (x, y, w, h)
ROOF_DOOR = [199, 26, 14, 18]     # 기계실 앞면 엘리베이터 문
LOUNGERS = [(x, y) for y in (50, 120) for x in (12, 58, 104, 150)]   # 선베드 왼쪽 위 (18×34), 8자리
ROOF_LANE = 84                    # 선베드 두 줄 사이 걷는 길 (캐릭터 윗변 y)


def roof_spot(k):
    """선베드 k번에 누운 캐릭터 자리 (그림 왼쪽 위)"""
    x, y = LOUNGERS[k % len(LOUNGERS)]
    return [x + 1, y - 6]


def desk_xy(col, band_y, k):
    x0 = COLS[col][0]
    r, c = divmod(k, 2)
    return x0 + 6 + c * 48, band_y + DESK_Y0 + r * ROW_PITCH


def compute(reg):
    """→ {W, H, bands:[{y,h,deps}], corridors:[y], departments:[{..., plate, zone}], desks:[{x,y,dept,slot}]}"""
    deps = reg["departments"]
    out = {"W": W, "bands": [], "corridors": [], "departments": [], "desks": [], "lounges": []}
    y = TOP
    # under = 그 부서 아래에 붙여 쌓는 부서 (같은 칸, 오른쪽 칸이면 로비 쪽 벽에 자기 문)
    top = [d for d in deps if not d.get("under") or not any(o["id"] == d["under"] for o in deps)]
    subs = {}
    for d in deps:
        if d not in top:
            subs.setdefault(d["under"], []).append(d)
    bands = [top[i:i + 2] for i in range(0, len(top), 2)]
    hgt = lambda r: DESK_Y0 + 17 + ROW_PITCH * (r - 1) + BAND_PAD   # noqa: E731
    rows_of = lambda d: math.ceil(max(d.get("desks", 2), 1) / 2)    # noqa: E731
    for bi, band in enumerate(bands):
        rws = [rows_of(d) for d in band]
        colh = [hgt(r) + sum(hgt(rows_of(s)) for s in subs.get(d["id"], [])) for d, r in zip(band, rws)]
        h = max(colh)
        for ci, d in enumerate(band):
            x0, w = COLS[ci]
            zh = hgt(rws[ci])                      # 부서는 자기 책상 줄만큼만 (남는 칸 = 휴게실)
            stack, rest = subs.get(d["id"], []), h - colh[ci]
            if not stack and 0 < rest < 30:        # 휴게실이 되기엔 좁은 틈은 부서에 붙임
                zh, rest = h, 0
            # 첫 띠는 벽에 큰 표지판, 그다음 띠는 위 복도 파티션에 붙인 표지판
            plate = [x0 + 4, 4, 48, 11] if bi == 0 else [x0 + 2, y - 9, 40, 9]
            # 출퇴근 길: 로비 → 이 부서와 닿은 복도(첫 띠는 아래, 나머지는 위) → 파티션 출입구 → 책상
            corr = (y + h if bi < len(bands) - 1 else None) if bi == 0 else y - CORR_H
            out["departments"].append(dict(d, plate=plate, zone=[x0, y, w, zh], col=ci, band=bi,
                                           corr=corr, gap=sum(DOOR_GAPS[ci]) / 2))
            for k in range(d.get("desks", 2)):
                dx, dy = desk_xy(ci, y, k)
                out["desks"].append({"x": dx, "y": dy, "dept": d["id"], "slot": k})
            sy = y + zh
            for si, s in enumerate(stack):
                sh = hgt(rows_of(s)) + (rest if si == len(stack) - 1 and rest < 30 else 0)
                door = [sy + 2, sy + 16] if x0 + w >= STAFF_W else None    # 로비 쪽 벽 문 (y 범위, 의자 줄 위 통로)
                out["departments"].append(dict(s, plate=[x0 + 2, sy - 6, 40, 9], zone=[x0, sy, w, sh], col=ci,
                                               band=bi, corr=None, gap=sum(DOOR_GAPS[ci]) / 2,
                                               stacked=True, door=door))
                for k in range(s.get("desks", 2)):
                    dx, dy = desk_xy(ci, sy, k)
                    out["desks"].append({"x": dx, "y": dy, "dept": s["id"], "slot": k})
                sy += sh
            if sy < y + h:
                out["lounges"].append([x0, sy, w, y + h - sy])
        out["bands"].append({"y": y, "h": h, "cols": len(band)})
        y += h
        if bi < len(bands) - 1:
            out["corridors"].append(y)
            y += CORR_H
    out["H"] = max(y, MIN_H) + BOTTOM
    out["entrances"] = ENTRANCES
    out["hall"] = list(HALL)
    out["bossX"], out["split"] = BOSS_X, BOSS_SPLIT
    return out


def seat(lay, emp):
    """직원 → 책상 dict (부서·자리 번호로 찾음)"""
    for d in lay["desks"]:
        if d["dept"] == emp["dept"] and d["slot"] == emp["slot"]:
            return d
    return None
