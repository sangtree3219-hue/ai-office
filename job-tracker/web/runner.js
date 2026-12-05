// '공고 갱신' 버튼과 진행 상황. 앱(app_server.py)으로 열었을 때만 붙는다.
(function () {
  const slot = document.getElementById('refresh-slot') || document.body.appendChild(Object.assign(document.createElement('div'), { style: 'position:fixed;right:18px;top:18px;z-index:50' }));
  const css = document.createElement('style');
  css.textContent = `
  .rf-btn{height:36px;padding:0 16px;border-radius:10px;border:0;background:var(--accent,#4f46e5);color:#fff;font-weight:700;cursor:pointer;display:inline-flex;align-items:center;gap:8px;white-space:nowrap}
  :root[data-theme=dark] .rf-btn{color:#0d0f14}
  .rf-btn:hover{filter:brightness(1.08)} .rf-btn:disabled{cursor:default;filter:none;opacity:.85}
  .rf-spin{width:13px;height:13px;border-radius:50%;border:2px solid currentColor;border-right-color:transparent;animation:rf 0.8s linear infinite;display:none}
  .rf-btn.run .rf-spin{display:inline-block}
  @keyframes rf{to{transform:rotate(360deg)}}
  .rf-pop{position:absolute;right:0;top:46px;width:380px;max-width:86vw;padding:16px;border-radius:14px;background:var(--surface,#fff);color:var(--text,#14171f);border:1px solid var(--line,#e4e7ec);box-shadow:var(--shadow2,0 8px 30px rgba(0,0,0,.15));display:none;z-index:60;font-size:13px;line-height:1.5}
  .rf-pop.open{display:block}
  .rf-pop b{font-size:14px}
  .rf-track{height:6px;border-radius:3px;background:var(--surface2,#eef0f3);margin:10px 0 8px;overflow:hidden}
  .rf-fill{height:100%;border-radius:3px;background:var(--accent,#4f46e5);transition:width .4s}
  .rf-steps{display:flex;gap:3px;margin-bottom:10px}
  .rf-steps i{flex:1;height:3px;border-radius:2px;background:var(--line,#e4e7ec)}
  .rf-steps i.done{background:var(--accent,#4f46e5)} .rf-steps i.now{background:var(--accent,#4f46e5);opacity:.45}
  .rf-log{color:var(--text3,#8a91a1);font-size:12px;overflow-wrap:anywhere}
  .rf-hint{color:var(--text3,#8a91a1);font-size:12px;margin-top:8px;padding-top:8px;border-top:1px solid var(--line,#e4e7ec)}
  .rf-top{position:fixed;left:0;top:0;height:3px;background:var(--accent,#4f46e5);z-index:70;transition:width .4s;width:0}
  .rf-err b{color:var(--red,#dc2626)}`;
  document.head.append(css);

  const btn = document.createElement('button');
  btn.className = 'rf-btn'; btn.type = 'button';
  btn.innerHTML = '<span class="rf-spin"></span><span class="rf-label">공고 갱신</span>';
  const label = btn.querySelector('.rf-label');
  const pop = document.createElement('div'); pop.className = 'rf-pop';
  const top = document.createElement('div'); top.className = 'rf-top';
  slot.append(btn, pop); document.body.append(top);

  let wasRunning = false, running = false, justStarted = false;
  const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));

  function show(s) {
    running = s.running;
    if (s.running) {
      // 단계 안에서의 진행(키워드 30/94종 같은 로그)도 게이지에 반영한다
      let inner = 0;
      const m = (s.tail.join(' ').match(/(키워드|회사) (\d+)\/(\d+)/g) || []).pop();
      if (m) { const [, , a, b] = m.match(/(키워드|회사) (\d+)\/(\d+)/); inner = Math.min(0.95, a / b); }
      const pct = Math.round(((s.done + inner) / s.total) * 100);
      btn.classList.add('run'); btn.disabled = false; label.textContent = '갱신 중 ' + pct + '%';
      top.style.width = pct + '%';
      const steps = Array.from({ length: s.total }, (_, i) => '<i class="' + (i < s.done ? 'done' : i === s.done ? 'now' : '') + '"></i>').join('');
      pop.classList.remove('rf-err');
      pop.innerHTML = '<b>' + esc(s.step || '시작하는 중') + '</b> <span style="color:var(--text3)">· ' + (s.done + 1 > s.total ? s.total : s.done + 1) + '/' + s.total + ' 단계</span>'
        + '<div class="rf-track"><div class="rf-fill" style="width:' + pct + '%"></div></div><div class="rf-steps">' + steps + '</div>'
        + '<div class="rf-log">' + s.tail.slice(-3).map(esc).join('<br>') + '</div>'
        + '<div class="rf-hint">목록 수집(1~2단계)이 가장 오래 걸립니다. 보통 1시간 안팎이고, 이 창을 닫아도 계속 돕니다.</div>';
      if (justStarted) { pop.classList.add('open'); justStarted = false; }
    } else {
      btn.classList.remove('run'); btn.disabled = false; label.textContent = '공고 갱신'; top.style.width = '0';
      if (wasRunning && s.result === '끝') { location.reload(); return; }
      if (s.result && s.result !== '끝') {
        pop.classList.add('open', 'rf-err');
        pop.innerHTML = '<b>갱신이 중간에 멈췄습니다</b> · ' + esc(s.result) + '<div class="rf-log" style="margin-top:8px">' + s.tail.map(esc).join('<br>') + '</div>';
      } else { pop.classList.remove('open'); }
    }
    wasRunning = s.running;
  }

  async function poll() {
    try {
      const s = await (await fetch('/api/status')).json();
      show(s);
      setTimeout(poll, s.running ? 5000 : 30000);
    } catch (e) {
      btn.disabled = true; btn.classList.remove('run'); label.textContent = '앱이 꺼져 있음';
      setTimeout(poll, 30000);
    }
  }

  btn.onclick = async () => {
    if (running) { pop.classList.toggle('open'); return; }
    if (!confirm('지금 채용공고를 새로 수집하고 분류할까요?\n1시간 안팎 걸리고, 새 공고를 분류할 때 Claude 사용량이 듭니다.')) return;
    await fetch('/api/run', { method: 'POST', headers: { 'X-Job-Tracker': '1' } });
    justStarted = true;
    poll();
  };
  document.addEventListener('click', (e) => { if (!slot.contains(e.target)) pop.classList.remove('open'); });
  poll();
})();
