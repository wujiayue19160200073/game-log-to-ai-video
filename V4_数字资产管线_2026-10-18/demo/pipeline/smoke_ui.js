/* UI 冒烟测试：用最小 DOM 桩把 liuyi.html 的内联脚本真跑一遍
   目的：验证"点击 → 结果页 → 继续 → 下一日 → 结局 → 存档"整条链路，
        而不是只做语法检查。
   用法：node pipeline/smoke_ui.js
*/
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const HTML = fs.readFileSync(path.join(__dirname, '..', 'game', 'liuyi.html'), 'utf8');
const INLINE = HTML.match(/<script>([\s\S]*?)<\/script>/g).pop().replace(/^<script>|<\/script>$/g, '');
const ENGINE = require('../game/engine.js');

/* ---------- 最小 DOM ---------- */
const registry = {};
const allEls = [];

function mkEl(id) {
  const el = {
    id: id || '', _html: '', textContent: '', className: '', onclick: null,
    children: [], style: {}, scrollTop: 0, scrollHeight: 0,
    appendChild(c) { this.children.push(c); return c; },
    addEventListener() {},
    classList: { add() {}, remove() {} },
    click() { if (this.onclick) this.onclick(); },
    get innerHTML() { return this._html; },
    set innerHTML(v) {
      this._html = v; this.children = [];
      // 从 HTML 字符串里登记带 id 的子元素（模拟真实 DOM 的解析）
      const re = /id="([^"]+)"/g; let m;
      while ((m = re.exec(v))) { const e = mkEl(m[1]); registry[m[1]] = e; }
    }
  };
  allEls.push(el);
  if (id) registry[id] = el;
  return el;
}

const document = {
  getElementById(id) { return registry[id] || (registry[id] = mkEl(id)); },
  createElement() { return mkEl(); },
  querySelector() { return null; }
};

const canvasCtx = new Proxy({}, { get: () => () => {} });
const sandbox = {
  document,
  window: {},
  performance: { now: () => Date.now() },
  requestAnimationFrame: () => 0,
  setTimeout: (fn) => { fn(); return 0; },
  clearTimeout: () => {},
  addEventListener: () => {},
  innerWidth: 1280, innerHeight: 800,
  console,
  localStorage: (() => { let m = {}; return { getItem: k => m[k] || null, setItem: (k, v) => { m[k] = v; }, _m: m }; })(),
  Blob: function () {}, URL: { createObjectURL: () => 'blob:' },
};
sandbox.self = sandbox;
sandbox.document.getElementById('snow').getContext = () => canvasCtx;

/* ---------- 运行 ---------- */
const ctx = vm.createContext(sandbox);
vm.runInContext('var LiuyiEngine = ' + JSON.stringify(null) + ';', ctx); // 占位
sandbox.LiuyiEngine = ENGINE;
sandbox.window.LiuyiEngine = ENGINE;
vm.runInContext(INLINE, ctx, { filename: 'liuyi-inline.js' });

/* ---------- 驱动：完全按玩家操作顺序点 ---------- */
const picks = [];
let guard = 0;
while (guard++ < 24) {
  const stageHtml = registry['stage'] ? registry['stage']._html : '';
  if (stageHtml.includes('class="ending"')) break;

  const cont = registry['cont'];
  if (cont && typeof cont.onclick === 'function') {   // 结果页 → 继续
    const f = cont.onclick; cont.onclick = null; f();
    continue;
  }
  const box = registry['choices'];
  const opts = ((box && box.children) || []).filter(b => typeof b.onclick === 'function');
  if (!opts.length) { console.log('!! 没有可点选项，流程中断'); break; }
  const c = opts[guard % opts.length];               // 每天换一个选项，制造差异
  picks.push(c._html.replace(/<[^>]+>/g, '／').replace(/／+/g, '／').trim());
  const f = c.onclick; c.onclick = null; f();
}

const stage = registry['stage']._html || '';
const cons = registry['console'];
const ok = {
  '5 个决策点全部点完': picks.length === 5,
  '到达结局页': stage.includes('class="ending"'),
  '写入 localStorage': !!(sandbox.localStorage._m['liuyi_sessions_v1']),
  '遥测流有输出': cons.children.length > 20,
};
console.log('决策点击次数 :', picks.length);
picks.forEach((s, i) => console.log('  ' + (i + 1) + '. ' + s));
Object.entries(ok).forEach(([k, v]) => console.log((v ? '  ✓ ' : '  ✗ ') + k));
const pass = Object.values(ok).every(Boolean);
console.log('\n' + (pass ? '✅ UI 冒烟测试通过' : '❌ UI 冒烟测试失败'));
process.exit(pass ? 0 : 1);
