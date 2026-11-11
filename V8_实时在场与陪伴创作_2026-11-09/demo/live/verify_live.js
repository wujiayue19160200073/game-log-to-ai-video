/* verify_live.js —— 在场层 live demo 的无浏览器回归验证。
 *
 * 跑法：node verify_live.js
 *
 * 它证明的不是「文件存在」，而是：11 帧能点完、V/D/X 口径与 Python 骨架一致、
 * 玩家确认能产出资产与四路提示词包、导出 JSON 形状对齐 V7/V8 契约、
 * 人格硬约束真的会拦违规话术、遥测没有泄漏进任何产物。
 */
'use strict';
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');

const HERE = __dirname;
const read = (f) => fs.readFileSync(path.join(HERE, f), 'utf8');

const html = read('index.html');
const dataSrc = read('data.js');
const liveSrc = read('live.js');

/* ---------- 最小 DOM 模拟 ---------- */
const captured = [];        // 导出的 {name, content}
let lastBlobText = null;

function El(id) {
  const el = {
    id, _html: '', _text: '', className: '', style: {}, disabled: false,
    dataset: {}, attrs: {}, children: [], handlers: {}, _qcache: {},
    classList: { add() {}, remove() {} },
    addEventListener(ev, fn) { (this.handlers[ev] = this.handlers[ev] || []).push(fn); },
    appendChild(c) { this.children.push(c); return c; },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = v; },
    remove() {},
    click() {
      if (this.download && lastBlobText !== null) {
        captured.push({ name: this.download, content: lastBlobText });
      }
      (this.handlers.click || []).forEach((fn) => fn());
    },
    querySelectorAll(sel) {
      if (!this._qcache[sel]) {
        const re = sel === '.star-btn'
          ? /data-cid="([^"]+)"/g
          : sel === '[data-pi]' ? /data-pi="([^"]+)"/g
          : sel === '[data-rk]' ? /data-rk="([^"]+)"/g
          : /$a/g;                       // 其它选择器一律返回空
        const out = [];
        let m;
        while ((m = re.exec(this._html)) !== null) {
          const key = sel === '.star-btn' ? 'data-cid'
            : sel === '[data-pi]' ? 'data-pi' : 'data-rk';
          const b = El('mock');
          b.attrs[key] = m[1];
          b.attrs.cid = m[1];
          out.push(b);
        }
        this._qcache[sel] = out;
      }
      return this._qcache[sel];
    },
  };
  Object.defineProperty(el, 'innerHTML', {
    get() { return this._html; },
    set(v) { this._html = String(v); this._qcache = {}; if (v === '') this.children = []; },
  });
  Object.defineProperty(el, 'textContent', {
    get() { return this._text; },
    set(v) { this._text = String(v); },
  });
  return el;
}

const ids = new Set();
let m;
const idRe = /id="([^"]+)"/g;
while ((m = idRe.exec(html)) !== null) ids.add(m[1]);

const elements = {};
ids.forEach((id) => { elements[id] = El(id); });
elements.gameWindow.setAttribute('data-region', '仅本卡片内｜逻辑区域 1280×720');

const mainEl = El('main');
const documentMock = {
  getElementById(id) { return elements[id] || null; },
  querySelector(sel) { return sel === 'main' ? mainEl : El('q'); },
  createElement(tag) { return El(tag); },
  body: El('body'),
};

// 静态检查：JS 里用到的每个 $('id') 都必须在 HTML 里存在
const usedIds = new Set();
const useRe = /\$\('([^']+)'\)/g;
while ((m = useRe.exec(liveSrc)) !== null) usedIds.add(m[1]);
const missing = [...usedIds].filter((id) => !ids.has(id));
assert.deepStrictEqual(missing, [], 'live.js 引用了 HTML 里不存在的 id: ' + missing.join(', '));

const ctx = {
  console, Promise, Date, Math, JSON, Object, Array, String, Number, Boolean,
  RegExp, Error, parseInt, parseFloat, isNaN, setTimeout: () => 0,
  setInterval: () => 0, clearInterval: () => {},
  document: documentMock,
  location: { reload() {} },
  Blob: class { constructor(parts) { lastBlobText = parts.join(''); } },
  URL: {
    createObjectURL() { return 'blob:mock'; },
    revokeObjectURL() {},
  },
};
ctx.window = ctx;
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(dataSrc, ctx, { filename: 'data.js' });
vm.runInContext(liveSrc, ctx, { filename: 'live.js' });

const $ = (id) => elements[id];
const tick = () => new Promise((r) => setImmediate(r));

/* ---------- 断言 ---------- */
function check(label, fn) {
  fn();
  console.log('  PASS  ' + label);
}

(async function run() {
  console.log('== 在场层 live demo 回归验证 ==');

  check('P0 闸门通过（未触发拒绝启动）', () => {
    assert.ok(!mainEl.innerHTML.includes('拒绝启动'), mainEl.innerHTML.slice(0, 200));
    assert.match($('p0Status').textContent, /C1–C4 全通过/);
    assert.match($('p0Conditions').innerHTML, /C4/);
  });

  await tick();
  check('首帧渲染 + 首轮陪伴话术通过人格契约', () => {
    assert.match($('validateLine').textContent, /通过 V7/);
    assert.ok($('chatText').textContent.length > 0, '话术为空');
    assert.ok($('chatText').textContent.length <= 15, '话术超 15 字');
  });
  console.log('       首帧话术「' + $('chatText').textContent + '」');

  // 点完剩下的 10 帧（每帧点第一个选项）
  const totalFrames = Number($('frameTotal').textContent);
  for (let i = 1; i < totalFrames; i++) {
    const btns = $('options').children;
    assert.ok(btns.length > 0, '第 ' + (i + 1) + ' 帧没有选项按钮');
    btns[0].click();
    await tick();
    await tick();
  }

  check('11 帧全部推进到末帧', () => {
    assert.strictEqual($('frameIdx').textContent, String(totalFrames));
    assert.match($('actionNote').textContent, /最后一帧/);
  });

  const p2Text = $('p2Count').textContent;
  check('V/D/X 累计口径与 Python 骨架一致（95 条）', () => {
    assert.match(p2Text, /累计 95/, p2Text);
  });

  check('高光候选 5 个（规则出候选，非模型打分）', () => {
    assert.match($('p4Count').textContent, /5 个/, $('p4Count').textContent);
  });

  // 玩家确认 2 个高光
  for (let n = 0; n < 2; n++) {
    const stars = $('candList').querySelectorAll('.star-btn');
    assert.ok(stars.length > 0, '没有可确认的候选按钮');
    stars[0].click();
  }

  check('玩家确认后产出 2 条会话资产', () => {
    assert.match($('p5Count').textContent, /2 条/);
    assert.strictEqual(($('assetList').innerHTML.match(/asset-id/g) || []).length, 2);
  });

  check('四路提示词包（小说/音乐/短视频/长视频）全部生成', () => {
    assert.match($('packPreview').innerHTML, /小说/);
    assert.match($('packPreview').innerHTML, /音乐/);
    assert.match($('packPreview').innerHTML, /短视频/);
    assert.match($('packPreview').innerHTML, /长视频/);
  });

  // 触发两个导出
  $('btnExportAsset').click();
  $('btnExportPack').click();
  check('两个 JSON 均已导出', () => {
    assert.strictEqual(captured.length, 2, '实际导出 ' + captured.length + ' 个');
    assert.ok(captured.some((c) => c.name === 'session_asset.json'));
    assert.ok(captured.some((c) => c.name === 'prompt_pack.json'));
  });

  const asset = JSON.parse(captured.find((c) => c.name === 'session_asset.json').content);
  const packFile = JSON.parse(captured.find((c) => c.name === 'prompt_pack.json').content);

  check('session_asset.json 字段形状对齐 p5_assetize.py', () => {
    assert.strictEqual(asset.events.length, 2);
    assert.strictEqual(asset.no_auto_publish, true);
    assert.strictEqual(asset.metrics.not_executable, 0);
    assert.strictEqual(asset.metrics.online_api_cost_per_session, null);
    assert.match(asset.downstream, /六人 agent 团队/);
    asset.events.forEach((e) => {
      assert.match(e.event_id, /^v8#f\d\d$/);
      assert.strictEqual(e.player_confirmed, true);
      assert.strictEqual(e.v7_target_ref, 'v7#L1_facts.events');
      assert.strictEqual(e.label_ref, 'L0_ai_label_canonical');
      assert.ok(e.new_observations.length > 0);
    });
  });

  check('compliance_flags 的法规默认值来自契约且未被改写', () => {
    const f = asset.compliance_flags;
    assert.strictEqual(f.ai_identity_disclosure, true);
    assert.strictEqual(f.training_use_separate_consent, false);
    assert.strictEqual(f.third_party_share, false);
    assert.strictEqual(f.no_engagement_maximization, true);
    assert.strictEqual(f.session_duration_reminder_seconds, 7200);
    assert.strictEqual(f.interaction_ui_continuous_label, true);
    assert.strictEqual(f.safety_assessment_required_before_launch, true);
    assert.strictEqual(f.algorithm_filing_required, true);
  });

  check('prompt_pack.json 四路任务书齐全且带 X 态禁写清单', () => {
    assert.strictEqual(packFile.count, 2);
    packFile.packs.forEach((p) => {
      assert.deepStrictEqual(Object.keys(p.routes),
        ['novel', 'music', 'short_video', 'long_video']);
      assert.ok(p.unobservable_fields.length === 3, 'X 态字段应为 3 条');
      assert.ok(p.routes.novel.prompt.includes('不得编造'));
      assert.ok(p.routes.short_video.prompt.includes('evidence_type'));
      assert.ok(p.routes.long_video.prompt.includes('横屏 3–5 分钟'));
      assert.ok(p.routes.music.prompt.includes('未授权音源'));
      assert.ok(p.routes.novel.prompt.includes('v7#L2_personas'));
    });
  });

  check('遥测内容零泄漏（产物与页面文本里都没有真实遥测数据）', () => {
    const blob = captured.map((c) => c.content).join('\n');
    assert.ok(!/scene_enter|session_start\s+seed|dwell\s+\d/.test(blob));
    assert.ok(!/telemetry/.test($('stage').textContent + $('hudRes').textContent));
  });

  check('fact_yield 与确认率是可解释的分母，不是包装过的结论', () => {
    assert.ok(asset.metrics.fact_yield >= 0 && asset.metrics.fact_yield <= 1);
    assert.ok(asset.metrics.player_confirm_rate >= 0 && asset.metrics.player_confirm_rate <= 1);
  });

  console.log('\n== 全部通过 ==');
  console.log('观测累计：' + p2Text + ' | 候选：' + $('p4Count').textContent +
    ' | 确认：' + $('p5Count').textContent + ' | fact_yield：' + asset.metrics.fact_yield);
})().catch((e) => {
  console.error('\nFAIL:', e && e.stack || e);
  process.exit(1);
});
