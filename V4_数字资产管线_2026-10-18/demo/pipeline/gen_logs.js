/* 生成器：① 一份"人玩"的定稿局（固定选择序列） ② 20 份机器人模拟局
   用法：
     node pipeline/gen_logs.js
   输出：
     data/raw_logs/session_demo.jsonl         ← 下游四产物由它渲染
     data/simulated/sim_01..20.jsonl          ← 用于统计与回归（不用于成稿）
*/
const fs = require('fs');
const path = require('path');
const E = require('../game/engine.js');

const ROOT = path.join(__dirname, '..');
const OUT_RAW = path.join(ROOT, 'data', 'raw_logs');
const OUT_SIM = path.join(ROOT, 'data', 'simulated');
[OUT_RAW, OUT_SIM].forEach(d => fs.mkdirSync(d, { recursive: true }));

const jsonl = log => log.map(e => JSON.stringify(e)).join('\n') + '\n';

/* ---------- ① 定稿局：一个具体玩家的选择序列 ----------
   弧光设计：收留 → 拆马厩（韩七失马）→ 韩七出战（右手废）→ 用尽最后一副药 → 分尽余粮
   这条线把"代价"层层叠加，且每步都留下不可逆事件，供 S3 的戏剧性打分使用。 */
const DEMO_CHOICES = ['open', 'barn', 'fight', 'medicine', 'share'];

function playScripted(choices, seed, playerId, sessionId) {
  const s = E.createGame({ seed, playerId, sessionId });
  for (let i = 0; i < choices.length; i++) {
    let r = E.choose(s, choices[i], 3000 + i * 1800); // 犹豫时长也记录
    if (r && r.pending) r = E.choose(s, choices[i], 0);
    E.next(s);
  }
  return s;
}

const demo = playScripted(DEMO_CHOICES, 20261018, 'p_demo_player', 's_demo_01');
fs.writeFileSync(path.join(OUT_RAW, 'session_demo.jsonl'), jsonl(demo.log), 'utf8');
console.log('[demo] events=%d ending=%s survivors=%s', demo.log.length, demo.ending.id, E.aliveIds(demo).join(','));

/* ---------- 元数据导出（Python 管线的唯一事实来源，避免两处硬编码漂移） ---------- */
const meta = {
  build: E.BUILD,
  title: '七日·柳驿',
  characters: E.CHARS,
  resources: E.RES_META,
  nodes: E.NODES.map(n => ({
    id: n.id, day: n.day, title: n.title, text: n.text,
    options: n.options.map(o => ({ id: o.id, label: o.label, hint: o.hint, irreversible: o.irreversible || [], has_roll: !!o.roll }))
  }))
};
fs.writeFileSync(path.join(ROOT, 'data', 'game_meta.json'), JSON.stringify(meta, null, 2), 'utf8');
console.log('[meta] characters=%d nodes=%d', Object.keys(E.CHARS).length, E.NODES.length);

/* ---------- ② 20 份模拟局 ---------- */
const POLICIES = ['kind', 'hard', 'safe', 'random'];
let n = 0;
const summary = [];
for (let i = 0; i < 20; i++) {
  const policy = POLICIES[i % POLICIES.length];
  const seed = 9000 + i * 137;
  const s = E.createGame({ seed, playerId: 'p_bot_' + String(i + 1).padStart(2, '0'), sessionId: 's_sim_' + String(i + 1).padStart(2, '0'), policy });
  let guard = 0;
  while (!s.ended && guard++ < 12) {
    const oid = E.botChoose(s, policy);
    let r = E.choose(s, oid, 800 + Math.floor(s.rng() * 4000));
    if (r && r.pending) r = E.choose(s, oid, 0);
    E.next(s);
  }
  fs.writeFileSync(path.join(OUT_SIM, 'sim_' + String(i + 1).padStart(2, '0') + '.jsonl'), jsonl(s.log), 'utf8');
  summary.push({ session: s.sessionId, policy, seed, events: s.log.length, ending: s.ending.id, dead: Object.keys(s.chars).filter(k => !s.chars[k].alive).length });
  n++;
}
fs.writeFileSync(path.join(OUT_SIM, '_summary.json'), JSON.stringify(summary, null, 2), 'utf8');
console.log('[sim] %d sessions written', n);
const dist = summary.reduce((a, x) => { a[x.ending] = (a[x.ending] || 0) + 1; return a; }, {});
console.log('[sim] ending distribution:', JSON.stringify(dist));
