// AI 사무실 화면
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let GW = 256, GH = 134;   // 그림 격자 크기 (서버 배치 계산값으로 바뀜)
let S = null;          // 서버 상태
let selId = null;      // 열린 직원
let selDept = null;    // 열린 부서
let tab = null;
let wasWorking = new Set();
let FLOOR = "1";                 // 보고 있는 층: "1" = 사무실, "roof" = 옥상 정원(발령층)
const ROOF_IN = new Set();       // 방금 발령돼 옥상 엘리베이터에서 걸어 나올 직원
const ELEV_ARRIVE = new Set();   // 방금 복귀해 1층 엘리베이터에서 걸어 나올 직원

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const j = await r.json();
  if (!r.ok || j.error) throw new Error(j.error || r.status);
  return j;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.remove("hidden");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.add("hidden"), 3200);
}
const U = (n) => `calc(${n} * var(--u))`;
const emp = (id) => S.employees.find((e) => e.id === id);
const dept = (id) => S.departments.find((d) => d.id === id);
let ART_V = Date.now();
const sprite = (id) => `url(art/char_${id}.png?v=${ART_V})`;
const hasCard = (e) => e.kind !== "card" || e.cardInfo?.exists;

const deptName = (e) => e.roof ? "옥상 정원 (발령)" : dept(e.dept)?.name || "";
function statusOf(e) {
  if (e.roof) return ["roof", "옥상 휴식 중"];
  if (e.working) return ["working", "일하는 중"];
  if (!hasCard(e)) return ["hire", "채용 전"];
  if (e.pending) return ["alert", `결재 ${e.pending}건`];
  if (e.unseen) return ["alert", `새 보고 ${e.unseen}건`];
  if (e.auto) return ["auto", "자동 근무"];
  return ["idle", "대기"];
}

// ---------------------------------------------------------------- 크기 맞추기
function fit() {
  const cl = document.body.classList;
  const panel = (cl.contains("panel-open") ? 440 : 0) + (cl.contains("daily-open") ? 560 : 0);
  const w = window.innerWidth - panel - 60, h = window.innerHeight - 56 - 30;
  const u = Math.max(2, Math.min(w / GW, h / GH) * 0.98);   // 넓은 그림(직원 공간+사장실)을 화면 폭에 맞춰
  document.documentElement.style.setProperty("--u", u + "px");
  const o = $("#office"); o.style.width = U(GW); o.style.height = U(GH);
}
window.addEventListener("resize", fit);

// ---------------------------------------------------------------- 사무실 그리기
// 책상 스탠드 층: 책상 앞판(fg 그림) 위, 밤 덧칠(#light) 아래 — 꺼진 스탠드는 밤이면 같이 어두워짐
function lampLayer() {
  let lp = $("#lamps");
  if (!lp) { lp = document.createElement("div"); lp.id = "lamps"; $("#office").insertBefore(lp, $("#light") || $("#labels")); }
  return lp;
}
function drawOffice() {
  const lamps = lampLayer(); lamps.innerHTML = "";
  if (FLOOR === "roof") return drawRoof();
  const box = $("#people"), bub = $("#bubbles"), lab = $("#labels");
  box.innerHTML = ""; bub.innerHTML = ""; lab.innerHTML = "";
  if (S.elev) box.appendChild(elevEl(S.elev, "roof"));   // 로비 맨 위 엘리베이터 (누르면 옥상 정원)

  // 부서 표지판
  for (const d of S.departments) {
    const [x, y, w, h] = d.plate;
    const members = S.employees.filter((e) => e.dept === d.id);
    const alerts = members.filter((e) => e.unseen || e.pending).length;
    const working = members.filter((e) => e.working).length;
    const p = document.createElement("button");
    p.className = "plate" + (selDept === d.id ? " sel" : "");
    p.style.left = U(x); p.style.top = U(y); p.style.width = U(w); p.style.height = U(h - 1);
    p.innerHTML = `<span>${esc(d.name)}</span>${working ? `<i class="dot work"></i>` : ""}${alerts ? `<i class="dot alert"></i>` : ""}`;
    p.title = `${d.name} — 눌러서 부서 현황 보기`;
    p.onclick = () => openDept(d.id);
    lab.appendChild(p);
  }
  // 책상 이름표
  for (const dk of S.desks) {
    const who = S.employees.find((e) => e.dept === dk.dept && e.slot === dk.slot);
    // 책상 왼쪽 뒤 모서리에 집게로 단 스탠드 (불은 light()가 켬: 저녁·밤 + 일하는 중)
    const lm = document.createElement("div");
    lm.className = "dlamp"; lm.dataset.k = dk.dept + ":" + dk.slot;
    lm.style.left = U(dk.x); lm.style.top = U(dk.y - 13);
    lm.innerHTML = `<i class="clamp"></i><i class="pole"></i><i class="arm"></i><i class="joint"></i><i class="shade"><b></b></i>`;
    lamps.appendChild(lm);
    const n = document.createElement("div");
    n.className = "nameplate" + (who ? "" : " vacant");
    n.style.left = U(dk.x + 3); n.style.top = U(dk.y + 8); n.style.width = U(28); n.style.height = U(5);
    n.textContent = who ? who.name : "빈 자리";
    if (who) n.onclick = () => openPanel(who.id, true);
    lab.appendChild(n);
    if (who && onSeat(who)) {   // 모니터: 일하는 중 = 글자가 흐름 / 자리에만 있음 = 대기 화면 / 퇴근 = 꺼짐(그림 그대로)
      const sc = document.createElement("div");
      sc.className = "screen " + (who.working ? "on" : "idle");
      sc.style.left = U(dk.x + 11); sc.style.top = U(dk.y - 3); sc.style.width = U(12); sc.style.height = U(5);
      if (who.working) {
        const lines = Array.from({ length: 6 }, (_, i) => {
          const c = ["#5ee08a", "#8fd0ff", "#f2c14e", "#e9edf2"][(i * 7 + dk.x) % 4], w = 25 + ((i * 41 + dk.x * 3) % 60);
          return `<i style="width:${w}%;background:${c};margin-left:${U(i % 3 === 2 ? 2.1 : 0.7)}"></i>`;
        }).join("");
        sc.innerHTML = `<div class="code" style="animation-delay:-${((Date.now() / 1000) % 3).toFixed(2)}s">${lines}${lines}</div>`;
      }
      lab.appendChild(sc);
    }
    if (!who) {   // 빈 자리 없애기
      const x = document.createElement("button");
      x.className = "desk-x"; x.textContent = "✕"; x.title = "이 빈 자리 없애기";
      x.style.left = U(dk.x + 31); x.style.top = U(dk.y + 8); x.style.width = U(5); x.style.height = U(5);
      x.onclick = () => removeDesk(dk);
      lab.appendChild(x);
      continue;
    }
    if (who.working) continue;   // 일하는 중엔 퇴근 못 시킴
    const on = onSeat(who), b = document.createElement("button");
    b.className = "duty-btn " + (on ? "off" : "on");
    b.textContent = on ? "퇴근" : "출근";
    b.title = on ? `${who.name} 퇴근시키기` : `${who.name} 출근시키기`;
    if (on) { b.style.left = U(dk.x + 30); b.style.top = U(dk.y + 1); b.style.width = U(9); b.style.height = U(5); }
    else { b.style.left = U(dk.x + 10); b.style.top = U(dk.y - 9); b.style.width = U(14); b.style.height = U(7); }
    b.dataset.id = who.id;
    onPress(b, () => on ? clockOut(who) : clockIn(who));
    lab.appendChild(b);
  }
  drawBoss(lab, box, bub);
  for (const [id, el] of WALK) if (id !== "boss" && id !== "secretary" && el.dataset.floor !== "roof") box.appendChild(el);   // 걷는 중인 사람은 같은 그림으로 이어 걷게
  // 직원 (출근했거나 일하는 중인 사람만 자리에 앉힘)
  const nowSeat = new Set();
  for (const e of S.employees) {
    if (e.roof) continue;   // 옥상 정원(발령) 직원은 1층에 안 보임
    const [x, y] = e.pos;
    const kind0 = e.working ? "dots" : (e.unseen || e.pending) ? "alert" : null;
    if (WALK.has(e.id)) { if (onSeat(e)) nowSeat.add(e.id); continue; }   // 출퇴근 걷는 중 (위에서 이미 붙임)
    if (!onSeat(e)) {
      if (kind0 === "alert") {   // 퇴근해 있어도 새 보고는 책상 위에 표시
        const b = document.createElement("div");
        b.className = "bubble"; b.style.backgroundImage = "url(art/bubble_alert.png)";
        b.style.left = U(x + 12); b.style.top = U(y - 13); bub.appendChild(b);
      }
      continue;
    }
    nowSeat.add(e.id);
    const d = document.createElement("div");
    d.className = "emp";
    if (!hasCard(e)) d.classList.add("empty");
    if (e.working) d.classList.add("working");
    if (e.id === selId) d.classList.add("sel");
    d.style.left = U(x); d.style.top = U(y);
    d.dataset.id = e.id;
    const sp = document.createElement("div");
    sp.className = "sprite"; sp.style.backgroundImage = sprite(e.id);
    sp.style.animationDelay = `${-Math.random() * 4}s, ${-Math.random() * 2}s`;
    d.appendChild(sp);
    d.addEventListener("mouseenter", () => showTag(e, d));
    d.addEventListener("mouseleave", () => $("#tag").classList.add("hidden"));
    d.addEventListener("click", () => openPanel(e.id, true));
    box.appendChild(d);

    const kind = e.working ? "dots" : (e.unseen || e.pending) ? "alert" : null;
    if (kind) {
      const b = document.createElement("div");
      b.className = "bubble" + (kind === "dots" ? " typing" : "");
      b.style.backgroundImage = `url(art/bubble_${kind}.png)`;
      b.style.left = U(x + 12); b.style.top = U(y - 13);
      bub.appendChild(b);
    }
  }
  if (S.bossDuty) { nowSeat.add("boss"); nowSeat.add("secretary"); }
  if (ASSIGNING && S.bossDuty) {   // 비서가 업무 지시를 읽는 중
    const b = document.createElement("div");
    b.className = "bubble typing"; b.style.backgroundImage = "url(art/bubble_dots.png)";
    b.style.left = U(SEC.char[0] + 12); b.style.top = U(SEC.char[1] - 13); bub.appendChild(b);
  }
  drawDoors(lab);
  light();
  if (document.body.classList.contains("dragging")) { document.body.classList.remove("dragging"); startDrag(); }   // 끌어오는 중에 다시 그려도 표시 유지
  for (const id of nowSeat) {
    if (ELEV_ARRIVE.has(id)) { ELEV_ARRIVE.delete(id); whenArrived(box.querySelector(`.emp[data-id="${id}"]`), () => walk(id, true, "elev")); }   // 옥상에서 복귀 = 엘리베이터에서 내려 책상으로
    else if (seated && !seated.has(id)) walk(id, true);   // 새로 출근한 사람은 밖에서 걸어 들어옴
  }
  seated = nowSeat;
}

// ---------------------------------------------------------------- 출근·퇴근
let seated = null;   // 지난번에 자리에 있던 직원 (처음 그릴 땐 걷지 않음)
const onSeat = (e) => !!(e.duty || e.working);
// 출퇴근 버튼은 누르는 순간 실행 — 누르고 떼는 사이에 화면이 다시 그려져 버튼이 바뀌어도 클릭이 사라지지 않게
function onPress(b, fn) {
  b.onpointerdown = (ev) => { if (ev.button) return; ev.stopPropagation(); ev.preventDefault(); b._pressed = true; fn(); };
  b.onclick = (ev) => { ev.stopPropagation(); if (!b._pressed) fn(); };   // 키보드(Enter)로 누를 때
}
const WALK = new Map();   // 출퇴근 걷는 중인 id → 그림 요소 (다른 사람이 출근해 화면을 다시 그려도 이어 걷게)
function walk(id, enter, via) {   // 출입문(via="elev"면 로비 엘리베이터) ↔ 책상 걷기. 끝나면 Promise
  const el = WALK.get(id) || document.querySelector(`.emp[data-id="${id}"]`);
  const e = id === "boss" ? { pos: BOSS.char } : id === "secretary" ? { pos: SEC.char } : emp(id);
  if (!el || !e) return Promise.resolve();
  const u = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--u")) || 4;
  const [px, py] = e.pos, out = GH + 2;
  // 모두 정문 → 로비 복도로 들어옴. 직원: 부서 복도 → 파티션 출입구 → 책상 / 사장·비서: 비서실 문 → (사장은 안쪽 문 지나 사장실)
  const hall = S.hall || [196, 216], mx = (hall[0] + hall[1]) / 2 - 8, REC_Y = 146, LANE = 225;
  let pts;
  if (id === "boss" || id === "secretary") pts = [[mx, out], [mx, REC_Y], [LANE, REC_Y], [LANE, py], [px, py]];
  else {
    const d = dept(e.dept) || {};
    if (d.corr != null) { const cy = d.corr - 13, gx = d.gap - 8; pts = [[mx, out], [mx, cy], [gx, cy], [gx, py], [px, py]]; }
    else if (d.door) { const ly = d.door[1] - 25, gx = d.gap - 8; pts = [[mx, out], [mx, ly], [gx, ly], [gx, py], [px, py]]; }   // 아래에 붙인 부서: 로비 쪽 자기 문으로
    else pts = [[mx, out], [mx, py], [px, py]];
  }
  if (via === "elev") { const [, ey, , eh] = S.elev; pts[0] = [mx, ey + eh - 27]; pts.splice(1, 0, [mx, ey + eh - 21]); }
  if (via === "elev") openElev(total0(pts) / WALK_SPEED * 1000); else openDoor(mx + 8, total0(pts) / WALK_SPEED * 1000);
  if (!enter) pts = pts.reverse();
  el.getAnimations().forEach((x) => x.cancel());   // 들어오다 바로 퇴근하면 앞 걸음은 멈춤
  el.classList.add("walking");
  WALK.set(id, el);
  const a = el.animate(pathFrames(pts, px, py, u, enter ? 0 : pts.length - 1), { duration: total0(pts) / WALK_SPEED * 1000, easing: "linear", fill: "forwards" });
  el._walk = a;   // 걷는 도중 방향을 바꾸면(퇴근하다 다시 출근) 앞 걸음의 마무리가 새 걸음을 지우지 않게
  const done = () => { if (el._walk === a && WALK.get(id) === el) WALK.delete(id); };
  return a.finished.then(() => { if (el._walk !== a) return; el.classList.remove("walking"); if (enter) a.cancel(); done(); }, done);
}
const WALK_SPEED = 220;    // 출퇴근 걷는 속도 (격자 칸/초)
// 지나갈 점들 → 애니메이션 프레임 (hide = 투명하게 둘 점 번호: 문 밖)
function pathFrames(pts, px, py, u, hide = -1) {
  const dist = [0]; for (let i = 1; i < pts.length; i++) dist.push(dist[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const total = dist.at(-1) || 1;
  return pts.map((p, i) => ({ transform: `translate(${(p[0] - px) * u}px, ${(p[1] - py) * u}px)`, offset: dist[i] / total, opacity: i === hide ? 0 : 1 }));
}
async function clockIn(e) {   // 안내창 없이 걸어 들어오기만
  try { await api("/api/duty", { id: e.id, on: true }); } catch (x) { return toast(x.message); }
  await refresh();
}
async function clockOut(e) {   // 그 사람 버튼만 치우고 바로 걸어 나감 — 다른 사람 출퇴근은 동시에 해도 됨
  document.querySelector(`.duty-btn[data-id="${e.id}"]`)?.remove();
  const out = Promise.all([walk(e.id, false), e.id === "boss" ? sleep(200).then(() => walk("secretary", false)) : null]);
  try { await api("/api/duty", { id: e.id, on: false }); } catch (x) { toast(x.message); }
  await out;
  await refresh();
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const total0 = (pts) => pts.slice(1).reduce((a, p, i) => a + Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]), 0);

// ---------------------------------------------------------------- 아침 브리핑 (비서)
async function openBriefing() {
  let m = $("#brief");
  if (!m) {
    m = document.createElement("div"); m.id = "brief"; m.className = "modal hidden";
    m.onclick = (ev) => { if (ev.target === m) m.classList.add("hidden"); };
    document.body.appendChild(m);
  }
  m.innerHTML = `<div class="brief-card"><p class="none">비서가 자료를 모으는 중…</p></div>`;
  m.classList.remove("hidden");
  let B;
  try { B = await api("/api/briefing"); } catch (x) { m.querySelector(".brief-card").innerHTML = `<p class="none">${esc(x.message)}</p>`; return; }
  const hr = new Date().getHours(), hi = hr < 11 ? "좋은 아침이에요" : hr < 18 ? "안녕하세요" : "늦게까지 고생 많으세요";
  const li = (arr, f) => arr.length ? `<ul>${arr.map(f).join("")}</ul>` : `<p class="none">없어요</p>`;
  m.querySelector(".brief-card").innerHTML = `
    <button class="brief-x" title="닫기">✕</button>
    <div class="brief-top"><div class="mini sprite" style="background-image:url(art/char_secretary.png?v=${ART_V})"></div>
      <div><b>${hi}, 사장님.</b><small>${esc(B.date)} 브리핑</small></div></div>
    <div class="brief-kpi">
      <div><b>${B.todoLeft}</b><span>오늘 남은 일</span></div>
      <div class="${B.pending.length ? "hot" : ""}"><b>${B.pending.length}</b><span>결재 기다림</span></div>
      <div><b>${B.unread}</b><span>안 읽은 보고</span></div>
      <div><b>$${Number(B.monthCost).toFixed(2)}</b><span>이번 달 비용</span></div>
    </div>
    <div class="brief-grid">
      <section><h5>📅 오늘 할 일</h5>${li(B.todo, (t) => `<li>${esc(t.text)}<em>${esc(t.sec)}</em></li>`)}</section>
      <section><h5>✅ 어제 끝낸 일 <small>${esc(B.yesterdayLabel)}</small></h5>${li(B.yesterday, (t) => `<li>${esc(t)}</li>`)}</section>
      ${B.pending.length ? `<section class="wide"><h5>🔴 결재 기다림</h5>${li(B.pending, (p) => `<li><b>${esc(p.who)}</b> ${esc(p.what)}</li>`)}</section>` : ""}
      <section class="wide"><h5>💊 제약바이오 뉴스 <small>${esc(B.newsDate)}</small></h5>${li(B.news, (t) => `<li>${esc(t)}</li>`)}</section>
    </div>
    <div class="brief-btns"><button class="pxbtn small" id="bDaily">일일 업무 열기</button>
      <button class="pxbtn small" id="bInbox">결재함 열기</button></div>`;
  m.querySelector(".brief-x").onclick = () => m.classList.add("hidden");
  $("#bDaily").onclick = () => { m.classList.add("hidden"); if (!document.body.classList.contains("daily-open")) toggleDaily(); };
  $("#bInbox").onclick = () => { m.classList.add("hidden"); openInbox(); };
}

// ---------------------------------------------------------------- 출입문
function drawDoors(lab) {
  for (const [a, b] of S.entrances || []) {
    const d = document.createElement("div");
    d.className = "door"; d.dataset.x = (a + b) / 2;
    d.style.left = U(a); d.style.top = U(GH - 4); d.style.width = U(b - a); d.style.height = U(4);
    d.innerHTML = `<i class="leaf l"></i><i class="leaf r"></i>`;
    lab.appendChild(d);
  }
}
function openDoor(cx, ms) {   // 가장 가까운 문을 걷는 동안 열어 둠
  const ds = [...document.querySelectorAll(".door")];
  if (!ds.length) return;
  const d = ds.reduce((m, x) => Math.abs(x.dataset.x - cx) < Math.abs(m.dataset.x - cx) ? x : m);
  d.classList.add("open"); clearTimeout(d._t);
  d._t = setTimeout(() => d.classList.remove("open"), ms + 300);
}

// ---------------------------------------------------------------- 엘리베이터 · 옥상 정원 (발령층)
let ELEV_UNTIL = 0;   // 엘리베이터 문을 열어 둘 시각 (걷는 도중 화면을 다시 그려도 열린 채로)
function elevEl(r, to) {   // r = 문 [x, y, w, h], to = 누르면 갈 층. 문틀·층 표시·호출 버튼·미닫이 문·안쪽 칸
  const el = document.createElement("button"), left = ELEV_UNTIL - Date.now();
  el.className = "elev" + (left > 0 ? " open" : "");
  el.style.left = U(r[0]); el.style.top = U(r[1]); el.style.width = U(r[2]); el.style.height = U(r[3]);
  const here = to === "roof" ? "1" : "R", arrow = to === "roof" ? "▲" : "▼";
  el.innerHTML = `<span class="e-frame"></span>
    <span class="e-ind"><b>${arrow}</b><i>${here}</i></span>
    <span class="e-door"><i class="cab"><i class="lamp"></i><i class="mirror"></i><i class="rail"></i><i class="panel"></i></i>
      <i class="leaf l"></i><i class="leaf r"></i></span>
    <span class="e-sill"></span>
    <span class="e-call"><i>${arrow}</i></span>`;
  const n = S.employees.filter((e) => e.roof).length;
  el.title = to === "roof" ? `엘리베이터 — 옥상 정원으로 (발령 ${n}명)` : "엘리베이터 — 1층 사무실로";
  el.onclick = () => goFloor(to);
  if (left > 0) el._t = setTimeout(() => el.classList.remove("open"), left);
  return el;
}
function openElev(ms) {
  ELEV_UNTIL = Math.max(ELEV_UNTIL, Date.now() + ms + 300);
  document.querySelectorAll(".elev").forEach((el) => {
    el.classList.add("open"); clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove("open"), ELEV_UNTIL - Date.now());
  });
}
let RIDING = false;
const AFTER_RIDE = [];
function whenArrived(el, fn) {   // 타고 가는 동안엔 숨겼다가 엘리베이터가 도착하면 걸어 나오게
  if (!RIDING || !el) return fn();
  el.style.visibility = "hidden";
  AFTER_RIDE.push(() => { el.style.visibility = ""; fn(); });
}
// 층 바꾸기 = 실제 엘리베이터처럼: 올라갈 땐 지금 층이 아래로 흘러내리고 위층이 위에서 따라 내려옴(내려갈 땐 반대).
// 지금 층을 그대로 찍어(걷는 사람 자리까지) 덮어 두고, 그 아래에서 새 층을 그린 뒤 둘을 같이 움직인다.
async function goFloor(f) {
  if (f === FLOOR || !S || RIDING) return;
  RIDING = true;
  const o = $("#office"), up = f === "roof";
  const u = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--u")) || 4;
  $("#tag").classList.add("hidden");
  const kids = [...o.children].filter((c) => c.id !== "tag" && c.id !== "floorFade");
  const ims = [...o.querySelectorAll(":scope > img.layer")];
  const ghost = document.createElement("div");
  ghost.className = "ride-ghost " + (up ? "up" : "down");
  for (const c of kids) ghost.appendChild(c.cloneNode(true));
  const live = [...o.querySelectorAll(".emp")], copy = [...ghost.querySelectorAll(".emp")];
  live.forEach((el, i) => { if (!copy[i]) return; const cs = getComputedStyle(el); copy[i].style.transform = cs.transform; copy[i].style.opacity = cs.opacity; });
  const gap = 16 * u;   // 층 사이 콘크리트 두께
  ghost.style.setProperty("--gap", gap + "px");
  const hud = document.createElement("div");
  hud.className = "ride-hud";
  hud.innerHTML = `<b>${up ? "▲" : "▼"}</b><span>${FLOOR === "roof" ? "R" : "1"}</span>`;
  o.classList.add("riding");
  o.append(ghost, hud);
  FLOOR = f; document.body.dataset.floor = f;
  const [b, g] = up ? ["roof_bg", "roof_fg"] : ["bg", "fg"];
  await Promise.race([sleep(1500), Promise.all([[ims[0], b], [ims[1], g]].map(([im, n]) =>
    new Promise((res) => { im.onload = im.onerror = res; im.src = `art/${n}.png?${ART_V}`; })))]);
  drawOffice(); floorBtns();
  const d = (up ? 1 : -1) * (o.clientHeight + gap), opt = { duration: 1100, easing: "cubic-bezier(.62,0,.32,1)", fill: "both" };
  const anims = kids.map((c) => c.animate([{ transform: `translateY(${-d}px)` }, { transform: "translateY(0)" }], opt));
  anims.push(ghost.animate([{ transform: "translateY(0)" }, { transform: `translateY(${d}px)` }], opt));
  setTimeout(() => { hud.querySelector("span").textContent = up ? "R" : "1"; }, 550);
  await Promise.all(anims.map((a) => a.finished.catch(() => {})));
  anims.forEach((a) => a.cancel());
  ghost.remove(); hud.remove(); o.classList.remove("riding");
  RIDING = false;
  openElev(700);   // 도착: 문이 열렸다 닫힘
  AFTER_RIDE.splice(0).forEach((fn) => fn());
}
function floorBtns() {
  document.querySelectorAll("#floors button").forEach((b) => b.classList.toggle("on", b.dataset.f === FLOOR));
  const n = S ? S.employees.filter((e) => e.roof).length : 0;
  $("#roofN").textContent = n ? `${n}명` : "";
}
function roofLights() {   // 난간 위·바비큐 자리 위 전구 줄 (해 질 녘·밤에 켜짐)
  const [hx, , hw] = S.roof.hut, y0 = S.roof.sky + 1;
  const spans = [[2, hx - 2, y0], [hx + hw + 2, GW - 2, y0], [228, GW - 4, 101]];
  let path = "", dots = "";
  for (const [a, b, y] of spans) {
    const seg = Math.max(1, Math.round((b - a) / 30)), w = (b - a) / seg;
    for (let k = 0; k < seg; k++) {
      const x1 = a + k * w;
      path += `M${x1.toFixed(1)} ${y}Q${(x1 + w / 2).toFixed(1)} ${y + 5} ${(x1 + w).toFixed(1)} ${y}`;
      for (let j = 1; j < 5; j++) { const t = j / 5; dots += `<circle cx="${(x1 + w * t).toFixed(1)}" cy="${(y + 10 * t * (1 - t)).toFixed(1)}" r=".85"/>`; }
    }
  }
  return `<svg class="roof-lights" viewBox="0 0 ${GW} ${GH}" preserveAspectRatio="none"><path d="${path}"/>${dots}</svg>`;
}
function drawRoof() {   // 옥상 정원: 발령 직원은 선베드에 누워 쉼 (가끔 뒤척임)
  const box = $("#people"), bub = $("#bubbles"), lab = $("#labels"), R = S.roof;
  box.innerHTML = ""; bub.innerHTML = ""; lab.innerHTML = "";
  box.appendChild(elevEl(R.door, "1"));
  const [hx, , hw] = R.hut, sign = document.createElement("div");
  sign.className = "roof-sign"; sign.textContent = "옥상 정원";
  sign.style.left = U(hx + 5); sign.style.top = U(14); sign.style.width = U(hw - 10); sign.style.height = U(7);
  lab.appendChild(sign);
  lab.insertAdjacentHTML("beforeend", roofLights());
  for (const [, el] of WALK) if (el.dataset.floor === "roof") box.appendChild(el);
  const roofers = S.employees.filter((e) => e.roof);
  for (const e of roofers) {
    const [lx, ly] = R.loungers[e.slot % R.loungers.length], [x, y] = e.pos;
    const n = document.createElement("div");
    n.className = "nameplate roof-tag" + (e.id === selId ? " sel" : ""); n.textContent = e.name;
    n.style.left = U(lx - 3); n.style.top = U(ly + 35); n.style.width = U(24); n.style.height = U(5);
    n.onclick = () => openPanel(e.id, true);
    lab.appendChild(n);
    if (e.unseen || e.pending) {   // 쉬는 중에도 안 읽은 보고는 표시
      const b = document.createElement("div");
      b.className = "bubble"; b.style.backgroundImage = "url(art/bubble_alert.png)";
      b.style.left = U(x + 12); b.style.top = U(y - 13); bub.appendChild(b);
    }
    if (WALK.has(e.id)) continue;
    const d = document.createElement("div");
    d.className = "emp lounging" + (e.id === selId ? " sel" : "");
    d.dataset.id = e.id; d.dataset.floor = "roof";
    d.style.left = U(x); d.style.top = U(y);
    const sp = document.createElement("div");
    sp.className = "sprite"; sp.style.backgroundImage = sprite(e.id);
    sp.style.animationDelay = `${-Math.random() * 4}s, ${-Math.random() * 13}s`;
    d.appendChild(sp);
    d.addEventListener("mouseenter", () => showTag(e, d));
    d.addEventListener("mouseleave", () => $("#tag").classList.add("hidden"));
    d.addEventListener("click", () => openPanel(e.id, true));
    box.appendChild(d);
    if (ROOF_IN.has(e.id)) { ROOF_IN.delete(e.id); whenArrived(d, () => roofWalk(e.id, true)); }
  }
  if (!roofers.length) {
    const m = document.createElement("div");
    m.className = "roof-empty";
    m.innerHTML = `지금은 쉬는 직원이 없어요<small>직원 관리 · 직원 창 '이름표' 탭에서 발령하면 여기로 올라와요</small>`;
    m.style.left = U(22); m.style.top = U(R.lane + 2); m.style.width = U(146); m.style.height = U(18);
    lab.appendChild(m);
  }
  light();
}
function roofWalk(id, enter) {   // 옥상 엘리베이터 ↔ 선베드 (느긋하게)
  const el = WALK.get(id) || document.querySelector(`.emp[data-id="${id}"]`), e = emp(id);
  if (!el || !e) return Promise.resolve();
  const u = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--u")) || 4;
  const [px, py] = e.pos, [dx, dy, dw, dh] = S.roof.door, mx = dx + dw / 2 - 8, top = dy + dh - 23, lane = S.roof.lane;
  let pts = [[mx, top - 4], [mx, top + 2], [mx, lane], [px, lane], [px, py]];
  const ms = total0(pts) / WALK_SPEED * 1000;   // 사무실과 같은 속도
  openElev(ms);
  if (!enter) pts = pts.reverse();
  el.getAnimations().forEach((x) => x.cancel());
  el.classList.remove("lounging"); el.classList.add("walking"); el.dataset.floor = "roof";
  WALK.set(id, el);
  const a = el.animate(pathFrames(pts, px, py, u, enter ? 0 : pts.length - 1), { duration: ms, easing: "linear", fill: "forwards" });
  el._walk = a;
  const done = () => { if (el._walk === a && WALK.get(id) === el) WALK.delete(id); };
  return a.finished.then(() => {
    if (el._walk !== a) return;
    el.classList.remove("walking");
    if (enter) { el.classList.add("lounging"); a.cancel(); }
    done();
  }, done);
}
async function transferEmp(e) {   // 발령: 책상에서 일어나 엘리베이터로 → 옥상 선베드
  if (e.working || (e.queue || []).length) return toast(`${e.name}이(가) 일하는 중이에요 — 끝난 뒤 발령해 주세요`);
  if (S.employees.filter((x) => x.roof).length >= S.roof.loungers.length) return toast("옥상 선베드가 꽉 찼어요 — 먼저 한 명을 복귀시켜 주세요");
  const walking = FLOOR === "1" && onSeat(e) && document.querySelector(`.emp[data-id="${e.id}"]`);
  document.querySelector(`.duty-btn[data-id="${e.id}"]`)?.remove();
  const out = walking ? walk(e.id, false, "elev") : Promise.resolve();
  try { await api("/api/transfer", { id: e.id }); }
  catch (x) { await out; toast("발령 못 함: " + x.message); return refresh(); }
  await out;
  bumpArt();
  ROOF_IN.add(e.id);
  await refresh();
  if (FLOOR !== "roof") await goFloor("roof");
  if (selId === e.id) { tab = "recall"; openPanel(e.id); }
}
async function recallEmp(e, deptId) {   // 복귀: 선베드에서 일어나 엘리베이터로 내려가 책상에 앉음
  const up = FLOOR === "roof" && document.querySelector(`.emp[data-id="${e.id}"]`);
  const out = up ? roofWalk(e.id, false) : Promise.resolve();
  let r;
  try { r = await api("/api/recall", { id: e.id, dept: deptId }); }
  catch (x) { await out; toast("복귀 못 함: " + x.message); return refresh(); }
  await out;
  bumpArt();
  ELEV_ARRIVE.add(e.id);
  await refresh();
  if (FLOOR !== "1") await goFloor("1");
  if (selId === e.id) openPanel(e.id);
  toast(`${e.name} → ${r.dept} 복귀 (바로 출근)`);
}
function tabRecall(e) {
  const home = dept(e.home);
  $("#pBody").innerHTML = `
    <div class="roof-card"><div class="mini sprite" style="background-image:${sprite(e.id)}"></div>
      <div><b>옥상 정원에서 쉬는 중</b><br><span class="note">${esc(e.roof_since || "")} 발령${home ? ` · 원래 ${esc(home.name)}` : ""}</span></div></div>
    <label>돌아갈 부서 <span class="help">빈 책상이 없으면 하나 늘려요</span></label>
    <select id="fRecallDept">${S.departments.map((d) => `<option value="${d.id}" ${d.id === e.home ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select>
    <div class="actions"><button class="pxbtn gold" id="fRecall">복귀시키기</button></div>
    <p class="note">복귀하면 선베드에서 일어나 엘리베이터로 내려가 그 부서 책상에 앉아요(바로 출근). 쉬는 동안에도 직원 카드·업무일지·보고 기록은 그대로예요.</p>`;
  $("#fRecall").onclick = () => { $("#fRecall").disabled = true; recallEmp(e, $("#fRecallDept").value); };
}

// ---------------------------------------------------------------- 시간대 조명
const WINDOWS = [[58, 3, 30, 15], [156, 3, 30, 15], [250, 3, 28, 15], [290, 3, 28, 15]];
// 밤 천장 조명 자리 [가운데 x, y, 너비, 높이]: 부서 방마다 1개(길쭉한 방은 2개), 복도 다운라이트, 사장실·비서실
function ceilPools() {
  const p = [];
  S.departments.forEach((d) => {
    if (!d.zone) return;
    const [x, y, w, h] = d.zone, n = Math.max(1, Math.round(h / 55));
    for (let i = 0; i < n; i++) p.push([x + w / 2, y + h * (i + .5) / n, w * 1.05, h / n * 1.25]);
  });
  if (S.hall) for (let y = 30; y < GH; y += 55) p.push([(S.hall[0] + S.hall[1]) / 2, y, 30, 34]);
  const bx = (S.bossX + GW) / 2;
  p.push([bx, 62, 112, 86], [bx, 150, 112, 96]);
  return p;
}
function light() {
  const h = new Date().getHours() + new Date().getMinutes() / 60;
  const anyone = (seated && seated.size) || S.bossDuty || S.employees.some(onSeat);
  // [창밖 색, 실내 덧칠 색]
  let sky, tint, phase;
  if (h >= 6 && h < 8) { phase = "dawn"; sky = "rgba(255,190,150,.55)"; tint = "rgba(255,214,170,.22)"; }
  else if (h >= 8 && h < 17) { phase = "day"; sky = "rgba(150,210,255,.0)"; tint = "rgba(0,0,0,0)"; }
  else if (h >= 17 && h < 19) { phase = "dusk"; sky = "rgba(255,140,80,.6)"; tint = "rgba(255,160,100,.32)"; }
  // 밤: 누가 있으면 천장 조명이 방 가운데만 따뜻하게 밝힘(ceilPools, 구석은 어둡게), 아무도 없으면 불 꺼진 사무실
  else { phase = "night"; sky = "rgba(15,22,60,.85)"; tint = anyone ? "rgba(30,34,85,.6)" : "rgba(20,25,70,.75)"; }
  const o = $("#office");
  let sk = $("#sky"), li = $("#light"), lg = $("#lampglow");
  if (!sk) { sk = document.createElement("div"); sk.id = "sky"; o.insertBefore(sk, $("#people")); }
  if (!li) { li = document.createElement("div"); li.id = "light"; o.insertBefore(li, $("#labels")); }
  if (!lg) { lg = document.createElement("div"); lg.id = "lampglow"; o.insertBefore(lg, $("#labels")); }   // 스탠드 빛 번짐 (밤 덧칠 위)
  lg.innerHTML = "";
  if (FLOOR === "roof") {   // 옥상: 하늘 띠(기계실 빼고)에 시간대 색, 밤엔 수영장 물빛
    const [hx, , hw] = S.roof.hut, top = S.roof.sky;
    sk.innerHTML = [[0, hx], [hx + hw, GW - hx - hw]].map(([x, w]) => `<i style="left:${U(x)};top:0;width:${U(w)};height:${U(top)};background:${sky}">${phase === "night" ? "<b></b><b></b><b></b>" : ""}</i>`).join("");
    li.style.background = phase === "night" ? "rgba(40,52,118,.58)" : tint;
    li.innerHTML = phase === "night" || phase === "dusk" ? `<i class="lamp pool" style="left:${U(224)};top:${U(28)};width:${U(100)};height:${U(74)}"></i>` : "";
    o.dataset.phase = phase;
    return season();
  }
  sk.innerHTML = WINDOWS.map(([x, y, w, hh]) => `<i style="left:${U(x + 1)};top:${U(y + 1)};width:${U(w - 2)};height:${U(hh - 2)};background:${sky}">${phase === "night" ? "<b></b><b></b><b></b>" : ""}</i>`).join("");
  li.style.background = tint;
  // 야근 스탠드: 저녁·밤엔 '일하는 중'인 직원 책상 스탠드만 켜짐 (자리에만 있으면 꺼진 채) — 멀리서도 누가 일하는지 보이게
  const dark = phase === "night" || phase === "dusk";
  const lit = dark ? S.desks.filter((dk) => S.employees.some((e) => e.dept === dk.dept && e.slot === dk.slot && e.working)) : [];
  const litK = new Set(lit.map((dk) => dk.dept + ":" + dk.slot));
  document.querySelectorAll("#lamps .dlamp").forEach((el) => el.classList.toggle("on", litK.has(el.dataset.k)));
  const glow = lit.map((dk) => `<i class="lamp desk" style="left:${U(dk.x - 11)};top:${U(dk.y - 19)};width:${U(46)};height:${U(34)}"></i>` +
    `<i class="lamp beam" style="left:${U(dk.x)};top:${U(dk.y - 10)};width:${U(24)};height:${U(17)}"></i>`).join("");
  const boss = phase === "night" && S.bossDuty ? [BOSS.char, SEC.char] : [];   // 사장·비서는 출근해 있으면 밤에 자리 불빛
  const pools = phase === "night" && anyone ? ceilPools() : [];
  const pool = (cls) => pools.map(([cx, cy, w, h]) => `<i class="${cls}" style="left:${U(cx - w / 2)};top:${U(cy - h / 2)};width:${U(w)};height:${U(h)}"></i>`).join("");
  li.innerHTML = pool("lamp ceil") + glow + boss.map(([x, y]) => `<i class="lamp" style="left:${U(x - 12)};top:${U(y - 6)};width:${U(40)};height:${U(40)}"></i>`).join("");
  lg.innerHTML = pool("ceil") + lit.map((dk) => `<i style="left:${U(dk.x - 6)};top:${U(dk.y - 15)};width:${U(34)};height:${U(27)}"></i>`).join("");
  o.dataset.phase = phase;
  season();
}
// 계절 장식: 창밖 눈(12~2월)·꽃잎(3~5월)·낙엽(9~11월), 12월엔 사장실 트리 + 벽 위 전구 줄
// 달·그림 크기가 바뀔 때만 다시 만든다 (20초마다 새로 만들면 떨어지던 눈이 처음부터 다시 떨어짐)
function season() {
  const mo = new Date().getMonth() + 1;
  const kind = [12, 1, 2].includes(mo) ? "snow" : mo >= 3 && mo <= 5 ? "petal" : mo >= 9 && mo <= 11 ? "leaf" : "";
  let se = $("#season");
  if (!se) { se = document.createElement("div"); se.id = "season"; }
  const at = FLOOR === "roof" ? $("#labels") : $("#people");   // 옥상은 바깥이라 사람·파라솔 위로, 1층은 창밖에만
  if (se.nextSibling !== at) $("#office").insertBefore(se, at);
  const key = `${kind}-${mo}-${GW}-${GH}-${FLOOR}`;
  if (se.dataset.key === key) return;
  se.dataset.key = key;
  if (FLOOR === "roof") {
    const n = kind === "snow" ? 48 : 16;
    se.innerHTML = kind ? `<div class="sw ${kind} wide" style="left:0;top:0;width:${U(GW)};height:${U(GH)}">${Array.from({ length: n }, (_, i) =>
      `<i style="left:${(i * 37 + 11) % 100}%;animation-delay:-${((i * 1.73) % 14).toFixed(2)}s;animation-duration:${(kind === "snow" ? 9 : 15) + ((i * 0.9) % 5)}s"></i>`).join("")}</div>` : "";
    return;
  }
  const n = kind === "snow" ? 7 : 3;
  const flakes = (x) => Array.from({ length: n }, (_, i) => `<i style="left:${(i * 37 + x * 7) % 96}%;animation-delay:-${((i * 1.37 + x * 0.11) % 4).toFixed(2)}s;animation-duration:${(kind === "snow" ? 3 : 5) + ((i * 0.7 + x * 0.03) % 2.5)}s"></i>`).join("");
  const wins = kind ? WINDOWS.map(([x, y, w, h]) => `<div class="sw ${kind}" style="left:${U(x + 1)};top:${U(y + 1)};width:${U(w - 2)};height:${U(h - 2)}">${flakes(x)}</div>`).join("") : "";
  const xmas = mo === 12
    ? `<div class="deco-tree" style="left:${U(302)};top:${U(67)};width:${U(20)};height:${U(29)}" title="메리 크리스마스">
         <i style="left:${U(8)};top:${U(9)}"></i><i style="left:${U(12)};top:${U(13)}"></i><i style="left:${U(5)};top:${U(17)}"></i><i style="left:${U(14)};top:${U(20)}"></i></div>
       <div class="garland" style="width:${U(GW)}">${Array.from({ length: Math.floor(GW / 9) }, (_, i) => `<i style="left:${U(i * 9 + 4)};top:${U(i % 2 ? 1.1 : 0.6)}"></i>`).join("")}</div>`
    : "";
  se.innerHTML = wins + xmas;
}
async function removeDesk(dk) {
  if (!confirm("이 빈 자리를 없앨까요? (뒤 자리 직원은 한 칸씩 당겨 앉아요)")) return;
  try { await api("/api/desk/remove", { dept: dk.dept, slot: dk.slot }); } catch (x) { return toast(x.message); }
  await refreshArt(); await refresh(); toast("빈 자리를 없앴어요");
}
function showTag(e, el) {
  const t = $("#tag"), o = $("#office").getBoundingClientRect(), r = el.getBoundingClientRect();
  t.innerHTML = e.sec ? `${esc(e.name)}<small>누르면 아침 브리핑</small>` : e.boss ? `${esc(e.name)}<small>누르면 직원 관리가 열려요</small>` : `${esc(e.name)}<small>${esc(e.title)} · ${esc(statusOf(e)[1])}</small>`;
  t.style.left = r.left - o.left + r.width / 2 + "px";
  t.style.top = r.top - o.top - 6 + "px";
  t.classList.remove("hidden");
}
function hop(id, check) {
  const d = document.querySelector(`.emp[data-id="${id}"]`);
  if (!d) return;
  d.classList.remove("hop"); void d.offsetWidth; d.classList.add("hop");
  setTimeout(() => d.classList.remove("hop"), 500);
  if (check) {
    const e = id === "boss" ? { pos: BOSS.char } : id === "secretary" ? { pos: SEC.char } : emp(id), b = document.createElement("div");
    b.className = "bubble"; b.style.backgroundImage = "url(art/bubble_check.png)";
    b.style.left = U(e.pos[0] + 12); b.style.top = U(e.pos[1] - 13);
    $("#bubbles").appendChild(b); setTimeout(() => b.remove(), 1800);
  }
}

// ---------------------------------------------------------------- 사장실
const SEC = { desk: [284, 122], char: [293, 106] };
const BOSS = { char: [266, 34], plate: [223, 5, 22, 10], tray: [251, 43, 15, 12], name: [260, 61, 28, 6] };
function drawBoss(lab, box, bub) {
  const n = S.employees.reduce((a, e) => a + e.unseen + e.pending, 0);
  const [px, py, pw, ph] = BOSS.plate;
  const p = document.createElement("div");
  p.className = "plate boss-plate"; p.textContent = "사장실";
  p.style.left = U(px); p.style.top = U(py); p.style.width = U(pw); p.style.height = U(ph - 1);
  lab.appendChild(p);
  const [nx, ny, nw, nh] = BOSS.name;
  const np = document.createElement("div");
  np.className = "nameplate boss-name"; np.textContent = "대표이사";
  np.style.pointerEvents = "auto"; np.style.cursor = "pointer"; np.title = "직원 관리"; np.onclick = openStaff;
  np.style.left = U(nx); np.style.top = U(ny); np.style.width = U(nw); np.style.height = U(nh - 1);
  lab.appendChild(np);
  // 사장 출근·퇴근 버튼
  const bb = document.createElement("button");
  bb.className = "duty-btn " + (S.bossDuty ? "off" : "on");
  bb.textContent = S.bossDuty ? "퇴근" : "출근"; bb.title = S.bossDuty ? "사장 퇴근" : "사장 출근";
  if (S.bossDuty) { bb.style.left = U(290); bb.style.top = U(61); bb.style.width = U(9); bb.style.height = U(5); }
  else { bb.style.left = U(BOSS.char[0] + 1); bb.style.top = U(26); bb.style.width = U(14); bb.style.height = U(7); }
  bb.dataset.id = "boss";
  onPress(bb, () => S.bossDuty ? clockOut({ id: "boss", name: "사장님" }) : clockIn({ id: "boss", name: "사장님" }));
  if (!WALK.has("boss")) lab.appendChild(bb);
  // 사장·비서 걷는 중이면 같은 그림으로 이어 걷게
  for (const id of ["boss", "secretary"]) if (WALK.has(id)) box.appendChild(WALK.get(id));
  // 사장 캐릭터 (출근했을 때만)
  if (S.bossDuty && !WALK.has("boss")) {
  const d = document.createElement("div");
  d.className = "emp boss"; d.dataset.id = "boss";
  d.style.left = U(BOSS.char[0]); d.style.top = U(BOSS.char[1]);
  d.innerHTML = `<div class="sprite" style="background-image:url(art/char_boss.png)"></div>`;
  d.onclick = () => { hop("boss"); openStaff(); };
  d.onmouseenter = () => showTag({ name: "사장님", title: "대표이사", boss: true }, d);
  d.onmouseleave = () => $("#tag").classList.add("hidden");
  box.appendChild(d);
  }
  if (S.bossDuty && !WALK.has("secretary")) {
  // 비서 (사장과 같이 출근) — 누르면 아침 브리핑
  const s = document.createElement("div");
  s.className = "emp"; s.dataset.id = "secretary";
  s.style.left = U(SEC.char[0]); s.style.top = U(SEC.char[1]);
  s.innerHTML = `<div class="sprite" style="background-image:url(art/char_secretary.png?v=${ART_V})"></div>`;
  s.onclick = () => { hop("secretary"); openBriefing(); };
  s.onmouseenter = () => showTag({ name: "비서", title: "아침 브리핑", boss: true, sec: true }, s);
  s.onmouseleave = () => $("#tag").classList.add("hidden");
  box.appendChild(s);
  }
  // 비서 명패
  const sp = document.createElement("div");
  sp.className = "nameplate"; sp.textContent = "비서";
  sp.style.left = U(SEC.desk[0] + 3); sp.style.top = U(SEC.desk[1] + 8); sp.style.width = U(28); sp.style.height = U(5);
  sp.style.pointerEvents = "auto"; sp.style.cursor = "pointer"; sp.title = "아침 브리핑 보기"; sp.onclick = openBriefing;
  lab.appendChild(sp);
  // 결재 서류함 버튼
  const [tx, ty, tw, th] = BOSS.tray;
  const t = document.createElement("button");
  t.className = "tray" + (n ? " has" : "");
  t.style.left = U(tx); t.style.top = U(ty); t.style.width = U(tw); t.style.height = U(th);
  t.title = "결재함 열기";
  // 서류 더미: 기다리는 결재·보고 개수만큼 쌓임 (14장까지), 높아지면 이름표·숫자도 같이 올라감
  const k = Math.min(n, 14), top = 8 - k * 0.9, lift = Math.min(0, top - 1.5);
  const pile = Array.from({ length: k }, (_, i) =>
    `<i class="paper" style="left:${U(2 + ((i * 37) % 7 - 3) * 0.15)};top:${U(8 - (i + 1) * 0.9)};transform:rotate(${((i * 53) % 5 - 2) * 0.8}deg)"></i>`).join("");
  t.innerHTML = `${pile}<span class="tray-label" style="top:${U(-4.5 + lift)}">서류함</span>${n ? `<b class="count" style="top:${U(-6 + lift)}">${n}</b>` : ""}`;
  t.onclick = openInbox;
  lab.appendChild(t);
  // 비서실 표지 (사장실 | 비서실 사이 벽)
  const rp = document.createElement("div");
  rp.className = "plate room-plate"; rp.textContent = "비서실";
  rp.style.left = U(256); rp.style.top = U(S.split + 5); rp.style.width = U(24); rp.style.height = U(7);
  lab.appendChild(rp);
  // 채용 버튼 (비서실)
  const hb = document.createElement("button");
  hb.className = "hire-btn"; hb.textContent = "＋ 직원 채용";
  hb.style.left = U(250); hb.style.top = U(136); hb.style.width = U(40); hb.style.height = U(9);
  hb.onclick = openHire;
  lab.appendChild(hb);
  // 일일 업무 버튼 (비서실) → 오른쪽 창
  const db = document.createElement("button");
  db.className = "daily-btn"; db.textContent = "📅 일일 업무";
  db.style.left = U(250); db.style.top = U(148); db.style.width = U(40); db.style.height = U(9);
  db.onclick = toggleDaily;
  lab.appendChild(db);
  // 업무 지시 버튼 (사장실) → 비서가 알맞은 직원에게 나눠 줌
  const ob = document.createElement("button");
  ob.className = "order-btn"; ob.innerHTML = "📝 업무 지시";
  ob.title = "말로 시키면 비서가 알맞은 직원에게 맡겨요";
  ob.style.left = U(301); ob.style.top = U(51); ob.style.width = U(21); ob.style.height = U(10);
  ob.onclick = openAssign;
  lab.appendChild(ob);
}

// ---------------------------------------------------------------- 업무 지시 (사장 한마디 → 비서가 직원 골라 시작)
let ASSIGNING = false;
function openAssign() {
  let m = $("#assign");
  if (!m) { m = document.createElement("div"); m.id = "assign"; m.className = "modal hidden"; document.body.appendChild(m); }
  m.onclick = (ev) => { if (ev.target === m && !ASSIGNING) m.classList.add("hidden"); };
  const ex = ["한미약품 자소서 문항 최신화하고, 회사 앱 오류도 점검해 줘", "오늘 제약바이오 뉴스 모아 줘", "채용공고 앱 열어 줘"];
  m.innerHTML = `<div class="sheet assign-sheet">
    <button class="x" title="닫기">✕</button>
    <div class="drop-top"><div class="mini sprite" style="background-image:url(art/char_secretary.png?v=${ART_V})"></div>
      <div><h2>업무 지시</h2><p class="sub">말로 적으면 비서가 맡을 직원을 골라 바로 일을 시작시켜요. 일이 여러 개면 나눠서 맡겨요.</p></div></div>
    <textarea id="aText" rows="4" placeholder="예) 삼성바이오로직스 최신 자소서 문항 모아 줘"></textarea>
    <div class="examples">${ex.map((x) => `<button class="chip-ex">${esc(x)}</button>`).join("")}</div>
    <div class="actions"><button class="pxbtn gold" id="aGo">비서에게 맡기기</button>
      <span class="note">비서 머리: haiku (가장 싼 머리) · 누를 때만 토큰을 써요</span></div>
    <div id="aOut"></div>
    <p class="note">파일이 있어야 하는 일(제출물 zip 같은 것)은 그 직원 책상에 파일을 끌어다 놓아 주세요.</p></div>`;
  m.classList.remove("hidden");
  m.querySelector(".x").onclick = () => m.classList.add("hidden");
  m.querySelectorAll(".chip-ex").forEach((c) => c.onclick = () => { $("#aText").value = c.textContent; $("#aText").focus(); });
  $("#aText").focus();
  $("#aGo").onclick = async () => {
    const text = $("#aText").value.trim();
    if (!text) return toast("무엇을 시킬지 적어 주세요");
    const btn = $("#aGo"); btn.disabled = true; ASSIGNING = true; drawOffice();
    $("#aOut").innerHTML = `<div class="sec-say wait">비서가 읽고 맡을 직원을 고르는 중…</div>`;
    let r;
    try { r = await api("/api/assign", { text }); }
    catch (err) { $("#aOut").innerHTML = `<div class="sec-say bad">${esc(err.message)}</div>`; return; }
    finally { btn.disabled = false; ASSIGNING = false; drawOffice(); }
    await refresh();
    for (const s of r.started) hop(s.id);
    $("#aOut").innerHTML = `<div class="sec-say">${esc(r.say || "")}</div>
      ${r.started.length ? `<ul class="assign-list">${r.started.map((s) => `<li><div class="mini sprite" style="background-image:${sprite(s.id)}"></div>
        <div><b>${esc(s.name)}</b> <span class="st working">${esc(s.status)}</span><small>${esc(s.task)}</small></div></li>`).join("")}</ul>` : ""}
      ${r.opens.length ? `<div class="actions">${r.opens.map((o) => `<button class="pxbtn small green" data-open-app="${o.id}">${esc(o.name)} — ${esc(o.label)}</button>`).join("")}</div>` : ""}
      ${r.errors.length ? `<div class="sec-say bad">${r.errors.map(esc).join("<br>")}</div>` : ""}
      ${r.cost != null ? `<p class="note">비서가 쓴 비용 $${Number(r.cost).toFixed(3)}</p>` : ""}`;
    $("#aOut").querySelectorAll("[data-open-app]").forEach((b) => b.onclick = async () => {
      const win = window.open("", "_blank");
      try {
        const j = await api("/api/open", { id: b.dataset.openApp });
        if (j.opensSelf) { win && win.close(); toast("앱을 켰어요 — 앱이 새 창을 열어요"); }
        else if (win) win.location = j.url; else window.open(j.url, "_blank");
      } catch (err) { win && win.close(); toast("실패: " + err.message); }
    });
    if (r.started.length) $("#aText").value = "";
  };
}
function toggleDaily() {
  const open = !document.body.classList.contains("daily-open");
  document.body.classList.toggle("daily-open", open);
  $("#daily").classList.toggle("hidden", !open);
  if (open) $("#dailyFrame").src = "daily.html?embed=1&t=" + Date.now();
  fit();
}

// ---------------------------------------------------------------- 직원 관리 (사장 클릭)
function money(v) { return v ? `$${Number(v).toFixed(2)}` : "$0"; }
function openStaff() {
  const emps = S.employees, month = new Date().getMonth() + 1;
  const total = emps.reduce((a, e) => a + (e.monthCost || 0), 0);
  const busy = emps.filter((e) => e.working).length;
  const deptOpts = (cur) => S.departments.map((d) => `<option value="${d.id}" ${d.id === cur ? "selected" : ""}>${esc(d.name)}</option>`).join("");
  const row = (e) => {
    const [cls, label] = statusOf(e);
    const kind = e.kind === "card" ? `Claude · ${esc((e.cardInfo || {}).model || "")}` : e.kind === "helper" ? `팀원 · ${esc(emp(e.lead)?.name || "")}이 부름` : "앱";
    const todo = e.pending ? `<span class="chip hot">결재 ${e.pending}</span>` : e.unseen ? `<span class="chip">새 보고 ${e.unseen}</span>` : "";
    return `<tr>
      <td class="who-cell"><div class="mini sprite" style="background-image:${sprite(e.id)}"></div>
        <div><b>${esc(e.name)}</b><br><span class="note">${esc(e.title || "")}</span></div></td>
      <td><span class="st ${cls}">${esc(label)}</span> ${todo}</td>
      <td class="note">${kind}</td>
      <td class="num">${e.monthJobs || 0}회<br><span class="note">${money(e.monthCost)}</span></td>
      <td>${e.roof ? `<span class="note">🌴 옥상 정원${dept(e.home) ? `<br>원래 ${esc(dept(e.home).name)}` : ""}</span>` : `<select data-move="${e.id}">${deptOpts(e.dept)}</select>`}</td>
      <td class="acts"><button class="pxbtn small" data-open="${e.id}">관리</button>
        ${e.roof ? `<button class="pxbtn small gold" data-recall="${e.id}">복귀</button>` : `<button class="pxbtn small" data-transfer="${e.id}" title="책상을 빼고 옥상 정원에서 쉬게 함 (퇴사 아님)">발령</button>`}
        <button class="pxbtn small fire" data-fire="${e.id}">퇴사</button></td></tr>`;
  };
  const groups = S.departments.map((d) => {
    const m = emps.filter((e) => e.dept === d.id);
    return `<tr class="dept-row"><td colspan="6">${esc(d.name)} <span class="note">${m.length}명 · 책상 ${d.desks}</span></td></tr>` +
      (m.length ? m.map(row).join("") : `<tr><td colspan="6" class="note">아직 직원이 없어요</td></tr>`);
  }).join("") + (() => {
    const m = emps.filter((e) => e.roof);
    return `<tr class="dept-row roof"><td colspan="6">🌴 옥상 정원 (발령) <span class="note">${m.length}명 · 선베드 ${S.roof.loungers.length}자리 · 책상 없이 쉬는 직원</span></td></tr>` +
      (m.length ? m.map(row).join("") : `<tr><td colspan="6" class="note">발령한 직원이 없어요 — 지금 안 쓰는 직원은 '발령'을 누르면 책상을 빼고 옥상에서 쉬어요</td></tr>`);
  })();
  $("#staffBody").innerHTML = `
    <div class="staff-sum">
      <div><b>${emps.length}</b>명</div><div>일하는 중 <b>${busy}</b></div>
      <div>${month}월 Claude 사용 <b>${money(total)}</b></div>
      <button class="pxbtn gold" id="staffHire">＋ 직원 채용</button></div>
    <table class="staff"><thead><tr><th>직원</th><th>상태</th><th>머리</th><th>${month}월 일</th><th>부서</th><th></th></tr></thead>
      <tbody>${groups}</tbody></table>
    <p class="note">비용은 '일 시키기'·수리로 Claude를 부른 기록을 더한 값이에요(뉴스·앱 직원은 각 앱 안에서 쓰는 비용이라 빠져요). 화면을 보는 데는 토큰이 들지 않아요.</p>`;
  $("#staffBody").querySelectorAll("[data-open]").forEach((b) => b.onclick = async () => {
    $("#staff").classList.add("hidden");
    const e = emp(b.dataset.open);
    if (!!e.roof !== (FLOOR === "roof")) await goFloor(e.roof ? "roof" : "1");   // 그 직원이 있는 층으로
    openPanel(e.id, true);
  });
  $("#staffBody").querySelectorAll("[data-transfer]").forEach((b) => b.onclick = () => { $("#staff").classList.add("hidden"); transferEmp(emp(b.dataset.transfer)); });
  $("#staffBody").querySelectorAll("[data-recall]").forEach((b) => b.onclick = () => { $("#staff").classList.add("hidden"); const e = emp(b.dataset.recall); recallEmp(e, e.home); });
  $("#staffBody").querySelectorAll("[data-fire]").forEach((b) => b.onclick = async () => {
    const e = emp(b.dataset.fire);
    const what = e.kind === "card"
      ? "책상과 명부에서 빠지고, 더 이상 일을 시킬 수 없어요.\n업무일지 노트는 그대로 남고, 직원 카드는 ai-office\\data\\retired 폴더에 보관돼요(되살릴 수 있음)."
      : "사무실 책상에서만 빠져요. 앱 자체는 지워지지 않고 따로 계속 쓸 수 있어요.";
    if (!confirm(`${e.name} — 퇴사시킬까요?\n\n${what}`)) return;
    try {
      const r = await api("/api/fire", { id: e.id });
      await refreshArt(); await refresh(); toast(`${r.name} 퇴사 처리했어요`); openStaff();
    } catch (err) { toast("퇴사 못 함: " + err.message); }
  });
  $("#staffBody").querySelectorAll("[data-move]").forEach((sel) => sel.onchange = async () => {
    const e = emp(sel.dataset.move);
    try {
      await api("/api/profile", { id: e.id, name: e.name, title: e.title || "", dept: sel.value });
      await refreshArt(); await refresh(); toast(`${e.name} → ${S.departments.find((d) => d.id === sel.value).name}`); openStaff();
    } catch (err) { toast("실패: " + err.message); }
  });
  $("#staffHire").onclick = () => { $("#staff").classList.add("hidden"); openHire(); };
  $("#staff").classList.remove("hidden");
}
// ---------------------------------------------------------------- 옆 창 공통
function showPanel() {
  document.body.classList.add("panel-open"); fit();
  $("#panel").classList.remove("hidden");
  $("#tag").classList.add("hidden");
}
function closePanel() {
  selId = null; selDept = null;
  document.body.classList.remove("panel-open"); fit();
  $("#panel").classList.add("hidden");
  drawOffice();
}

// ---------------------------------------------------------------- 부서 창
function openDept(id) {
  selDept = id; selId = null;
  const d = dept(id);
  showPanel(); drawOffice();
  $("#pFace").style.backgroundImage = "none";
  $("#pFace").className = "face dept-face";
  $("#pFace").textContent = d.name.slice(0, 1);
  $("#pName").textContent = d.name;
  const members = S.employees.filter((e) => e.dept === id);
  const free = S.desks.filter((k) => k.dept === id && !k.used).length;
  $("#pTitle").textContent = `직원 ${members.length}명 · 빈 책상 ${free}개`;
  $("#pKind").innerHTML = "";
  $("#pTabs").innerHTML = "";
  $("#pBody").innerHTML = `
    <div class="roster">${members.map((e) => {
      const [k, label] = statusOf(e);
      return `<button class="member" data-id="${e.id}">
        <div class="mini sprite" style="background-image:${sprite(e.id)}"></div>
        <div class="m-txt"><b>${esc(e.name)}</b><small>${esc(e.title)}</small></div>
        <span class="st ${k}">${esc(label)}</span></button>`;
    }).join("") || `<p class="none">아직 직원이 없어요.</p>`}</div>
    <label>부서 이름</label>
    <div class="row"><input type="text" id="fDept" value="${esc(d.name)}" maxlength="12">
      <button class="pxbtn green small" id="fDeptSave">바꾸기</button></div>`;
  $("#pBody").querySelectorAll(".member").forEach((b) => b.onclick = () => openPanel(b.dataset.id, true));
  $("#fDeptSave").onclick = async () => {
    try { await api("/api/dept", { dept: id, name: $("#fDept").value }); await refresh(); openDept(id); toast("부서 이름을 바꿨어요"); }
    catch (err) { toast("실패: " + err.message); }
  };
}

// ---------------------------------------------------------------- 직원 창
function openPanel(id, doHop) {
  selId = id; selDept = null;
  const e = emp(id);
  showPanel(); drawOffice();
  if (doHop) hop(id);
  $("#pFace").className = "face"; $("#pFace").textContent = "";
  $("#pFace").style.backgroundImage = sprite(id);
  $("#pName").textContent = e.name;
  $("#pTitle").textContent = `${deptName(e)} · ${e.title}`;
  const [k, label] = statusOf(e);
  const chips = [e.kind === "card" ? `<span class="card">카드 직원</span>` : e.kind === "helper" ? `<span class="card">팀원</span>` : `<span class="app">앱 직원</span>`,
                 `<span class="st ${k}">${esc(label)}</span>`];
  $("#pKind").innerHTML = chips.join("");
  const tabs = e.roof ? [["recall", "복귀"], ["id", "사원증"], ["report", "업무 보고"], ["profile", "이름표"]]
             : e.kind === "card" ? [["work", "일 시키기"], ["role", "역할·규칙"], ["report", "업무 보고"], ["id", "사원증"], ["profile", "이름표"]]
             : e.kind === "helper" ? [["id", "사원증"], ["profile", "이름표"]]
             : [["work", "일 시키기"], ["badge", "앱 정보"], ["report", "업무 보고"], ["id", "사원증"], ["profile", "이름표"]];
  if (!tabs.find((t) => t[0] === tab)) tab = tabs[0][0];
  $("#pTabs").innerHTML = tabs.map(([k, v]) => `<button data-t="${k}" class="${k === tab ? "on" : ""}">${v}</button>`).join("");
  $("#pTabs").querySelectorAll("button").forEach((b) => b.onclick = () => { tab = b.dataset.t; openPanel(id); });
  ({ work: tabWork, role: tabRole, badge: tabBadge, report: tabReport, id: tabId, profile: tabProfile, recall: tabRecall })[tab](e);
}

// ---------------------------------------------------------------- 사원증 (보기만, 토큰 0)
function tabId(e) {
  const lead = e.kind === "helper" ? emp(e.lead) : null;
  const brain = e.kind === "card" ? `Claude ${esc(e.cardInfo?.model || "")}` : lead ? `Claude ${esc(lead.cardInfo?.model || "")} (${esc(lead.name)}이 부름)` : "앱 (Claude 안 씀)";
  const acc = e.drop ? e.drop.accept.join(" ") : "";
  let h = 0; for (const c of e.id) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const bars = Array.from({ length: 34 }, (_, i) => { h = (h * 1103515245 + 12345) >>> 0; return `<i style="width:${1 + (h >> 16) % 3}px"></i>`; }).join("");
  const row = (k, v) => v ? `<div class="idc-row"><span>${k}</span><b>${v}</b></div>` : "";
  $("#pBody").innerHTML = `
    <div class="idcard">
      <div class="idc-strap"></div>
      <div class="idc-top"><span>AI 사무실</span><small>STAFF ID</small></div>
      <div class="idc-main">
        <div class="idc-photo sprite" style="background-image:${sprite(e.id)}"></div>
        <div class="idc-who"><b>${esc(e.name)}</b><span>${esc(deptName(e))}</span><small>${esc(e.title || "")}</small></div>
      </div>
      <div class="idc-rows">
        ${row("사번", `<code>${esc(e.id)}</code>`)}
        ${row("입사", e.joined ? esc(e.joined) : "창립 멤버")}
        ${e.roof ? row("발령", `옥상 정원 · ${esc(e.roof_since || "")}`) : ""}
        ${row("머리", brain)}
        ${lead ? row("팀장", esc(lead.name)) : ""}
        ${e.kind !== "helper" ? row(`${new Date().getMonth() + 1}월 일`, `${e.monthJobs || 0}회 · ${money(e.monthCost)}`) : ""}
        ${e.kind === "card" ? row("교육", `${e.trained || 0}회`) : ""}
        ${row("받는 파일", acc ? `${esc(acc)} <small>책상에 끌어다 놓기</small>` : "안 받음")}
        <div class="idc-row"><span>출입 구역</span><b>${(e.access || []).map((x) => `<em>${esc(x)}</em>`).join("")}</b></div>
      </div>
      <div class="idc-bar">${bars}</div>
    </div>
    <p class="note">사원증은 보기만 하는 곳이에요(토큰 0). 이름·부서는 '이름표' 탭에서 바꿔요.${e.kind === "helper" ? " 팀원은 사장님이 직접 일을 시키지 않고, 팀장이 일할 때 같이 일해요." : ""}</p>`;
}

function tabWork(e) {
  const B = $("#pBody");
  if (e.working) {
    B.innerHTML = `<div class="busy"><div class="mini sprite typing-big" style="background-image:${sprite(e.id)}"></div>
      <div><b>일하는 중이에요</b><br><span class="note">${esc(e.working.started)} 시작</span></div></div>
      <label>맡긴 일</label><div class="quote">${esc(e.working.task)}</div>
      ${(e.queue || []).length ? `<label>다음 차례 (${e.queue.length}건)</label><ol class="queue">${e.queue.map((q) => `<li>${esc(q)}</li>`).join("")}</ol>` : ""}
      <p class="note">끝나면 머리 위에 '!'가 뜨고, 결과는 '업무 보고' 탭과 서류함에 올라와요. 창을 닫아도 계속 일해요.</p>
      ${e.kind === "card" ? `<label>이어서 시킬 일 (지금 일이 끝나면 차례로 해요)</label>
        <textarea id="fTask" rows="3"></textarea>
        <div class="actions"><button class="pxbtn gold" id="fGo">줄 세우기</button></div>` : ""}`;
    const g = $("#fGo"); if (g) g.onclick = () => go(e, $("#fTask").value);
    return;
  }
  if (e.kind === "card") {
    if (!hasCard(e)) {
      B.innerHTML = `<p class="empty-msg"><b>아직 채용 전이에요.</b><br>직원 카드(역할·규칙)를 만든 뒤에 일을 시킬 수 있어요.</p>`;
      return;
    }
    const ex = (e.examples || []).map((x) => `<button class="chip-ex">${esc(x)}</button>`).join("");
    B.innerHTML = `
      <label>무엇을 시킬까요?</label>
      <textarea id="fTask" rows="6" placeholder="예) 한미약품 자소서 문항 최신화해줘"></textarea>
      ${ex ? `<div class="examples">${ex}</div>` : ""}
      <div class="actions"><button class="pxbtn gold" id="fGo">일 시키기</button>
        <span class="note">머리: ${esc(e.cardInfo.model)} · 부를 때만 토큰을 써요</span></div>
      ${dropZoneHtml(e)}
      <p class="note">이 직원은 질문할 수 없으니, 모르는 건 '사장 확인 필요'로 남기고 업무일지에 보고해요.
        옮기기·지우기는 하지 않고 서류함의 결재함에 올려요.</p>`;
    B.querySelectorAll(".chip-ex").forEach((c) => c.onclick = () => { $("#fTask").value = c.textContent; $("#fTask").focus(); });
    $("#fGo").onclick = () => go(e, $("#fTask").value);
    wireDropZone(e);
    return;
  }
  const r = e.run || {};
  const today = new Date().toLocaleDateString("sv-SE");
  const last = e.lastRun ? `<p class="kv">마지막으로 모은 때: <b>${esc(e.lastRun)}</b> ${e.lastRun.startsWith(today) ? `<span class="st done">오늘 완료</span>` : `<span class="st alert">오늘 아직 안 함</span>`}</p>` : "";
  B.innerHTML = last + `<p class="empty-msg">${esc(r.note || "")}</p>
    <div class="actions"><button class="pxbtn gold" id="fGo">${esc(r.label || "출근시키기")}</button></div>${dropZoneHtml(e)}`;
  wireDropZone(e);
  if (r.type !== "url") $("#fGo").onclick = () => go(e, "");
  else $("#fGo").onclick = async () => {
    const win = window.open("", "_blank");          // 클릭 순간에 창을 잡아 둬야 팝업 차단에 안 걸림
    try {
      const j = await api("/api/open", { id: e.id });
      hop(e.id, true);
      if (j.opensSelf) { win && win.close(); toast(`${e.name} 앱을 켰어요 — 앱이 새 창을 열어요`); }
      else if (win) win.location = j.url; else window.open(j.url, "_blank");
    } catch (err) { win && win.close(); toast("실패: " + err.message); }
  };
}
// ---------------------------------------------------------------- 파일 맡기기 (책상이나 이 칸에 끌어다 놓기)
function dropZoneHtml(e) {
  if (!e.drop) return "";
  return `<label>파일로 맡기기 <span class="help">${esc(e.drop.accept.join(" "))}</span></label>
    <div class="dropzone" id="fDrop"><b>여기에 파일을 끌어다 놓거나</b> <button class="pxbtn small" id="fPick">파일 고르기</button>
      <small>${esc(e.drop.hint || "")}</small><input type="file" id="fFile" multiple accept="${esc(e.drop.accept.join(","))}" hidden></div>`;
}
function wireDropZone(e) {
  const z = $("#fDrop"); if (!z) return;
  $("#fPick").onclick = () => $("#fFile").click();
  $("#fFile").onchange = () => { if ($("#fFile").files.length) openDrop(e, [...$("#fFile").files]); };
  z.ondragover = (ev) => { ev.preventDefault(); ev.stopPropagation(); z.classList.add("over"); };
  z.ondragleave = () => z.classList.remove("over");
  z.ondrop = (ev) => { ev.preventDefault(); ev.stopPropagation(); z.classList.remove("over"); endDrag(); if (ev.dataTransfer.files.length) openDrop(e, [...ev.dataTransfer.files]); };
}
const extOf = (n) => (n.match(/\.[^.]+$/) || [""])[0].toLowerCase();
const sizeOf = (b) => b > 1 << 30 ? (b / (1 << 30)).toFixed(1) + " GB" : b > 1 << 20 ? (b / (1 << 20)).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1024)) + " KB";
function openDrop(e, files) {
  const ok = files.filter((f) => e.drop.accept.includes(extOf(f.name))), bad = files.filter((f) => !ok.includes(f));
  if (!ok.length) return toast(`${e.name}은(는) ${e.drop.accept.join(" ")} 파일만 받아요`);
  let m = $("#drop");
  if (!m) { m = document.createElement("div"); m.id = "drop"; m.className = "modal hidden"; document.body.appendChild(m); }
  m.onclick = (ev) => { if (ev.target === m) m.classList.add("hidden"); };
  m.innerHTML = `<div class="sheet drop-sheet">
    <button class="x" title="닫기">✕</button>
    <div class="drop-top"><div class="mini sprite" style="background-image:${sprite(e.id)}"></div>
      <div><h2>${esc(e.name)}에게 파일 맡기기</h2><p class="sub">${esc(e.drop.hint || "")}</p></div></div>
    <ul class="drop-files">${ok.map((f) => `<li><span>📄 ${esc(f.name)}</span><em>${sizeOf(f.size)}</em></li>`).join("")}
      ${bad.map((f) => `<li class="bad"><span>✕ ${esc(f.name)}</span><em>안 받는 형식이라 빼요</em></li>`).join("")}</ul>
    <label class="drop-l">메모 <span class="help">${esc(e.drop.ask || "")}</span></label>
    <textarea id="dMemo" rows="3"></textarea>
    <div class="actions"><button class="pxbtn gold" id="dGo">맡기기</button><button class="pxbtn" id="dNo">취소</button>
      <span class="note" id="dProg"></span></div>
    ${e.kind === "card" ? `<p class="note">${esc(e.cardInfo?.model || "")} 머리로 일해요. 파일은 ai-office\\data\\drops 폴더에 두고, 직원은 그 폴더만 더 볼 수 있어요.</p>` : ""}</div>`;
  m.classList.remove("hidden");
  m.querySelector(".x").onclick = $("#dNo").onclick = () => m.classList.add("hidden");
  $("#dMemo").focus();
  $("#dGo").onclick = async () => {
    const btn = $("#dGo"); btn.disabled = true; $("#dNo").disabled = true;
    const batch = new Date().toISOString().replace(/\D/g, "").slice(2, 14) + "-" + Math.random().toString(36).slice(2, 6);
    try {
      for (let i = 0; i < ok.length; i++) {
        $("#dProg").textContent = `올리는 중 ${i + 1}/${ok.length} — ${ok[i].name}`;
        const r = await fetch(`/api/drop?id=${encodeURIComponent(e.id)}&batch=${batch}&name=${encodeURIComponent(ok[i].name)}`, { method: "POST", body: ok[i] });
        const j = await r.json().catch(() => ({ error: "올리기 실패 (" + r.status + ")" }));
        if (!r.ok || j.error) throw new Error(j.error || r.status);
      }
      $("#dProg").textContent = "일 맡기는 중…";
      const r = await api("/api/drop/go", { id: e.id, batch, memo: $("#dMemo").value });
      m.classList.add("hidden");
      toast(r.job && r.job.status === "순서 기다림" ? `${e.name}에게 줄 세웠어요 — 앞 일이 끝나면 이어서 해요` : `${e.name}에게 파일 ${ok.length}개를 맡겼어요`);
      await refresh(); hop(e.id); if (selId === e.id) openPanel(e.id);
    } catch (err) { btn.disabled = false; $("#dNo").disabled = false; $("#dProg").textContent = ""; toast("실패: " + err.message); }
  };
}
// 사무실 위로 파일을 끌고 오면 파일 받는 책상에 표시, 그 책상에 놓으면 맡기기 창
const DROP_BOX = (e) => [e.deskXY[0] - 2, e.deskXY[1] - 22, 38, 40];
function deskAt(ev) {
  const o = $("#office").getBoundingClientRect(), u = o.width / GW;
  const gx = (ev.clientX - o.left) / u, gy = (ev.clientY - o.top) / u;
  if (FLOOR !== "1") return null;
  return S.employees.find((e) => { if (!e.drop || !hasCard(e) || e.roof) return false; const [x, y, w, h] = DROP_BOX(e); return gx >= x && gx < x + w && gy >= y && gy < y + h; });
}
function startDrag() {
  if (document.body.classList.contains("dragging") || !S) return;
  document.body.classList.add("dragging");
  const lab = $("#labels");
  for (const e of S.employees) if (e.drop && hasCard(e) && !e.roof && FLOOR === "1") {
    const [x, y, w, h] = DROP_BOX(e), d = document.createElement("div");
    d.className = "drop-hi"; d.dataset.id = e.id;
    d.style.left = U(x); d.style.top = U(y); d.style.width = U(w); d.style.height = U(h);
    d.innerHTML = `<span>${esc(e.drop.accept.slice(0, 3).join(" "))}${e.drop.accept.length > 3 ? " …" : ""}</span>`;
    lab.appendChild(d);
  }
}
function endDrag() { document.body.classList.remove("dragging"); document.querySelectorAll(".drop-hi").forEach((d) => d.remove()); }
const hasFiles = (ev) => [...(ev.dataTransfer?.types || [])].includes("Files");
window.addEventListener("dragover", (ev) => { if (hasFiles(ev)) ev.preventDefault(); });   // 아무 데나 놓아도 브라우저가 파일을 열지 않게
window.addEventListener("drop", (ev) => { if (hasFiles(ev)) { ev.preventDefault(); endDrag(); } });
window.addEventListener("dragenter", (ev) => { if (hasFiles(ev)) startDrag(); });
window.addEventListener("dragleave", (ev) => {   // 창 밖으로 끌고 나가면 표시 지움
  if (ev.clientX <= 0 || ev.clientY <= 0 || ev.clientX >= innerWidth || ev.clientY >= innerHeight) endDrag();
});
$("#office").addEventListener("dragover", (ev) => {
  if (!hasFiles(ev)) return;
  ev.preventDefault();
  const t = deskAt(ev);
  ev.dataTransfer.dropEffect = t ? "copy" : "none";
  document.querySelectorAll(".drop-hi").forEach((d) => d.classList.toggle("on", !!t && d.dataset.id === t.id));
});
$("#office").addEventListener("drop", (ev) => {
  if (!hasFiles(ev)) return;
  ev.preventDefault(); ev.stopPropagation();
  const t = deskAt(ev); endDrag();
  const who = S.employees.filter((e) => e.drop && hasCard(e) && !e.roof).map((e) => e.name).join("·");
  if (!t) return toast(FLOOR !== "1" ? "파일은 1층 사무실 직원 책상에 놓아 주세요" : `파일은 받는 직원 책상에 놓아 주세요 (${who})`);
  openDrop(t, [...ev.dataTransfer.files]);
});

async function go(e, task) {
  try {
    const r = await api("/api/run", { id: e.id, task });
    toast(r.job.status === "순서 기다림" ? `${e.name}에게 줄 세웠어요 — 앞 일이 끝나면 이어서 해요` : `${e.name}에게 일을 맡겼어요`);
    await refresh(); openPanel(e.id);
  } catch (err) { toast("실패: " + err.message); }
}

function tabRole(e) {
  const c = e.cardInfo, B = $("#pBody");
  if (!c?.exists) {
    B.innerHTML = `<p class="empty-msg"><b>아직 채용 전이에요.</b><br>이 자리는 비워 두었어요. 직원 카드(역할·규칙)를 만들면 여기서 바로 고칠 수 있어요.<br><br>
      <span class="note">카드 위치: ${esc(e.card)}</span></p>`;
    return;
  }
  const tools = Object.entries(S.toolLabels).map(([k, v]) =>
    `<label class="${k === "Bash" ? "warn" : ""}"><input type="checkbox" value="${k}" ${c.tools.includes(k) ? "checked" : ""}> ${esc(v)}</label>`).join("");
  const edu = c.body.includes("## 사장님 규칙 (교육)");
  B.innerHTML = `
    <div class="edu-note">🎓 교육 ${e.trained || 0}회 — 보고를 '↩ 다시 시키기'로 돌려보낼 때 남긴 말은 아래 전문 맨 끝
      <b>## 사장님 규칙 (교육)</b>에 한 줄씩 쌓여요.${edu ? " 여기서 고치거나 지울 수 있어요." : " 아직 쌓인 규칙은 없어요."}</div>
    <label>언제 이 직원에게 맡기나 <span class="help">한 줄 소개 — Claude가 이걸 보고 일을 넘겨요</span></label>
    <textarea id="fDesc" rows="4">${esc(c.description)}</textarea>
    <label>머리 <span class="help">haiku 빠름·쌈 / sonnet 보통 / opus 가장 똑똑·비쌈</span></label>
    <select id="fModel">${S.models.map((m) => `<option ${m === c.model ? "selected" : ""}>${m}</option>`).join("")}</select>
    <label>쓸 수 있는 도구 <span class="help">옮기기·지우기 도구가 없어야 결재가 지켜져요</span></label>
    <div class="tools" id="fTools">${tools}</div>
    <label>역할·업무·규칙 전문 <span class="help">직원이 일할 때 그대로 읽는 업무 지침</span></label>
    <textarea id="fBody" class="body">${esc(c.body)}</textarea>
    <div class="actions"><button class="pxbtn green" id="fSave">카드 저장</button>
      <span class="note">마지막 수정 ${esc(c.mtime)} · 저장 때마다 이전 판을 백업해요</span></div>`;
  $("#fSave").onclick = async () => {
    const tools = [...document.querySelectorAll("#fTools input:checked")].map((i) => i.value);
    if (tools.includes("Bash") && !confirm("명령 실행 도구를 주면 이 직원이 결재 없이 파일을 옮기거나 지울 수 있어요. 그래도 줄까요?")) return;
    try {
      await api("/api/card", { id: e.id, description: $("#fDesc").value, model: $("#fModel").value, tools, body: $("#fBody").value });
      await refresh(); hop(e.id, true); toast(`${e.name} 카드를 저장했어요`);
    } catch (err) { toast("저장 실패: " + err.message); }
  };
}

const BADGE_KEYS = ["하는 일", "실행", "결과 위치", "확인법"];
function tabBadge(e) {
  const b = e.badge || {};
  $("#pBody").innerHTML = BADGE_KEYS.map((k) =>
    `<label>${k}</label><textarea rows="2" data-k="${k}">${esc(b[k] || "")}</textarea>`).join("") +
    `<div class="actions"><button class="pxbtn green" id="fSave">앱 정보 저장</button></div>
     <p class="note">앱 직원은 이미 만들어진 프로그램이라 따로 규칙 카드가 필요 없어요. 여기엔 부르는 법과 결과를 보는 곳만 적어 둬요.</p>`;
  $("#fSave").onclick = async () => {
    const badge = {}; document.querySelectorAll("#pBody textarea").forEach((t) => badge[t.dataset.k] = t.value);
    try { await api("/api/profile", { id: e.id, name: e.name, title: e.title, badge }); await refresh(); hop(e.id, true); toast("앱 정보를 저장했어요"); }
    catch (err) { toast("저장 실패: " + err.message); }
  };
}

function tabProfile(e) {
  $("#pBody").innerHTML = `
    <label>이름</label><input type="text" id="fName" value="${esc(e.name)}" maxlength="20">
    <label>맡은 일 (한 줄)</label><input type="text" id="fTitle" value="${esc(e.title)}" maxlength="40">
    ${e.roof ? "" : `<label>부서 <span class="help">바꾸면 그 부서의 빈 책상으로 자리를 옮겨요</span></label>
    <select id="fDeptSel">${S.departments.map((d) => `<option value="${d.id}" ${d.id === e.dept ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select>`}
    <div class="actions"><button class="pxbtn green" id="fSave">이름표 저장</button></div>
    <p class="note">사무실 화면에 보이는 이름만 바뀌어요. 직원 카드의 내부 이름(${esc(e.cardInfo?.name || e.id)})은 그대로예요.</p>
    ${e.roof ? "" : `<div class="transfer-box">
      <label>발령 <span class="help">지금 안 쓰는 직원의 책상만 빼 두기 (퇴사 아님)</span></label>
      <p class="note">옥상 정원 선베드로 보내요. 직원 카드·업무일지·보고 기록은 그대로이고, 쉬는 동안엔 일을 시킬 수 없어요${e.kind === "app" ? "(앱 자체와 예약 실행은 그대로 돌아요)" : ""}. 언제든 '복귀'로 다시 책상에 앉혀요.</p>
      <button class="pxbtn small" id="fTransfer">🌴 옥상 정원으로 발령</button></div>`}`;
  const tb = $("#fTransfer");
  if (tb) tb.onclick = () => { tb.disabled = true; transferEmp(e); };
  $("#fSave").onclick = async () => {
    try {
      await api("/api/profile", { id: e.id, name: $("#fName").value, title: $("#fTitle").value, badge: e.badge, dept: e.roof ? e.dept : $("#fDeptSel").value });
      await refreshArt(); await refresh(); openPanel(e.id); hop(e.id, true); toast("이름표를 바꿨어요");
    } catch (err) { toast("저장 실패: " + err.message); }
  };
}

// ---------------------------------------------------------------- 서류함 (결재함 + 보관함)
// 한 줄 안의 꾸밈: [[노트]] 링크, `코드`, **굵게**, *기울임*, [높음]/[중간]/[낮음] 배지
function obsLink(text) {
  return esc(text).replace(/\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]/g, (m, file, alias) =>
    `<a href="obsidian://open?vault=${encodeURIComponent(S.vaultName)}&file=${encodeURIComponent(file)}">${alias || file}</a>`)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\*)/g, "$1<em>$2</em>")
    .replace(/\[(높음|중간|낮음)\]/g, (m, s) => `<span class="sev sev-${{ "높음": "hi", "중간": "mid", "낮음": "lo" }[s]}">${s}</span>`);
}
// 마크다운 보고서 → 문서 모양 HTML (제목 크기 구분·굵게·목록·표)
function md(src) {
  const lines = String(src || "").replace(/\r/g, "").split("\n");
  let html = "", para = [];
  const list = [];
  const flush = () => { if (para.length) { html += `<p>${para.map(obsLink).join("<br>")}</p>`; para = []; } };
  const close = (to = 0) => { while (list.length > to) html += `</${list.pop().t}>`; };
  const isRow = (s) => /^\s*\|.*\|\s*$/.test(s);
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    let m;
    if (!raw.trim()) { flush(); close(); continue; }
    if ((m = raw.match(/^\s*(#{1,6})\s+(.*?)\s*#*\s*$/))) {
      flush(); close();
      const lv = m[1].length <= 2 ? 1 : m[1].length === 3 ? 2 : 3;
      html += `<div class="md-h${lv}">${obsLink(m[2])}</div>`; continue;
    }
    if (/^\s*([-*_])\1{2,}\s*$/.test(raw)) { flush(); close(); html += `<hr>`; continue; }
    if (isRow(raw)) {
      flush(); close();
      const rows = []; while (i < lines.length && isRow(lines[i])) rows.push(lines[i++]); i--;
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const body = rows.filter((r) => !/^\s*\|[\s:|-]+\|\s*$/.test(r));
      html += `<table class="md-t"><thead><tr>${cells(body[0]).map((c) => `<th>${obsLink(c)}</th>`).join("")}</tr></thead>
        <tbody>${body.slice(1).map((r) => `<tr>${cells(r).map((c) => `<td>${obsLink(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
      continue;
    }
    if ((m = raw.match(/^(\s*)([-*•]|\d+[.)])\s+(.*)$/))) {
      flush();
      const ind = m[1].replace(/\t/g, "    ").length, t = /\d/.test(m[2]) ? "ol" : "ul";
      while (list.length && list.at(-1).ind > ind) html += `</${list.pop().t}>`;
      if (!list.length || list.at(-1).ind < ind) { html += `<${t}>`; list.push({ t, ind }); }
      else if (list.at(-1).t !== t) { html += `</${list.pop().t}><${t}>`; list.push({ t, ind }); }
      html += `<li>${obsLink(m[3])}</li>`; continue;
    }
    if (list.length && /^\s+\S/.test(raw)) { html = html.replace(/<\/li>$/, `<br>${obsLink(raw.trim())}</li>`); continue; }
    close(); para.push(raw.trim());
  }
  flush(); close();
  return `<div class="md">${html}</div>`;
}
// 보고서 맨 위에 올릴 '결론' 한두 줄: 결론·요약·보고·가장 급한 것 칸 → 없으면 첫 글머리
function leadOf(src) {
  const ls = String(src || "").replace(/\r/g, "").split("\n");
  const clean = (x) => x.replace(/^\s*([-*•]|\d+[.)])\s+/, "").trim();
  const body = (from) => { const out = []; for (let i = from; i < ls.length && !/^\s*#{1,6}\s/.test(ls[i]); i++) if (ls[i].trim()) out.push(clean(ls[i])); return out; };
  const h = ls.findIndex((x) => /^\s*#{1,6}\s*(결론|요약|한 줄 요약|보고|가장 급한)/.test(x));
  const pick = h >= 0 ? body(h + 1) : ls.filter((x) => x.trim() && !/^\s*#{1,6}\s/.test(x)).map(clean);
  return pick.filter((x) => !/^고치기 전 원본|^\(고친 파일|^업무일지/.test(x)).slice(0, 2);
}
// 결재 종류별 '승인하면 / 반려하면' 쉬운 설명
function decideText(a) {
  const keep = "아무것도 바뀌지 않아요. 이 결재는 닫히고 기록만 남아요.";
  if (!a) return { ok: "실제로 바뀌는 건 없어요. '알겠다'는 기록만 남아요.", no: keep };
  return ({
    fix: { ok: "수리 담당이 이 코드를 고쳐요. 토큰이 조금 들어요(한 건 보통 $0.03~0.3). 고치기 전 파일은 자동 백업되고, 끝나면 무엇을 고쳤는지 보고가 와요.",
           no: "코드는 그대로예요. 이 결재는 닫혀요." },
    "옮기기": { ok: "지금 바로 이 파일을 그 폴더로 옮겨요. 폴더가 없으면 만들어요.", no: "파일은 지금 자리에 그대로 있어요." },
    "이름 바꾸기": { ok: "지금 바로 이름을 바꿔요. 이 노트를 가리키던 [[링크]]는 자동으로 안 고쳐져요.", no: "이름은 그대로예요." },
    "지우기": { ok: "볼트에서 빼서 볼트 밖 보관함(vault-backup)으로 옮겨요. 진짜 삭제가 아니라 되살릴 수 있어요.", no: "파일은 그대로 있어요." },
    "새 폴더": { ok: "지금 바로 이 폴더를 만들어요.", no: "폴더를 만들지 않아요." },
  })[a.kind] || { ok: "", no: keep };
}
// 마크다운 기호를 떼고 한 줄로 짧게
function plain(x, n) {
  const t = String(x || "").replace(/\*\*|`/g, "").replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (m, a, b) => b || a)
    .replace(/^[\s\-•]+/, "").trim();
  return t.length > n ? t.slice(0, n - 1) + "…" : t;
}
// 보고 한 건의 핵심 1~2줄 (마크다운 머리·빈 줄 빼고)
function gistLines(it) {
  const f = it.fields || {}, src = it.job ? (f["결과"] || [""])[0] : (f["한 일"] || [""]).join("\n");
  return leadOf(src);
}
const hhmm = (it) => (it.when || "").slice(11, 16) || (it.when || "").slice(5, 10).replace("-", "/");
function pendHtml(id, it) {
  const ICON = { "옮기기": "📁", "이름 바꾸기": "✏️", "지우기": "🗑️", "새 폴더": "📂" };
  return it.pending.map((p, i) => {
    const a = (it.actions || [])[i];
    const c = a ? decideText(a) : it.fix ? decideText({ kind: "fix" }) : decideText(null);
    let what;
    if (a) {
      what = `<div class="pend-title">${ICON[a.kind]} ${esc(a.kind)} <code>${esc(a.src)}</code>${a.count != null ? ` <b class="count">${a.count}개</b>` : ""}${a.dst ? ` → <code>${esc(a.dst)}</code>` : ""}</div>
        ${a.why ? `<div class="pend-why">${esc(a.why)}</div>` : ""}`;
    } else {
      const [head, ...rest] = p.split(" — ");
      const parts = rest.join(" — ").split(" / ").filter((x) => x.trim());
      what = `<div class="pend-title">${it.fix ? "🔧" : "📝"} ${obsLink(head)}</div>
        ${parts.map((x) => { const m = x.match(/^([^:：]{1,8})[:：]\s*(.*)$/);
          return m ? `<div class="pend-why"><b>${esc(m[1])}</b> ${obsLink(m[2])}</div>` : `<div class="pend-why">${obsLink(x)}</div>`; }).join("")}`;
    }
    const act = a ? esc(a.kind) : it.fix ? "fix" : "";
    const who = emp(id);
    return `<div class="dec">
      <div class="dec-who"><div class="mini sprite" style="background-image:${sprite(id)}"></div><b>${esc(who ? who.name : id)}</b><span>${esc(plain(it.title.replace(/^\S+( \S+)? · /, ""), 50))}</span></div>
      ${what}
      <div class="dec-if"><span class="ok">승인</span>${c.ok}</div>
      <div class="dec-if"><span class="no">반려</span>${c.no}</div>
      <div class="dec-btns">
        <button class="pxbtn small green" data-d="ok" data-id="${id}" data-key="${esc(it.key)}" data-item="${esc(p)}" data-act="${act}">승인</button>
        <button class="pxbtn small red" data-d="no" data-id="${id}" data-key="${esc(it.key)}" data-item="${esc(p)}" data-act="${act}">반려</button></div></div>`;
  }).join("");
}
function rowHtml(id, it, showWho) {
  const f = it.fields || {}, list = (k) => (f[k] || []).filter((x) => x && !/^\s*없음(\W|$)/.test(x));
  const ok = !it.job || it.status === "완료";
  const title = plain(it.title.replace(/^\S+( \S+)?( \(시각 미기록\))? · (지시 · )?/, ""), 80);
  const lines = gistLines(it), chk = list("사장 확인 필요");
  const who = emp(id);
  const body = it.job
    ? `<div class="doc-meta"><span>지시</span>${esc(list("지시")[0] || "")}</div>${md(list("결과")[0] || "")}`
    : ["한 일", "다음에 볼 곳"].map((k) => list(k).length ? `<div class="md-h2">${k}</div><ul>${list(k).map((x) => `<li>${obsLink(x)}</li>`).join("")}</ul>` : "").join("");
  return `<article class="rep ${it.seen ? "read" : "unread"}">
    <div class="rep-head">
      ${showWho ? `<div class="mini sprite" style="background-image:${sprite(id)}"></div><b class="rep-who">${esc(who ? who.name : id)}</b>` : ""}
      <span class="rep-time">${esc(hhmm(it))}</span>
      <span class="rep-sp"></span>
      <span class="rep-st ${ok ? "ok" : "bad"}">${ok ? "완료" : esc(it.status || "실패")}</span>
      ${it.cost != null ? `<span class="rep-cost">$${Number(it.cost).toFixed(2)}</span>` : ""}
      ${who && who.kind === "card" ? `<button class="pxbtn small redo" data-redo="${id}" title="무엇이 아쉬웠는지 적으면 같은 직원이 다시 해요">↩ 다시 시키기</button>` : ""}
      ${it.seen ? `<span class="rep-read">확인함</span>` : `<button class="pxbtn small" data-seen="${id}" data-key="${esc(it.key)}">확인</button>`}
    </div>
    ${who && who.kind === "card" ? `<div class="redo-form hidden">
      <label>무엇이 아쉬웠나요? <span class="help">이 말을 붙여 ${esc(who.name)}이(가) 같은 일을 다시 해요</span></label>
      <textarea rows="3" placeholder="예) 결론이 너무 길어요. 세 줄로 줄이고, 회사 이름은 공식 이름으로 써 주세요."></textarea>
      <label class="inline"><input type="checkbox" checked> 앞으로도 지킬 규칙으로 직원 카드에 남기기 (교육)</label>
      <div class="actions"><button class="pxbtn small gold" data-redo-go="${id}" data-key="${esc(it.key)}">다시 맡기기</button>
        <button class="pxbtn small" data-redo-x>취소</button></div></div>` : ""}
    <h5 class="rep-title">${esc(title)}</h5>
    ${lines.length ? `<div class="rep-lead"><span class="lead-tag">결론</span><div>${lines.map((x) => `<p>${obsLink(x)}</p>`).join("")}</div></div>` : ""}
    ${chk.length ? `<div class="rep-chk"><b>사장 확인 필요</b><ul>${chk.map((x) => `<li>${obsLink(x)}</li>`).join("")}</ul></div>` : ""}
    ${body.trim() ? `<details class="more"><summary>보고서 전문</summary><div class="doc">${body}</div></details>` : ""}
  </article>`;
}
// 결재함: 위 = 결재 기다림, 아래 = 최근 24시간 보고
function boxHtml(all, showWho) {
  const decs = all.flatMap((b) => b.items.filter((it) => it.pending.length).map((it) => pendHtml(b.id, it))).join("");
  const reps = all.flatMap((b) => b.items.map((it) => ({ id: b.id, it }))).sort((x, y) => (y.it.when || "").localeCompare(x.it.when || ""));
  const unread = reps.filter((r) => !r.it.seen).length;
  return `${decs ? `<h4 class="box-h hot">결재 기다림</h4>${decs}` : ""}
    <h4 class="box-h">최근 24시간 보고 <span>${reps.length}건${unread ? ` · 안 읽음 ${unread}` : ""}</span>
      ${unread ? `<button class="pxbtn small" id="seenAll">모두 확인</button>` : ""}</h4>
    ${reps.length ? reps.map((r) => rowHtml(r.id, r.it, showWho)).join("") : `<p class="none">최근 24시간 동안 올라온 보고가 없어요.</p>`}
    <p class="note box-foot">하루 지난 보고는 여기서 사라져요(결재 기다리는 건은 처리할 때까지 남아요). 원본은 각 직원 업무일지에 있어요.</p>`;
}
async function tabReport(e) {
  const all = await api("/api/inbox");
  $("#pBody").innerHTML = boxHtml(all.filter((b) => b.id === e.id), false);
  wireEntries($("#pBody"), all.filter((b) => b.id === e.id));
}
function wireEntries(root, all) {
  const after = async (id) => { await refresh(); if (!$("#inbox").classList.contains("hidden")) openInbox(); else openPanel(id); };
  root.querySelectorAll("[data-seen]").forEach((b) => b.onclick = async () => {
    await api("/api/seen", { id: b.dataset.seen, key: b.dataset.key }); after(b.dataset.seen);
  });
  const sa = root.querySelector("#seenAll");
  if (sa && all) sa.onclick = async () => {
    for (const b of all) for (const it of b.items) if (!it.seen) await api("/api/seen", { id: b.id, key: it.key });
    after(all[0] && all[0].id);
  };
  // 다시 시키기 (직원 교육): 보고 아래에 이유 적는 칸을 펼침 → 같은 직원이 다시 함 (+ 카드에 규칙으로)
  root.querySelectorAll("[data-redo]").forEach((b) => b.onclick = () => {
    const f = b.closest(".rep").querySelector(".redo-form");
    f.classList.toggle("hidden"); if (!f.classList.contains("hidden")) f.querySelector("textarea").focus();
  });
  root.querySelectorAll("[data-redo-x]").forEach((b) => b.onclick = () => b.closest(".redo-form").classList.add("hidden"));
  root.querySelectorAll("[data-redo-go]").forEach((b) => b.onclick = async () => {
    const f = b.closest(".redo-form"), reason = f.querySelector("textarea").value.trim(), keep = f.querySelector("input").checked;
    if (!reason) return toast("무엇이 아쉬웠는지 적어 주세요");
    b.disabled = true;
    try {
      const r = await api("/api/redo", { id: b.dataset.redoGo, key: b.dataset.key, reason, keep });
      const who = emp(b.dataset.redoGo);
      toast(`${who ? who.name : ""}에게 다시 맡겼어요` + (r.ruled ? " — 규칙으로도 남겼어요" : "") + (r.job.status === "순서 기다림" ? " (앞 일 끝나면 시작)" : ""));
      hop(b.dataset.redoGo); after(b.dataset.redoGo);
    } catch (err) { b.disabled = false; toast("실패: " + err.message); }
  });
  root.querySelectorAll("[data-d]").forEach((b) => b.onclick = async () => {
    const ok = b.dataset.d === "ok";
    const act = b.dataset.act;
    const c = decideText(act === "fix" ? { kind: "fix" } : act ? { kind: act } : null);
    const what = (ok ? c.ok : c.no).replace(/<[^>]+>/g, "");
    if (!confirm(`이 결재를 ${ok ? "승인" : "반려"}할까요?\n\n${b.dataset.item}\n\n${what}`)) return;
    try {
      const r = await api("/api/decide", { id: b.dataset.id, key: b.dataset.key, item: b.dataset.item, verdict: b.dataset.d });
      toast(ok ? `승인 — ${r.msg}` : "반려했어요"); after(b.dataset.id);
    } catch (err) { toast("실패: " + err.message); }
  });
}
async function openInbox() {
  const all = await api("/api/inbox");
  $("#inboxList").innerHTML = boxHtml(all, true);
  wireEntries($("#inboxList"), all);
  $("#inbox").classList.remove("hidden");
}

// ---------------------------------------------------------------- 시작
async function refreshArt() {   // 부서 이동 뒤 책상(모니터 켜짐) 다시 그리기
  try { await fetch("/api/redraw", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); } catch (_) {}
  bumpArt();
}
function bumpArt() {   // 서버가 그림을 새로 그린 뒤: 새 그림만 다시 불러옴
  const t = ART_V = Date.now();
  document.querySelectorAll("img.layer").forEach((im) => im.src = im.src.split("?")[0] + "?" + t);
}
async function refresh() {
  S = await api("/api/state");
  if (S.W !== GW || S.H !== GH) { GW = S.W; GH = S.H; fit(); }
  drawOffice(); floorBtns();
  const now = new Set(S.employees.filter((e) => e.working && e.kind !== "helper").map((e) => e.id));   // 팀원은 팀장 보고로 알림
  for (const id of wasWorking) if (!now.has(id)) {
    hop(id, true); toast(`${emp(id).name}이(가) 일을 마쳤어요 — 서류함에서 확인하세요`);
    if (selId === id) openPanel(id);
  }
  wasWorking = now;
}
function tick() {
  if (S) light();
  const d = new Date();
  $("#clock").textContent = d.toLocaleDateString("ko-KR", { month: "long", day: "numeric", weekday: "short" }) + " " +
    d.toTimeString().slice(0, 5);
}
$("#panelClose").onclick = closePanel;
document.querySelectorAll("#floors button").forEach((b) => b.onclick = () => goFloor(b.dataset.f));
$("#inboxClose").onclick = () => $("#inbox").classList.add("hidden");
$("#staffClose").onclick = () => $("#staff").classList.add("hidden");
$("#staff").onclick = (ev) => { if (ev.target.id === "staff") $("#staff").classList.add("hidden"); };
$("#inbox").onclick = (ev) => { if (ev.target.id === "inbox") $("#inbox").classList.add("hidden"); };
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { $("#brief")?.classList.add("hidden"); $("#drop")?.classList.add("hidden"); if (!ASSIGNING) $("#assign")?.classList.add("hidden"); $("#inbox").classList.add("hidden"); $("#staff").classList.add("hidden"); $("#hire").classList.add("hidden"); closePanel(); } });
fit(); tick(); setInterval(tick, 20000);
refresh();
// 누가 일하는 중이면 3초마다, 아니면 1분마다 상태 확인 (편집 중엔 화면을 다시 그리지 않음)
(function poll() {
  const busy = wasWorking.size > 0;
  setTimeout(async () => {
    const editing = document.activeElement && ["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement.tagName);
    if ($("#inbox").classList.contains("hidden") && !editing) { try { await refresh(); } catch (_) {} }
    poll();
  }, busy ? 3000 : 60000);
})();

// ---------------------------------------------------------------- 채용 창
const HAIR = ["#2b2230", "#6b3e22", "#a86c3f", "#d9a441", "#8a8f99", "#b8463a"];
const TOPS = ["#3f6fc4", "#5aa07a", "#9aa0a8", "#2e3140", "#e8d6b0", "#c95b5b", "#8a63c9", "#f4f6f8"];
const TIES = ["#ffffff", "#d0342c", "#2e3140", "#d9a441", "#5b8dd6"];
const CH_BASE = ["....oooooooo....", "...ohhhhhhhho...", "..ohHHhhhhhhho..", "..ohhhhhhhhhho..", "..ohssssssssho..",
  "..ossssssssssoo.", ".oSssessssessSo.", ".oSssessssessSo.", "..osrssmmssrso..", "..oSssssssssSo..", "...oSSSSSSSSo...",
  "..occcwttwccco..", ".occccwttwcccco.", ".occccCttCcccco.", ".occccCttCcccco.", ".occcccCCccccco.", ".osccccccccccso.",
  "..occcccccccco..", "...opppoopppo...", "...opppoopppo...", "...opppoopppo...", "...obbboobbbo...", "....ooo..ooo...."]
  .map((r) => r.replace("soo.", "so..").replace("O", "o"));
const look = { hair: HAIR[1], top: TOPS[0], tie: TIES[0], extras: [], plaid: false };
function shadeJS(hex, f) {
  const n = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
    .map((v) => Math.max(0, Math.min(255, Math.round(f < 1 ? v * f : v + (255 - v) * (f - 1)))));
  return "#" + n.map((v) => v.toString(16).padStart(2, "0")).join("");
}
function drawPreview() {
  const g = CH_BASE.map((r) => r.split(""));
  const ex = look.extras;
  if (ex.includes("long_hair")) for (let y = 4; y < 13; y++) for (const x of [1, 2, 13, 14]) if (".oSs".includes(g[y][x])) g[y][x] = (x === 1 || x === 14) ? "o" : "h";
  if (ex.includes("glasses")) {
    for (const [l, r] of [[3, 6], [9, 12]]) {
      for (let x = l; x <= r; x++) { g[5][x] = "g"; if (g[8][x] === "s") g[8][x] = "g"; }
      for (const y of [6, 7]) { g[y][l] = "g"; g[y][r] = "g"; for (let x = l + 1; x < r; x++) if (g[y][x] !== "e") g[y][x] = "l"; }
    }
    g[6][7] = "g"; g[6][8] = "g";
  }
  if (ex.includes("sunglasses")) for (const y of [6, 7]) for (let x = 4; x < 12; x++) g[y][x] = "k";
  if (ex.includes("headset")) {
    for (let x = 3; x < 13; x++) if (g[1][x] === "h") g[1][x] = "q";
    for (let y = 5; y < 9; y++) for (const x of [1, 2, 13, 14]) g[y][x] = "Q";
    g[4][2] = "q"; g[4][13] = "q";
  }
  const pal = { o: "#2a2633", s: "#f6c7a1", S: "#dc9c74", e: "#1d1b24", l: "#d7ecf7", r: "#f19c8c", m: "#b5654f", w: "#ffffff",
    b: "#3a3440", h: look.hair, H: shadeJS(look.hair, 1.35), c: look.top, C: shadeJS(look.top, .72), t: look.tie,
    p: "#3b3f55", q: "#c9ced6", Q: "#eef1f5", g: "#2a2633", k: "#111015" };
  const ctx = $("#hPreview").getContext("2d");
  ctx.clearRect(0, 0, 16, 23);
  g.forEach((row, y) => row.forEach((k, x) => {
    if (k === ".") return;
    let c = pal[k];
    if (k === "c" && look.plaid && (x % 3 === 0 || y % 3 === 0)) c = pal.C;
    ctx.fillStyle = c; ctx.fillRect(x, y, 1, 1);
  }));
}
function swatches(el, colors, key) {
  el.innerHTML = colors.map((c) => `<button style="background:${c}" data-c="${c}" class="${look[key] === c ? "on" : ""}"></button>`).join("");
  el.querySelectorAll("button").forEach((b) => b.onclick = () => { look[key] = b.dataset.c; swatches(el, colors, key); drawPreview(); });
}
function openHire() {
  $("#hDept").innerHTML = S.departments.map((d) => `<option value="${d.id}">${esc(d.name)}</option>`).join("") +
    `<option value="__new__">＋ 새 부서 만들기</option>`;
  $("#hDept").onchange = () => $("#hNewDept").classList.toggle("hidden", $("#hDept").value !== "__new__");
  swatches($("#hHair"), HAIR, "hair"); swatches($("#hTop"), TOPS, "top"); swatches($("#hTie"), TIES, "tie");
  $("#hAcc").querySelectorAll("input").forEach((i) => i.onchange = () => {
    look.extras = [...$("#hAcc").querySelectorAll("input:checked")].map((x) => x.value).filter((v) => v !== "plaid");
    look.plaid = $("#hAcc").querySelector('[value="plaid"]').checked; drawPreview();
  });
  drawPreview();
  $("#hire").classList.remove("hidden");
}
$("#hireClose").onclick = () => $("#hire").classList.add("hidden");
$("#hGo").onclick = async () => {
  const body = {
    name: $("#hName").value, title: $("#hTitle").value, dept: $("#hDept").value, newDept: $("#hNewDept").value,
    role: $("#hRole").value, folders: $("#hFolders").value.split("\n"), web: $("#hWeb").checked,
    model: $("#hModel").value, slug: $("#hSlug").value, look: { ...look },
  };
  $("#hGo").disabled = true; $("#hGo").textContent = "채용하는 중…";
  try {
    const r = await api("/api/hire", body);
    $("#hire").classList.add("hidden");
    ["#hName", "#hTitle", "#hRole", "#hFolders", "#hSlug", "#hNewDept"].forEach((s) => $(s).value = "");
    await refreshArt(); await refresh();
    hop(r.id, true); toast(`${body.name.trim()} 입사! 책상을 눌러 일을 시켜 보세요`);
    openPanel(r.id);
  } catch (err) { toast("채용 실패: " + err.message); }
  $("#hGo").disabled = false; $("#hGo").textContent = "채용하기";
};