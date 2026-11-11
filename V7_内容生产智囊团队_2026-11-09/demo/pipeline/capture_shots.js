/* 用 Chrome 无头浏览器抓《七日·柳驿》的真实屏幕快照
 *
 * 与 V5/exp/capture_frames.js 的区别：
 *   V5 版本 —— 用最小 DOM 桩跑引擎，抽出的是【文字】（stage/options/hud），不是像素。
 *   本版本 —— 真的开一个 Chrome，把同一局（open→barn→fight→medicine→share）点完，
 *              每一帧都用 Page.captureScreenshot 存成【真实 PNG】。
 *
 * 为什么需要真实像素：
 *   S2 的「视觉转文字」必须有真图才能喂给视觉模型（live 模式）。
 *   fixture 模式虽然用 V5 已有的字段矩阵结果，但也要用真帧做回放，
 *   否则「截图 → 文字」这一步在 demo 里就是空的。
 *
 * 同时把每帧的 DOM 文字一并抓出来（Runtime.evaluate），
 * 供 fixture 模式做「视觉转文字」的确定性实现使用。
 *
 * 用法：
 *   node pipeline/capture_shots.js --out ../frames --seed 20261018
 *   可选：--url <file url>  --port <端口>  --keep-console（保留右侧遥测流面板）
 */
const fs = require('fs');
const path = require('path');
const http = require('http');
const { spawn } = require('child_process');

const HERE = __dirname;
const DEMO = path.join(HERE, '..', '..', '..', 'V4_数字资产管线_2026-10-18', 'demo');
const DEFAULT_URL = 'file:///' + path.join(DEMO, 'game', 'liuyi.html').replace(/\\/g, '/');

// 与 V4 定稿局、V5 frames.json 完全一致的决策序列
const SCRIPT = ['open', 'barn', 'fight', 'medicine', 'share'];

// Chrome 可执行文件候选（按优先级）
const CHROME_CANDIDATES = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
];

/* ---------------- 参数 ---------------- */
function parseArgs(argv) {
  const a = { out: path.join(HERE, '..', 'frames'), seed: '20261018', url: DEFAULT_URL, port: 0, keepConsole: false };
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--out') a.out = path.resolve(argv[++i]);
    else if (k === '--url') a.url = argv[++i];
    else if (k === '--seed') a.seed = argv[++i];
    else if (k === '--port') a.port = parseInt(argv[++i], 10);
    else if (k === '--keep-console') a.keepConsole = true;
  }
  return a;
}
const ARGS = parseArgs(process.argv);

/* ---------------- 小工具 ---------------- */
function findChrome() {
  for (const c of CHROME_CANDIDATES) if (fs.existsSync(c)) return c;
  throw new Error('找不到 Chrome/Edge，请改用 --chrome 参数指定路径');
}
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }
function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, res => { let d = ''; res.on('data', c => d += c); res.on('end', () => resolve(d)); }).on('error', reject);
  });
}
/** Chrome 新版要求 PUT /json/new?url= */
function httpPut(url) {
  return new Promise((resolve, reject) => {
    const u = new URL(url);
    const req = http.request({ hostname: u.hostname, port: u.port, path: u.pathname + u.search, method: 'PUT' },
      res => { let d = ''; res.on('data', c => d += c); res.on('end', () => resolve(d)); });
    req.on('error', reject); req.end();
  });
}

/* ---------------- 极简 CDP 客户端 ---------------- */
class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.ready = new Promise((res, rej) => {
      this.ws.onopen = res;
      this.ws.onerror = e => rej(new Error('CDP WebSocket 连接失败'));
    });
    this.ws.onmessage = ev => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
      }
    };
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
      setTimeout(() => {
        if (this.pending.has(id)) { this.pending.delete(id); reject(new Error('CDP 超时: ' + method)); }
      }, 30000);
    });
  }
  /** 在页面里执行表达式并取回 JSON 值 */
  async eval(expr) {
    const r = await this.send('Runtime.evaluate', {
      expression: expr, returnByValue: true, awaitPromise: true,
    });
    if (r.exceptionDetails) throw new Error('页面异常: ' + JSON.stringify(r.exceptionDetails.exception));
    return r.result.value;
  }
  close() { try { this.ws.close(); } catch (e) { /* 已关闭 */ } }
}

/* ---------------- 主流程 ---------------- */
async function main() {
  fs.mkdirSync(ARGS.out, { recursive: true });
  const chrome = findChrome();
  const port = ARGS.port || (9200 + Math.floor(Math.random() * 500));
  const profile = path.join(require('os').tmpdir(), 'liuyi_cdp_' + port);

  console.log('[capture] Chrome: ' + chrome);
  console.log('[capture] 端口 %d，输出 %s', port, ARGS.out);

  const proc = spawn(chrome, [
    '--headless=new', '--disable-gpu', '--no-sandbox', '--hide-scrollbars',
    '--force-device-scale-factor=1', '--window-size=1280,900',
    '--user-data-dir=' + profile,
    '--remote-debugging-port=' + port,
    '--allow-file-access-from-files',
    'about:blank',
  ], { stdio: 'ignore' });

  let cdp = null;
  try {
    // 等 Chrome 起来
    let ver = null;
    for (let i = 0; i < 40; i++) {
      try { ver = await httpGet('http://127.0.0.1:' + port + '/json/version'); break; }
      catch (e) { await sleep(250); }
    }
    if (!ver) throw new Error('Chrome 调试端口未就绪');

    // 开一个新标签页并连上
    const target = JSON.parse(await httpPut('http://127.0.0.1:' + port + '/json/new?' + encodeURIComponent(ARGS.url)));
    cdp = new CDP(target.webSocketDebuggerUrl);
    await cdp.ready;
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');

    // 等页面加载完
    for (let i = 0; i < 40; i++) {
      const ready = await cdp.eval('document.readyState === "complete" && !!document.getElementById("choices")');
      if (ready) break;
      await sleep(250);
    }
    await sleep(400);

    // 固定随机种子 → 与 V4 定稿局（session_demo.jsonl）同源
    await cdp.eval('start(' + ARGS.seed + ')');
    await sleep(500);

    // 隐藏右栏遥测流：真实玩家看不到这块面板（V5 §严格版要求剔除）
    if (!ARGS.keepConsole) {
      await cdp.eval(`
        (function(){
          var cards = document.querySelectorAll('.side .card');
          for (var i=0;i<cards.length;i++){
            var h = cards[i].querySelector('h3');
            if (h && h.textContent.indexOf('遥') >= 0) cards[i].style.display = 'none';
          }
          var side = document.querySelector('.side');
          if (side) side.style.gridColumn = '1 / -1';
          document.querySelector('.app').style.gridTemplateColumns = '1fr';
          return true;
        })()
      `);
      await sleep(300);
    }

    const frames = [];
    let idx = 0;

    /** 抓一帧：截图 + DOM 文字 */
    async function shot(phase) {
      const file = path.join(ARGS.out, `frame_${String(idx).padStart(2, '0')}_${phase}.png`);
      const r = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
      fs.writeFileSync(file, Buffer.from(r.data, 'base64'));

      const dom = await cdp.eval(`(function(){
        function txt(el){ return el ? (el.innerText || el.textContent || '').trim() : ''; }
        var stage = document.getElementById('stage');
        var choices = document.getElementById('choices');
        var opts = choices ? Array.prototype.slice.call(choices.querySelectorAll('.btn')) : [];
        // 记下叙事区（stage）的位置：做竖屏视频时要把这一块单独裁出来放大，
        // 否则整个 16:9 的界面缩到竖屏里，叙事文字根本看不清。
        var r = stage ? stage.getBoundingClientRect() : null;
        return {
          day_label: txt(document.getElementById('dayLabel')),
          stage_text: txt(stage),
          stage_html: stage ? stage.innerHTML : '',
          stage_rect: r ? {x: Math.round(r.x), y: Math.round(r.y),
                           w: Math.round(r.width), h: Math.round(r.height)} : null,
          options: opts.map(function(b){
            var s = b.querySelector('span'), h = b.querySelector('.hint');
            return { label: s ? s.textContent.trim() : '', hint: h ? h.textContent.trim() : '' };
          }),
          hud_res: txt(document.getElementById('resBox')),
          hud_rel: txt(document.getElementById('relBox')),
          console_text: txt(document.getElementById('console'))
        };
      })()`);

      frames.push({
        index: idx, phase: phase, file: path.basename(file),
        day_label: dom.day_label, stage_text: dom.stage_text,
        stage_rect: dom.stage_rect,
        options: dom.options, hud_res: dom.hud_res, hud_rel: dom.hud_rel,
      });
      console.log('  帧 ' + String(idx).padStart(2,'0') + ' ' + phase.padEnd(6) + ' -> ' + path.basename(file));
      idx++;
    }

    while (idx < 40) {
      const st = await cdp.eval(`(function(){
        var stage = document.getElementById('stage');
        var cont = document.getElementById('cont');
        var choices = document.getElementById('choices');
        var opts = choices ? choices.querySelectorAll('.btn') : [];
        var ending = stage && stage.innerHTML.indexOf('class="ending"') >= 0;
        // 注意：S 是 inline script 里的 let 绑定，不挂在 window 上，只能直接取
        var day = (typeof S !== 'undefined' && S) ? S.day : null;
        var node = (typeof LiuyiEngine !== 'undefined' && day) ? LiuyiEngine.NODES[day-1] : null;
        return {
          ending: ending, hasCont: !!(cont && cont.onclick),
          optCount: opts.length,
          day: day, node: node ? node.id : null,
          labels: Array.prototype.slice.call(opts).map(function(b){
            var s=b.querySelector('span'); return s ? s.textContent.trim() : ''; })
        };
      })()`);

      if (st.ending) { await shot('ending'); break; }
      if (st.hasCont) {
        await shot('result');
        await cdp.eval('document.getElementById("cont").click()');
        await sleep(400);
        continue;
      }
      if (!st.optCount) { console.log('  !! 流程中断于 day ' + st.day); break; }

      await shot('choice');
      // 按 SCRIPT 找到目标选项的序号
      const target = SCRIPT[st.day - 1];
      const want = await cdp.eval(`(function(){
        var node = LiuyiEngine.NODES[S.day - 1];
        var opts = node.options.map(function(o){ return o.id; });
        return opts.indexOf(${JSON.stringify(target)});
      })()`);
      await cdp.eval(`(function(){
        var opts = document.getElementById('choices').querySelectorAll('.btn');
        if (!opts[${want}]) throw new Error('找不到第 ${want} 个选项（目标 ${target}）');
        opts[${want}].click();
      })()`);
      await sleep(400);
    }

    // 抓真实日志（与截图同一局）
    const log = await cdp.eval('JSON.stringify(S.log)');
    const parsed = JSON.parse(log);
    // 补 eid：与 V4 demo/pipeline/run_all.py 的命名约定一致（<session>#<ts 三位数>），
    // 这样产物里的 event_id 引用才能和 NAP 里已有的 demo#NNN 对上。
    parsed.forEach(e => { e.eid = 'demo#' + String(e.ts).padStart(3, '0'); });

    const meta = {
      generated_at: new Date().toISOString(),
      source: 'Chrome 无头浏览器真实渲染（Page.captureScreenshot）',
      url: ARGS.url, seed: ARGS.seed,
      script: SCRIPT,
      decisions: parsed.filter(e => e.event_type === 'decision').map(e => e.context.option),
      frame_count: frames.length,
      event_count: parsed.length,
      keep_console_panel: ARGS.keepConsole,
      note: '每帧 = 真实 PNG + 同帧 DOM 文字；DOM 文字供 fixture 模式的视觉转文字使用',
    };
    fs.writeFileSync(path.join(ARGS.out, 'frames.json'), JSON.stringify({ meta, frames, log: parsed }, null, 1), 'utf8');
    console.log('[capture] 决策序列: %s', meta.decisions.join(' → '));
    console.log('[capture] 帧数 %d，日志事件 %d', meta.frame_count, meta.event_count);
    console.log('[capture] → %s', path.join(ARGS.out, 'frames.json'));
  } finally {
    if (cdp) cdp.close();
    proc.kill();
  }
}

main().catch(e => { console.error('[capture] 失败: ' + e.message); console.error(e.stack); process.exit(1); });
