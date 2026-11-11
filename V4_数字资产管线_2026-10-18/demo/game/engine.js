/* ============================================================
   《七日·柳驿》v0.1.0 —— 游戏引擎 + 遥测发射器
   同一份引擎，两种用法：
     浏览器：window.LiuyiEngine
     Node  ：require('./engine.js')
   设计约束（来自 02_项目设计书.md S0）：
     - 记录"决策点"，不只记录"结果"
     - 最小字段集：ts / player_id / session_id / event_type / context / build_version
     - 每帧内容一律聚合，不产生逐帧事件
   ============================================================ */
(function (root, factory) {
  if (typeof module !== 'undefined' && module.exports) module.exports = factory();
  else root.LiuyiEngine = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const BUILD = '0.1.0';

  /* ---------- 0. 角色（含 invariants：后续 S6 回归测试的断言来源） ---------- */
  const CHARS = {
    hanqi: {
      id: 'hanqi', name: '韩七', age: 52, role: '驿卒',
      traits: ['寡言', '护短', '不信外人'],
      invariants: ['左手小指断了一截', '从不主动说"对不起"', '一句话不超过十五个字'],
      address: { liuniang: '柳先生', ashi: '小子', player: '驿丞' },
      voice: { rate: '慢', timbre: '沙' }
    },
    liuniang: {
      id: 'liuniang', name: '柳娘', age: 34, role: '随驿医女',
      traits: ['仁心', '记仇', '算得清'],
      invariants: ['称阿石为"石头"', '救人不问代价，但事后一定讨回来', '从不饮酒'],
      address: { hanqi: '韩爷', ashi: '石头', player: '驿丞' },
      voice: { rate: '稳', timbre: '清' }
    },
    ashi: {
      id: 'ashi', name: '阿石', age: 16, role: '马夫学徒',
      traits: ['胆大', '想被认可', '怕黑'],
      invariants: ['口癖"我能行"', '紧张时摸后颈', '从不在人前哭'],
      address: { hanqi: '七叔', liuniang: '柳姨', player: '驿丞' },
      voice: { rate: '快', timbre: '亮' }
    }
  };

  const RES_META = {
    grain: { label: '粮', max: 12 },
    wood: { label: '柴', max: 12 },
    med: { label: '药', max: 6 },
    morale: { label: '人心', max: 12 }
  };

  const PAIRS = [['hanqi', 'liuniang'], ['hanqi', 'ashi'], ['liuniang', 'ashi']];
  const rk = (a, b) => [a, b].sort().join('|');

  /* ---------- 1. 随机（可复现） ---------- */
  function lcg(seed) {
    let s = seed >>> 0;
    return function () {
      s = (s * 1664525 + 1013904223) >>> 0;
      return s / 4294967296;
    };
  }

  /* ---------- 2. 剧本节点 ---------- */
  const NODES = [
    {
      id: 'd1_knock', day: 1, title: '第一夜 · 叩门',
      text: '雪从午后就没停。驿站的窗纸被风顶得一下一下往里鼓。\n' +
        '入夜时，门外响起三下敲门声，很轻，像怕吵到人。韩七按住门闩没动，柳娘已经站起来了。\n' +
        '门外是一家三口。男人怀里抱着孩子，女人的手已经冻成了青紫色。他们说只要一夜，天亮就走。',
      options: [
        {
          id: 'open', label: '开门，把人让进来', hint: '粮 −3　人心 +1',
          eff: { grain: -3, morale: 1 },
          rel: { [rk('hanqi', 'liuniang')]: -2, [rk('liuniang', 'ashi')]: 1 },
          outcome: '门开了。热气扑出去，那女人当场跪在门槛上。韩七没让开，缩到灶边，一整夜没说话。',
          say: [{ who: 'hanqi', line: '驿丞，粮不够。' }]
        },
        {
          id: 'shut', label: '闭门，装作没听见', hint: '人心 −2　柳娘 −2',
          eff: { morale: -2 },
          rel: { [rk('hanqi', 'liuniang')]: 1, [rk('liuniang', 'ashi')]: -1 },
          irreversible: ['门外三人在当夜冻毙'],
          outcome: '敲门声停了。后半夜又响过一次，比第一次更轻，然后就没有了。柳娘坐在药柜前，一直坐到天亮。',
          say: [{ who: 'liuniang', line: '我记着这一夜。' }, { who: 'hanqi', line: '记着吧。' }]
        },
        {
          id: 'half', label: '给半袋粮，不开门', hint: '粮 −1.5　柳娘 +1',
          eff: { grain: -1.5 },
          rel: { [rk('hanqi', 'liuniang')]: -1 },
          outcome: '你把粮袋从门缝塞出去。男人接了，说了句什么，被风刮散了。天亮时门外只剩一圈被踩实的雪。',
          say: [{ who: 'ashi', line: '他们走了吗？' }]
        }
      ]
    },
    {
      id: 'd2_wood', day: 2, title: '第二日 · 柴',
      text: '柴堆见底了。按这个烧法，撑不到雪停。\n' +
        '马厩的横梁是干的，拆下来能烧三天。那是韩七亲手搭的，也是驿站唯一还拴着的一匹老马的所在。\n' +
        '柳娘说后山有枯枝，但雪深及膝，来回要两个时辰。阿石已经把绳子往肩上套了。',
      options: [
        {
          id: 'barn', label: '拆马厩', hint: '柴 +4　韩七 −3',
          eff: { wood: 4 },
          rel: { [rk('hanqi', 'liuniang')]: -1, [rk('hanqi', 'ashi')]: -2 },
          irreversible: ['马厩被拆，老马当夜冻死'],
          outcome: '韩七自己动的手。他一斧一斧把横梁劈开，劈完蹲在空地上抽了半宿的烟。老马是第二天早上硬掉的。',
          say: [{ who: 'hanqi', line: '梁是我搭的。我拆。' }, { who: 'ashi', line: '七叔……' }]
        },
        {
          id: 'hill', label: '让阿石上山', hint: '柴 +3　风险：受伤',
          eff: { wood: 3 },
          roll: { p: 0.55, eff: { med: -1 }, rel: { [rk('hanqi', 'ashi')]: -2, [rk('liuniang', 'ashi')]: -1 }, outcome: '阿石是天黑透了才回来的，拖回来两捆枯枝，右腿从膝盖往下全湿了，冻得没了知觉。他站在门口先说了一句："我能行。"然后才倒下去。', tag: 'ashi_frostbite' },
          rel: { [rk('liuniang', 'ashi')]: 1 },
          outcome: '阿石来回跑了三趟，柴堆比预想的还高。他把绳子解开的时候，手抖得系不上扣，但还是笑着。'
        },
        {
          id: 'burn', label: '烧书和旧家具', hint: '柴 +2　柳娘 −1　人心 −1',
          eff: { wood: 2, morale: -1 },
          rel: { [rk('liuniang', 'ashi')]: -1 },
          irreversible: ['《千金方》残卷焚毁'],
          outcome: '火苗舔到书页的时候，柳娘伸手拨了一下，没拨出来。她看着那卷书烧完，把灰扫进灶膛，一句话没说。',
          say: [{ who: 'liuniang', line: '那是最后一本。' }]
        }
      ]
    },
    {
      id: 'd3_wolves', day: 3, title: '第三夜 · 狼',
      text: '雪把山里的东西都逼下来了。\n' +
        '亥时，外栏的马灯被撞翻。十几对绿点亮在雪里，不远，也不近，就那么看着。\n' +
        '韩七把刀从梁上取下来了。他的手今年冬天一直在抖。',
      options: [
        {
          id: 'fight', label: '让韩七出去', hint: '人心 +2　韩七 受伤',
          eff: { morale: 2 },
          rel: { [rk('hanqi', 'ashi')]: 2, [rk('hanqi', 'liuniang')]: 1 },
          irreversible: ['韩七右手筋被咬断，此后不能再拉弓'],
          outcome: '他出去了四十分钟。回来的时候刀是红的，右手垂着，血顺着袖口往下滴。狼退了。他进门第一句话是问火还在不在。',
          say: [{ who: 'hanqi', line: '火别灭。' }, { who: 'ashi', line: '七叔你的手——' }]
        },
        {
          id: 'guard', label: '全员守夜，不出去', hint: '柴 −2　人心 −1',
          eff: { wood: -2, morale: -1 },
          rel: { [rk('hanqi', 'liuniang')]: 1 },
          outcome: '四个人守到天亮，火不敢停。狼在外栏转到寅时才散。第二天谁都没力气说话，柴却少了一小半。'
        },
        {
          id: 'giveup', label: '弃外栏，缩进内院', hint: '粮 −1　柴 −1　人心 −1',
          eff: { grain: -1, wood: -1, morale: -1 },
          irreversible: ['外栏草料与半扇腌肉被啃食殆尽'],
          outcome: '外栏的东西一夜之间没了。雪地上全是爪印和撕开的木片。你站在门口看了很久，没让人出去捡。'
        }
      ]
    },
    {
      id: 'd4_fever', day: 4, title: '第四日 · 热',
      text: '阿石烧起来了。不是冻伤的那种烧，是从骨头里往外透的热。\n' +
        '柳娘摸了脉，说还有救，但要用人参和附子——药箱里只剩最后一份。\n' +
        '韩七说他有偏方，他娘当年用过。柳娘说那方子会死人。两个人都看着你。',
      options: [
        {
          id: 'medicine', label: '用掉最后一副药', hint: '药 −3（归零）　柳娘 +2',
          eff: { med: -3 },
          rel: { [rk('liuniang', 'ashi')]: 2, [rk('hanqi', 'liuniang')]: -1 },
          irreversible: ['药箱从此是空的'],
          outcome: '药下去两个时辰，热退了一点。柳娘守到天亮，把空药箱擦了一遍又一遍。她说：以后谁再病，就只能看着了。',
          say: [{ who: 'liuniang', line: '石头，睁眼。' }]
        },
        {
          id: 'endure', label: '硬熬，看他自己', hint: '风险：阿石可能死',
          eff: { morale: -1 },
          rel: { [rk('hanqi', 'liuniang')]: -1, [rk('liuniang', 'ashi')]: -1 },
          roll: { p: 0.4, eff: {}, rel: {}, outcome: '寅时三刻，阿石没熬过去。天亮时柳娘替他合上眼，手在他后颈上按了一下——那是他紧张时的动作，她学着他的样子做的。', tag: 'ashi_dead', kill: 'ashi' },
          outcome: '阿石烧了一整夜，天亮时出了一身透汗，人瘦了一圈，睁眼第一句还是那句"我能行"。柳娘转过身去，很久没回头。'
        },
        {
          id: 'folk', label: '用韩七的偏方', hint: '韩七 −2　60% 有效',
          eff: {},
          rel: { [rk('hanqi', 'liuniang')]: -2, [rk('hanqi', 'ashi')]: 2 },
          roll: {
            // p 是「失败」概率：60% 有效 ⇒ p = 0.4
            p: 0.4, eff: {}, rel: {},
            outcome: '偏方没管用，阿石开始抽搐。柳娘把他按在床上，用雪擦他的胸口。韩七站在门外，一句一句地重复"是我的错"——那是他这辈子第一次认错。',
            tag: 'folk_fails',
            say: [{ who: 'hanqi', line: '……是我的错。' }]
          },
          outcome: '偏方居然管用。阿石半夜退了热。韩七蹲在门口抽了半宿烟，天亮才说了一句："我娘就是用这个救的我。"'
        }
      ]
    },
    {
      id: 'd5_last', day: 5, title: '第五夜 · 分粮',
      text: '雪小了。按老人的说法，明天午时前后能开出一条路。\n' +
        '粮袋倒过来，还能抖出小半升。四个人，一天。\n' +
        '墙角那袋麦种你没动过——那是明年春天的全部指望。',
      options: [
        {
          id: 'share', label: '把余粮全煮了', hint: '粮 −3　人心 +3',
          eff: { grain: -3, morale: 3 },
          rel: { [rk('hanqi', 'liuniang')]: 1, [rk('hanqi', 'ashi')]: 1, [rk('liuniang', 'ashi')]: 1 },
          outcome: '一锅稀得能照见人影的粥，四个人分着喝了。韩七把自己碗里的稠的拨给阿石，被柳娘看见了，她没说话，把自己碗里的也拨了过去。',
          say: [{ who: 'ashi', line: '明年还来吗？' }, { who: 'hanqi', line: '来。' }]
        },
        {
          id: 'seed', label: '保住麦种，饿一夜', hint: '人心 −2　粮 +2（留种）',
          eff: { grain: 2, morale: -2 },
          irreversible: ['麦种被保下，代价是这一夜所有人空腹'],
          outcome: '你把麦种袋子挪到最里侧，用身体压着睡。夜里没人说话。阿石饿得啃了两口雪。天亮时韩七说了一句：明年有的种，就有得吃。',
          say: [{ who: 'hanqi', line: '有种子，就还有明年。' }]
        },
        {
          id: 'leave', label: '自己走，把粮留下', hint: '不可逆：你离开驿站',
          eff: { morale: 1 },
          irreversible: ['驿丞独自离驿，此后再未回来'],
          outcome: '你把粮袋放在桌上，推门进了雪里。走了半里，回头看见驿站还亮着一盏灯。你没再回头。',
          say: [{ who: 'ashi', line: '驿丞——' }]
        }
      ]
    }
  ];

  /* ---------- 3. 事件发射 ---------- */
  function makeLogger(state) {
    return function log(event_type, context, extra) {
      const e = {
        ts: state.clock++,
        player_id: state.playerId,
        session_id: state.sessionId,
        event_type: event_type,
        context: context || {},
        build_version: BUILD
      };
      if (extra) for (const k in extra) e[k] = extra[k];
      state.log.push(e);
      return e;
    };
  }

  /* ---------- 4. 状态 ---------- */
  function createGame(opts) {
    opts = opts || {};
    const seed = opts.seed != null ? opts.seed : (Date.now() % 2147483647);
    const state = {
      build: BUILD,
      seed: seed,
      playerId: opts.playerId || ('p_' + Math.abs(seed).toString(36)),
      sessionId: opts.sessionId || ('s_' + Math.abs(seed).toString(36) + '_' + Math.floor(Math.random() * 1e6).toString(36)),
      clock: 0,
      day: 1,
      nodeIdx: 0,
      res: { grain: 8, wood: 7, med: 3, morale: 5 },
      rel: {},
      chars: {},
      flags: {},
      log: [],
      history: [],
      ended: false,
      ending: null,
      pending: null
    };
    PAIRS.forEach(p => { state.rel[rk(p[0], p[1])] = p[0] === 'liuniang' && p[1] === 'ashi' ? 2 : (p[0] === 'hanqi' && p[1] === 'liuniang' ? 1 : 0); });
    Object.keys(CHARS).forEach(id => { state.chars[id] = { alive: true, injuries: [], left: false }; });

    state.rng = lcg(seed);
    state.log_ = makeLogger(state);

    state.log_('session_start', {
      seed: seed,
      policy: opts.policy || 'human',
      initial_state: { res: { ...state.res }, rel: { ...state.rel } }
    });
    state.log_('scene_enter', { day: 1, node: NODES[0].id, node_title: NODES[0].title, alive: aliveIds(state) });
    return state;
  }

  function aliveIds(s) { return Object.keys(s.chars).filter(k => s.chars[k].alive && !s.chars[k].left); }
  const nodeOf = s => NODES[s.nodeIdx];

  function clampRes(s) {
    for (const k in RES_META) {
      if (s.res[k] < 0) s.res[k] = 0;
      if (s.res[k] > RES_META[k].max) s.res[k] = RES_META[k].max;
    }
    for (const k in s.rel) { if (s.rel[k] > 5) s.rel[k] = 5; if (s.rel[k] < -5) s.rel[k] = -5; }
  }

  /* ---------- 5. 决策 ---------- */
  function choose(s, optionId, dwellMs) {
    if (s.ended) return null;
    if (s.pending) return resolvePending(s, s.pending.optionId, dwellMs);
    const node = nodeOf(s);
    const opt = node.options.find(o => o.id === optionId);
    if (!opt) return null;

    const stateBefore = { res: { ...s.res }, rel: { ...s.rel }, day: s.day };
    // 记录"决策点"：可见选项 + 当时的处境 + 犹豫时长
    s.log_('decision', {
      node: node.id,
      day: s.day,
      option: opt.id,
      option_label: opt.label,
      options_visible: node.options.map(o => ({ id: o.id, hint: o.hint })),
      state_before: stateBefore,
      dwell_ms: dwellMs || 0,
      alive: aliveIds(s),
      prior_decisions: s.history.map(h => h.option)
    });

    applyEffects(s, opt, node, 'main');

    // 有 roll 的走分支
    if (opt.roll) {
      const success = s.rng() >= opt.roll.p; // p = 失败概率
      if (!success) {
        s.pending = { optionId: opt.id, node: node.id, stateBefore: stateBefore, branch: 'fail', opt: opt };
        const r = opt.roll;
        s.log_('roll', { node: node.id, option: opt.id, threshold: opt.roll.p, roll: +s.rng().toFixed(4), result: 'fail', tag: r.tag || null });
        if (r.eff) applyRes(s, r.eff, 'roll_fail');
        if (r.rel) applyRel(s, r.rel, 'roll_fail');
        if (r.say) r.say.forEach(x => s.log_('dialogue', { character: x.who, line: x.line, node: node.id }, { text: x.line }));
        if (r.kill) { s.chars[r.kill].alive = false; s.log_('character_end', { character: r.kill, status: 'dead', cause: r.tag || 'illness', day: s.day }, { irreversible: true }); }
        s.log_('outcome', { node: node.id, option: opt.id, branch: 'fail', text: r.outcome, severity: 'negative', turn: true });
        s.pending.text = r.outcome;
        return { outcome: r.outcome, branch: 'fail', node: node, option: opt, pending: true };
      } else {
        s.log_('roll', { node: node.id, option: opt.id, threshold: opt.roll.p, roll: +s.rng().toFixed(4), result: 'pass', tag: opt.roll.tagPass || null });
      }
    }

    if (opt.outcome) s.log_('outcome', { node: node.id, option: opt.id, branch: 'main', text: opt.outcome, severity: opt.severity || 'neutral', turn: false });
    (opt.say || []).forEach(x => s.log_('dialogue', { character: x.who, line: x.line, node: node.id }, { text: x.line }));
    (opt.irreversible || []).forEach(x => s.log_('irreversible', { what: x, node: node.id, day: s.day }, { irreversible: true }));

    s.history.push({ day: node.day, node: node.id, option: opt.id, label: opt.label, stateBefore: stateBefore, resAfter: { ...s.res }, relAfter: { ...s.rel } });
    return { outcome: opt.outcome, branch: 'main', node: node, option: opt, pending: false };
  }

  function resolvePending(s, optionId, dwellMs) {
    const p = s.pending;
    s.pending = null;
    const node = NODES[s.nodeIdx];
    const opt = p.opt;
    if (opt.say) opt.say.forEach(x => s.log_('dialogue', { character: x.who, line: x.line, node: node.id }, { text: x.line }));
    s.history.push({ day: node.day, node: node.id, option: opt.id, label: opt.label, stateBefore: p.stateBefore, resAfter: { ...s.res }, relAfter: { ...s.rel } });
    return { outcome: p.text, branch: p.branch, node: node, option: opt, pending: false, resolved: true };
  }

  function applyEffects(s, opt, node, phase) {
    if (opt.eff) applyRes(s, opt.eff, phase);
    if (opt.rel) applyRel(s, opt.rel, phase);
    if (opt.flags) for (const k in opt.flags) s.flags[k] = opt.flags[k];
  }

  function applyRes(s, eff, reason) {
    for (const k in eff) {
      const before = s.res[k];
      s.res[k] += eff[k];
      clampRes(s);
      s.log_('state_change', {
        key: k, label: RES_META[k].label, delta: eff[k],
        before: before, after: s.res[k], reason: reason
      });
    }
  }

  function applyRel(s, rel, reason) {
    for (const k in rel) {
      const before = s.rel[k];
      s.rel[k] += rel[k];
      clampRes(s);
      const [a, b] = k.split('|');
      s.log_('relation_change', {
        a: a, b: b, delta: rel[k], before: before, after: s.rel[k],
        flipped: (before > 0 && s.rel[k] <= 0) || (before < 0 && s.rel[k] >= 0) || (before === 0 && s.rel[k] !== 0),
        reason: reason
      });
    }
  }

  /* ---------- 6. 推进 / 结局 ---------- */
  function next(s) {
    if (s.ended) return { ended: true, ending: s.ending };
    s.nodeIdx++;
    if (s.nodeIdx >= NODES.length) return endGame(s);
    s.day = NODES[s.nodeIdx].day;
    s.log_('scene_enter', { day: s.day, node: nodeOf(s).id, node_title: nodeOf(s).title, alive: aliveIds(s) });
    return { ended: false, node: nodeOf(s) };
  }

  function endGame(s) {
    const dead = Object.keys(s.chars).filter(k => !s.chars[k].alive);
    const leftByPlayer = s.history.some(h => h.option === 'leave');
    let id, title, text;
    if (leftByPlayer) {
      id = 'leave';
      title = '独行';
      text = '雪停之后，柳驿的灯亮了三天，然后灭了。有人说在关外见过一个背药箱的女人，带着个瘸腿的小子，还有一个断了手的老兵。没人再见过驿丞。';
    } else if (dead.length >= 2) {
      id = 'lost'; title = '白地';
      text = '开春时有人来柳驿，看见门是开的，灶是冷的。雪化了，露出四面墙，和墙根下四道挨得很近的痕迹。';
    } else if (dead.length === 1) {
      id = 'one_lost'; title = '少一个';
      text = '雪停在第五日的午时。路开出来的时候，走出来的只有三个人。他们没回头，但有一句话谁都没说出口。';
    } else if (s.res.morale >= 7) {
      id = 'warm'; title = '都在';
      text = '四个人一起走出来的。韩七的手废了，阿石瘦得脱了形，柳娘背上的药箱空着。但四个人都还在，这就够了。';
    } else {
      id = 'survive'; title = '过冬';
      text = '雪停了。四个人各自收拾东西，谁也没提这七天的账。路通了，柳驿还要开下去。';
    }
    s.ended = true;
    s.ending = { id, title, text };
    s.log_('session_end', {
      ending: id, ending_title: title,
      days: s.day,
      final_state: { res: { ...s.res }, rel: { ...s.rel } },
      survivors: aliveIds(s),
      dead: dead,
      irreversible_count: s.log.filter(e => e.event_type === 'irreversible').length,
      decision_count: s.history.length
    });
    return { ended: true, ending: s.ending };
  }

  /* ---------- 7. 机器人策略（用于模拟多名玩家） ---------- */
  function botChoose(s, policy) {
    const node = nodeOf(s);
    const opts = node.options;
    const score = (o) => {
      const eff = o.eff || {};
      const relSum = Object.values(o.rel || {}).reduce((a, b) => a + b, 0);
      const cost = -(eff.grain || 0) * 1.0 - (eff.wood || 0) * 0.8 - (eff.med || 0) * 1.2;
      const gain = (eff.morale || 0) * 1.2 + relSum * 0.9;
      const riskPenalty = o.roll ? -6 * o.roll.p : 0;
      switch (policy) {
        case 'kind': return gain * 1.8 + cost * 0.4 + riskPenalty * 0.3;
        case 'hard': return cost * 1.5 + (eff.morale || 0) * 0.2 + relSum * 0.1 + (o.irreversible ? 1.0 : 0);
        case 'safe': return -riskPenalty * 2 + cost * 0.8 + gain * 0.4;
        default: return s.rng() * 10;   // 用引擎种子随机，保证可复现
      }
    };
    let best = opts[0], bs = -1e9;
    for (const o of opts) { const v = score(o); if (v > bs) { bs = v; best = o; } }
    return best.id;
  }

  return {
    BUILD, CHARS, NODES, RES_META,
    createGame, choose, next, nodeOf, aliveIds, botChoose, rk
  };
});
