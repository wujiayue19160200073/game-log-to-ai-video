/* 用真实 DOM 渲染抓"屏幕快照"，让屏幕与日志严格同源
   做法：复用 smoke_ui.js 的最小 DOM 桩，按定稿局序列 open→barn→fight→medicine→share 点，
        在【决策页】和【结果页】各抓一帧。
   关键：console（遥测流）单独抓，因为它是"游戏自己把日志显示在屏幕上"，
        必须在严格版里剔除，否则等于直接读 ground truth。
   用法：node exp/capture_frames.js
*/
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const DEMO = path.join(__dirname, '..', '..', 'V4_数字资产管线_2026-10-18', 'demo');
const HTML = fs.readFileSync(path.join(DEMO, 'game', 'liuyi.html'), 'utf8');
const INLINE = HTML.match(/<script>([\s\S]*?)<\/script>/g).pop().replace(/^<script>|<\/script>$/g, '');
const E = require(path.join(DEMO, 'game', 'engine.js'));

/* ---------- 最小 DOM ---------- */
const registry = {};
function mkEl(id) {
  const el = {
    id: id || '', _html: '', textContent: '', className: '', onclick: null,
    children: [], style: {}, scrollTop: 0, scrollHeight: 0,
    appendChild(c) { this.children.push(c); return c; },
    addEventListener() {}, classList: { add() {}, remove() {} },
    click() { if (this.onclick) this.onclick(); },
    get innerHTML() { return this._html; },
    set innerHTML(v) {
      this._html = v; this.children = [];
      const re = /id="([^"]+)"/g; let m;
      while ((m = re.exec(v))) registry[m[1]] = mkEl(m[1]);
    }
  };
  if (id) registry[id] = el;
  return el;
}
const document = {
  getElementById(id) { return registry[id] || (registry[id] = mkEl(id)); },
  createElement() { return mkEl(); },
  querySelector() { return null; }
};
const sandbox = {
  document, window: {},
  performance: { now: () => Date.now() },
  requestAnimationFrame: () => 0,
  setTimeout: (fn) => { fn(); return 0; }, clearTimeout: () => {},
  addEventListener: () => {}, innerWidth: 1280, innerHeight: 800,
  console, localStorage: (() => { const m = {}; return { getItem: k => m[k] || null, setItem: (k, v) => { m[k] = v; }, _m: m }; })(),
  Blob: function () {}, URL: { createObjectURL: () => 'blob:' },
};
sandbox.self = sandbox;
sandbox.document.getElementById('snow').getContext = () => new Proxy({}, { get: () => () => {} });

const ctx = vm.createContext(sandbox);
sandbox.LiuyiEngine = E; sandbox.window.LiuyiEngine = E;
vm.runInContext(INLINE, ctx, { filename: 'liuyi-inline.js' });

/* ---------- 抓帧 ---------- */
// 把 HTML 压成"肉眼能读到的文字"：去标签，块级元素之间插竖线
function txt(el) {
  if (!el || !el._html) return '';
  return el._html
    .replace(/<div[^>]*>/g, '\n').replace(/<\/div>/g, '\n')
    .replace(/<span[^>]*>/g, '｜').replace(/<\/span>/g, '')
    .replace(/<button[^>]*>/g, '\n[btn]').replace(/<\/button>/g, '')
    .replace(/<p[^>]*>/g, '\n').replace(/<\/p>/g, '')
    .replace(/<i[^>]*><\/i>/g, '')
    .replace(/<[^>]+>/g, '')
    .replace(/[ \t]+/g, ' ')
    .replace(/\n{2,}/g, '\n').replace(/｜{2,}/g, '｜')
    .trim();
}

const SCRIPT = ['open', 'barn', 'fight', 'medicine', 'share'];
const frames = [];
let prevConsole = 0;

function snap(phase, note) {
  const S = vm.runInContext('S', ctx);
  const c = registry['console'];
  const newRows = (c ? c.children : []).slice(prevConsole).map(txt).filter(Boolean);
  prevConsole = c ? c.children.length : 0;
  const box = registry['choices'];
  frames.push({
    phase, note: note || null,
    day: S.day, node: (E.NODES[S.day - 1] || {}).id || null,
    day_label: (registry['dayLabel'] || {}).textContent || '',
    stage: txt(registry['stage']),           // 主叙事区：章节标题 + 叙事正文
    options: ((box && box.children) || []).map(txt).filter(Boolean),  // 选项按钮：label + hint
    hud_res: txt(registry['resBox']),         // 侧栏资源
    hud_rel: txt(registry['relBox']),         // 侧栏关系
    telemetry: newRows,                       // 遥测流（严格版会剔除）
  });
}

let idx = 0, guard = 0;
while (guard++ < 40) {
  const st = registry['stage']._html || '';
  if (st.includes('class="ending"')) { snap('ending'); break; }

  const cont = registry['cont'];
  if (cont && typeof cont.onclick === 'function') {     // 结果页
    snap('result');
    const f = cont.onclick; cont.onclick = null; f();
    continue;
  }
  const box = registry['choices'];
  const opts = ((box && box.children) || []).filter(b => typeof b.onclick === 'function');
  if (!opts.length) { console.log('!! 流程中断于 day ' + (idx + 1)); break; }
  snap('choice');

  const node = E.NODES[idx];
  const oi = node.options.findIndex(o => o.id === SCRIPT[idx]);
  const b = opts[oi >= 0 ? oi : 0];
  idx++;
  const f = b.onclick; b.onclick = null; f();
}

/* ---------- 取这一局真实产生的日志 ---------- */
const S = vm.runInContext('S', ctx);
const log = S.log;

/* ---------- 自检：屏幕序列是否与定稿局日志同源 ---------- */
const dec = log.filter(e => e.event_type === 'decision').map(e => e.context.option);
const same = JSON.stringify(dec) === JSON.stringify(SCRIPT);
console.log('决策序列:', dec.join(' → '));
console.log('与定稿局一致:', same ? 'OK' : 'FAIL');
console.log('事件数:', log.length, '| 抓帧:', frames.length);
console.log('帧类型分布:', frames.reduce((a, f) => (a[f.phase] = (a[f.phase] || 0) + 1, a), {}));

const out = {
  meta: {
    generated_at: new Date().toISOString(),
    source: 'V4/demo/game/liuyi.html（真实 DOM 渲染）',
    script: SCRIPT,
    decisions: dec,
    same_as_demo_session: same,
    event_count: log.length,
    note: 'stage=叙事区（含选项按钮与 hint）；telemetry=右栏遥测流，严格版须剔除',
  },
  frames,
  log,
};
fs.writeFileSync(path.join(__dirname, 'frames.json'), JSON.stringify(out, null, 1), 'utf8');
console.log('→ exp/frames.json');
process.exit(same ? 0 : 1);
