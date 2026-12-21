// Demo only. Loaded before the real coach/web/app.js inside demo/build/page.html: a virtual clock, a fetch that
// answers with made-up data (nothing reaches the service), and a painter that turns time t into one GIF frame.
// Every name, room number and line below is invented.
'use strict';
(() => {
  let vt = 0, seq = 1, timers = [], frames = [], seed = 11;
  Math.random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const epoch = 1800000000000;
  Date.now = () => epoch + vt;
  performance.now = () => vt;
  window.setTimeout = (fn, ms = 0) => { timers.push({id: ++seq, at: vt + ms, fn}); return seq; };
  window.setInterval = (fn, ms) => { timers.push({id: ++seq, at: vt + ms, fn, every: ms}); return seq; };
  window.clearTimeout = window.clearInterval = (id) => { timers = timers.filter((x) => x.id !== id); };
  window.requestAnimationFrame = (fn) => { frames.push(fn); return 1; };
  window.matchMedia = () => ({matches: false});
  Object.defineProperty(document, 'hidden', {get: () => false});

  // ── made-up session ──
  const ask = (t) => ({n: '', t, spk: null});
  const card = (id, created, count, title, answer, points) => ({id, status: 'ready', created, updated: created, count, title,
    answer: {t: answer, n: false}, points: points.map((t) => ({t, n: false})), src: '', explain: null, asks: [ask(title)]});
  const state = {
    app: 'live-coach', boot: 'demo', v: '0', session: 1, running: true, until: 0,
    settings: {room: '000000000000', audio: false, context: true},
    collector: '采集中', anchor: '青柠聊AI', error: '', topic: '', stats: {received: 9},
    merged: {}, partial: '', captionState: '在听',
    voices: {0: {letter: '甲', name: '主播'}, 1: {letter: '乙', name: '连麦 小禾'}},
    cards: [
      card(101, 3, 2, '看了很多教程，为什么还不会用', '缺的是输出练习：学过的要自己讲出来', ['看懂只是认得，讲出来才需要组织', '挑一个点，合上材料讲两分钟']),
      card(102, 2, 1, 'AI 能代写，还需要练表达吗', '需要：现场回答没法代写', []),
      card(103, 1, 1, '每天练多久比较合适', '从每天十分钟开始', []),
    ],
    captions: [], feed: [], tally: {hint: 3, merged: 0, out: 3, wait: 0}, heard: {hint: 0, merged: 0, out: 2, wait: 0},
  };
  let version = 0;
  const changed = () => { state.v = String(++version); };
  const line = (list, data) => { list.push({id: list.length + 1, at: Date.now() / 1000, label: '', card: null, ...data}); changed(); };
  line(state.captions, {spk: 0, text: '晚上好，今晚聊聊怎么学 AI', kind: 'out'});
  line(state.captions, {spk: 0, text: '好，我看一下问题', kind: 'out'});
  line(state.feed, {name: '阿澈', text: '收藏一堆还是不会用', kind: 'hint', card: 101});
  line(state.feed, {name: '山丘', text: 'AI 能代写还要练吗', kind: 'hint', card: 102});
  line(state.feed, {name: '慢鲸', text: '每天练多久合适', kind: 'hint', card: 103});

  const STEPS = ['缺的不是输入，是输出练习。', '之所以：看懂是认得，讲出来要自己组织。', '比如：看完一节课，合上材料讲两分钟。', '所以：每天讲一个点，当晚复盘一次。']
    .map((t) => [{t, n: false}]);
  window.fetch = async (url) => {
    const path = String(url);
    if (path.startsWith('/state')) {
      if (decodeURIComponent(path.split('v=')[1]) === state.v) return {status: 204, ok: true};
      return {status: 200, ok: true, json: async () => JSON.parse(JSON.stringify(state))};
    }
    if (path === '/explain') { state.cards[0].explain = {status: 'making', since: Date.now() / 1000, steps: []}; changed(); }
    return {ok: true, json: async () => ({})};
  };

  // ── what happens, in GIF seconds ──
  const SAID = '看得懂，开口却讲不出';
  const layer = (n) => () => { state.cards[0].explain.steps = STEPS.slice(0, n); changed(); };
  const events = [
    [5.4, () => { state.partial = ''; line(state.captions, {spk: 1, text: SAID, kind: 'hint', card: 101}); state.heard.hint++; changed(); }],
    [6.0, () => { line(state.feed, {name: '纸飞机', text: '学了就忘怎么办', kind: 'merged', card: 101}); state.cards[0].count = 3; changed(); }],
    [6.35, () => { line(state.feed, {name: '半糖', text: '声音很清楚', kind: 'out'}); state.tally.out++; changed(); }],
    [9.5, () => document.getElementById('deep').click()],
    [10.0, layer(1)], [10.4, layer(2)], [10.8, layer(3)], [11.2, layer(4)],
    [11.6, () => { state.cards[0].explain.status = 'ready'; changed(); }],
  ];
  for (let i = 1; i <= 5; i++) events.push([4.0 + i * .22, () => { state.partial = SAID.slice(0, i * 2); changed(); }]);
  events.sort((a, b) => a[0] - b[0]);

  // ── clock ──
  const seen = new WeakMap();
  async function microtasks() { for (let i = 0; i < 30; i++) await null; }
  async function advance(ms) {
    const end = vt + ms;
    while (vt < end) {
      vt = Math.min(end, vt + 20);
      for (const x of timers.filter((x) => x.at <= vt).sort((a, b) => a.at - b.at)) {
        if (!timers.includes(x)) continue;
        if (x.every) x.at += x.every; else timers.splice(timers.indexOf(x), 1);
        x.fn();
        await microtasks();
      }
      for (const fn of frames.splice(0)) fn(vt);
      await microtasks();
      for (const a of document.getAnimations()) {     // CSS animations run on the same virtual clock
        if (!seen.has(a)) { seen.set(a, vt); a.pause(); }
        a.currentTime = vt - seen.get(a);
        // the sentence being typed moves up at once, so a new second line never lies across the one below
        if (a.transitionProperty && a.effect.target.classList.contains('now')) a.finish();
      }
    }
  }

  // ── painter ──
  const out = document.createElement('canvas');
  out.width = 1280; out.height = 720;
  const g = out.getContext('2d');
  const clamp = (v) => Math.max(0, Math.min(1, v));
  const ease = (t) => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  const span = (t, from, len) => ease(clamp((t - from) / len));
  const FONT = '-apple-system,"PingFang SC",sans-serif';
  const WIDE = 1320, TALL = 743;               // the real layout in a smaller 16:9 window, so the whole page fills the frame

  async function picture(css, node, width, height, view, dw, dh) {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + dw + '" height="' + dh + '" viewBox="' + view.join(' ') + '">'
      + '<foreignObject width="' + width + '" height="' + height + '"><style xmlns="http://www.w3.org/1999/xhtml">'
      + css.replace(/&/g, '&amp;').replace(/</g, '&lt;') + '</style>' + new XMLSerializer().serializeToString(node) + '</foreignObject></svg>';
    const img = new Image();
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    await img.decode();
    return img;
  }
  // the whole page as it is at this instant, filling the frame: nothing is ever cropped or enlarged in part
  const K = 1280 / WIDE;
  async function whole() {
    const css = document.getElementById('realcss').textContent
      + '\n*{animation:none!important;transition:none!important}.aur{display:none}html,body{background:transparent!important}';
    const moving = [...new Set(document.getAnimations().map((a) => a.effect.pseudoElement ? null : a.effect.target))].filter(Boolean);
    moving.forEach((n, i) => n.setAttribute('data-bk', i));
    const body = document.body.cloneNode(true);
    moving.forEach((n, i) => {
      const s = getComputedStyle(n), c = body.querySelector('[data-bk="' + i + '"]');
      if (c) for (const k of ['opacity', 'transform', 'filter', 'top', 'color', 'textShadow', 'boxShadow']) c.style[k] = s[k];
      n.removeAttribute('data-bk');
    });
    body.querySelectorAll('script,canvas,style').forEach((n) => n.remove());
    g.drawImage(await picture(css, body, WIDE, TALL, [0, 0, WIDE, TALL], 1280, Math.round(TALL * K)), 0, 0);
    for (const id of ['sand', 'fx']) g.drawImage(document.getElementById(id), 0, 0, WIDE * 2, TALL * 2, 0, 0, 1280, Math.round(TALL * K));
  }

  function backdrop() {
    g.fillStyle = '#08080f'; g.fillRect(0, 0, 1280, 720);
    for (const [x, y, rgb] of [[90, 0, '79,70,229'], [1190, 720, '14,116,144']]) {
      const r = g.createRadialGradient(x, y, 0, x, y, 640);
      r.addColorStop(0, 'rgba(' + rgb + ',.3)'); r.addColorStop(1, 'rgba(' + rgb + ',0)');
      g.fillStyle = r; g.fillRect(0, 0, 1280, 720);
    }
  }
  function pill(x, y, w, h, text, size, on) {
    g.save();
    g.beginPath(); g.roundRect(x, y, w, h, h / 2);
    if (on > 0) {
      g.fillStyle = '#111222'; g.fill(); g.strokeStyle = 'rgba(165,180,252,.3)'; g.lineWidth = 3; g.stroke();
      const fill = g.createLinearGradient(x, 0, x + w, 0);
      fill.addColorStop(0, '#a5b4fc'); fill.addColorStop(1, '#67e8f9');
      g.globalAlpha *= on; g.shadowColor = 'rgba(103,232,249,.8)'; g.shadowBlur = 30; g.fillStyle = fill; g.fill();
    } else { g.fillStyle = '#111222'; g.fill(); g.strokeStyle = 'rgba(165,180,252,.3)'; g.lineWidth = 3; g.stroke(); }
    g.restore();
    g.font = '600 ' + size + 'px ' + FONT; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillStyle = on > .5 ? '#06121a' : '#7a7ea0';
    g.fillText(text, x + w / 2, y + h / 2 + 2);
  }
  const NAMES = ['收听语音', '总结留言', '总结问题', '输出提示', '直播复盘'];
  function intro(t) {                         // the five steps light up one after another, large and centred
    backdrop();
    NAMES.forEach((name, i) => {
      const x = 18 + i * 256, on = span(t, .25 + i * .55, .25);
      if (i < 4) { g.fillStyle = span(t, .65 + i * .55, .2) > .5 ? '#818cf8' : '#2a2c48'; g.fillRect(x + 220, 357, 36, 7); }
      pill(x, 308, 220, 104, name, 46, on);
    });
  }

  // ── the review screen: demo only, in the page's own glass and colours; every figure is made up ──
  function glass(x, y, w, h, lit) {
    const fill = g.createLinearGradient(x, y, x + w * .4, y + h);
    if (lit) { fill.addColorStop(0, 'rgba(99,102,241,.27)'); fill.addColorStop(.5, 'rgba(56,62,120,.22)'); fill.addColorStop(1, 'rgba(14,116,144,.16)'); }
    else { fill.addColorStop(0, 'rgba(255,255,255,.08)'); fill.addColorStop(1, 'rgba(255,255,255,.024)'); }
    g.beginPath(); g.roundRect(x, y, w, h, 28); g.fillStyle = fill; g.fill();
    g.strokeStyle = lit ? 'rgba(165,180,252,.55)' : 'rgba(255,255,255,.13)'; g.lineWidth = 2; g.stroke();
  }
  function write(text, x, y, size, color, weight = 600, align = 'left') {
    g.font = weight + ' ' + size + 'px ' + FONT; g.fillStyle = color; g.textAlign = align; g.textBaseline = 'alphabetic';
    g.fillText(text, x, y);
  }
  function review(t, from) {
    pill(40, 34, 230, 70, '直播复盘', 40, 1);
    write('青柠聊AI · 演示数据', 1240, 80, 24, '#8f92ad', 400, 'right');
    const grow = (delay) => span(t, from + delay, .7);
    [['问题总数', 8, '个'], ['提问人数', 23, '人'], ['平均回答用时', 46, '秒']].forEach(([label, value, unit], i) => {
      const x = 40 + i * 408;
      glass(x, 132, 384, 200, true);
      write(label, x + 32, 186, 30, '#aab0e0');
      const n = String(Math.round(value * grow(.1 + i * .12)));
      write(n, x + 32, 296, 104, '#ffffff', 700);
      g.font = '700 104px ' + FONT;
      write(unit, x + 44 + g.measureText(n).width, 296, 34, '#67e8f9');
    });
    glass(40, 356, 1200, 330, false);
    write('高频问题', 76, 414, 32, '#f2f3ff');
    [['看了很多教程，为什么还不会用', 9], ['AI 能代写，还需要练表达吗', 6], ['每天练多久比较合适', 4]].forEach(([text, count], i) => {
      const y = 482 + i * 76;
      write(String(i + 1), 80, y, 32, '#8f95d6');
      write(text, 124, y, 34, '#eef0ff', 500);
      g.beginPath(); g.roundRect(700, y - 24, 400, 22, 11); g.fillStyle = 'rgba(255,255,255,.07)'; g.fill();
      const fill = g.createLinearGradient(700, 0, 1100, 0);
      fill.addColorStop(0, '#818cf8'); fill.addColorStop(1, '#67e8f9');
      g.beginPath(); g.roundRect(700, y - 24, Math.max(22, 400 * count / 9 * grow(.35 + i * .15)), 22, 11); g.fillStyle = fill; g.fill();
      write(count + ' 人', 1204, y, 32, '#c3c6dc', 600, 'right');
    });
  }
  function slogan(t) {
    backdrop();
    const a = span(t, 15.4, .45) * (1 - span(t, 17.15, .25));
    g.save(); g.globalAlpha = a; g.font = '700 68px ' + FONT; g.textBaseline = 'middle'; g.textAlign = 'left';
    const parts = [['刻意练习 · AI 时代，', '#f2f3ff'], ['输出', '#67e8f9'], ['比输入重要', '#f2f3ff']];
    let x = 640 - parts.reduce((s, p) => s + g.measureText(p[0]).width, 0) / 2;
    for (const [text, color] of parts) { g.fillStyle = color; g.fillText(text, x, 362); x += g.measureText(text).width; }
    g.restore();
  }

  // ── the five steps, walking over the whole page: where the small capsule sits and which part is lit ──
  const box = (id) => document.getElementById(id).getBoundingClientRect();
  const CAP = {w: 148, h: 42};                // output pixels; every spot is empty on the real page
  // a whole column of the left panel, heading to sand
  const column = (x, width) => () => ({x, y: 54, width, height: box('live').bottom - 60});
  const STOPS = [
    {from: 4.0, to: 5.5, name: '收听语音', at: () => [236 - CAP.w / K / 2, 122], lit: column(28, 412)},
    {from: 5.5, to: 7.3, name: '总结留言', at: () => [570 - CAP.w / K / 2, 122], lit: column(448, 244)},
    {from: 7.3, to: 8.9, name: '总结问题',                                   // top right of the question area
      at: () => [box('board').right - 18 - CAP.w / K, box('board').top + 12],
      lit: () => ({x: box('board').x + 8, y: box('board').y + 6, width: box('board').width - 16, height: 214})},
    {from: 8.9, to: 12.4, name: '输出提示', lit: () => box('ans'),            // bottom right of the hint card
      at: () => [box('ans').right - 18 - CAP.w / K, box('ans').bottom - 18 - CAP.h / K]},
  ];
  function light(t, stop) {                   // a gentle highlight: thin glowing frame, the rest a little darker
    if (!stop.lit) return;
    const r = stop.lit(), frame = [r.x * K, r.y * K, r.width * K, r.height * K, 22];
    g.save(); g.globalAlpha *= span(t, stop.from, .2);
    g.beginPath(); g.rect(0, 0, 1280, 720); g.roundRect(...frame); g.fillStyle = 'rgba(5,5,11,.22)'; g.fill('evenodd');
    g.beginPath(); g.roundRect(...frame); g.strokeStyle = 'rgba(103,232,249,.85)'; g.lineWidth = 2; g.shadowColor = '#67e8f9'; g.shadowBlur = 10; g.stroke();
    g.restore();
  }
  function capsule(t, stop) {                 // it lights up in its new place rather than sliding across the words
    const [sx, sy] = stop.at();
    g.save(); g.globalAlpha *= span(t, stop.from, .2);
    pill(sx * K, sy * K, CAP.w, CAP.h, stop.name, 25, 1);
    g.restore();
    covered(t, {left: sx, top: sy, right: sx + CAP.w / K, bottom: sy + CAP.h / K});
  }
  // every word and button on the page is checked against the capsule
  window.problems = [];
  function covered(t, cap) {
    const hit = (r) => r.width && r.height && r.left < cap.right && r.right > cap.left && r.top < cap.bottom && r.bottom > cap.top;
    const walk = document.createTreeWalker(document.getElementById('stage'), NodeFilter.SHOW_TEXT), range = document.createRange();
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (!n.textContent.trim() || n.parentElement.closest('[hidden],script')) continue;
      range.selectNodeContents(n);
      if ([...range.getClientRects()].some(hit)) window.problems.push(t.toFixed(2) + ' capsule over: ' + n.textContent);
    }
    for (const b of document.querySelectorAll('#stage button:not(.q):not(.who)'))
      if (!b.closest('[hidden]') && hit(b.getBoundingClientRect())) window.problems.push(t.toFixed(2) + ' capsule over button: ' + b.textContent);
  }
  function cursor(t) {                        // the host opens the deeper analysis
    const a = span(t, 8.9, .2) * (1 - span(t, 9.8, .2));
    if (!a) return;
    const b = box('deep');
    const tx = (b.x + b.width / 2) * K, ty = (b.y + b.height / 2) * K, m = span(t, 8.9, .5);
    const x = 900 + (tx - 900) * m, y = 600 + (ty - 600) * m;
    g.save(); g.globalAlpha *= a;
    const ring = (t - 9.45) / .35;
    if (ring > 0 && ring < 1) { g.strokeStyle = 'rgba(165,243,252,' + (1 - ring) + ')'; g.lineWidth = 5; g.beginPath(); g.arc(tx, ty, 8 + 45 * ring, 0, 7); g.stroke(); }
    g.translate(x, y); g.scale(2, 2);
    g.fillStyle = '#fff'; g.strokeStyle = '#111'; g.lineWidth = 1;
    const p = new Path2D('M0 0v17l4.6-4.2 3 7 3.2-1.4-3-6.8H14z'); g.fill(p); g.stroke(p);
    g.restore();
  }
  function inspect(t) {                       // nothing half shown inside the page either
    const body = document.getElementById('ansbody');
    if (body.scrollHeight > body.clientHeight + 1) window.problems.push(t.toFixed(2) + ' card text overflows');
    for (const col of document.querySelectorAll('.col')) {
      const c = col.getBoundingClientRect();
      for (const n of col.children) {
        const r = n.getBoundingClientRect();
        if (r.top < c.top && r.bottom > c.top || r.top < c.bottom - 1 && r.bottom > c.bottom + 1) window.problems.push(t.toFixed(2) + ' line cut: ' + n.textContent);
      }
    }
  }

  let started = false;
  window.DUR = 17.4;
  window.grab = async (t) => {
    if (!started) {
      started = true;
      W = WIDE; H = TALL; GATE = 866 + H - 1000; ROOM_H = 690 + H - 1000; FOOT = 750 + H - 1000;   // as app.js fit() does
      const stage = document.getElementById('stage').style;
      stage.setProperty('--w', W + 'px'); stage.setProperty('--h', H + 'px');
      for (const gr of grains) gr[1] += H - 1000;            // the first lines were laid out for the full window
      drawSand();
      for (const col of COLS) { for (const it of col.items.values()) it.placed = false; layout(col); }
      for (const a of document.getAnimations()) if (a.transitionProperty) a.finish();
      await advance(2500);
      window.t0 = vt;
    }
    let now = (vt - window.t0) / 1000;
    while (events.length && events[0][0] <= t + 1e-6) {
      const [at, fn] = events.shift();
      if (at > now) { await advance((at - now) * 1000); now = at; }
      fn();
    }
    if (t > now) await advance((t - now) * 1000);
    if (t < 3.35) intro(t);
    else if (t < 12.4) {
      backdrop();
      g.save();
      g.globalAlpha = span(t, 3.29, .24) * (1 - span(t, 12.2, .2));
      await whole();
      const stop = STOPS.find((x) => t >= x.from && t < x.to);
      if (stop) light(t, stop);
      cursor(t);
      if (stop) capsule(t, stop);
      g.font = '17px ' + FONT; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#6f7394';
      g.fillText('演示数据', 640, 25 * K);                      // the empty middle of the page's top line
      g.restore();
      inspect(t);
    } else if (t < 15.4) {                                      // the review follows the hint
      backdrop();
      g.save();
      g.globalAlpha = span(t, 12.34, .24) * (1 - span(t, 15.2, .2));
      review(t, 12.4);
      g.restore();
    } else slogan(t);
    return out.toDataURL('image/png').split(',')[1];
  };
})();
