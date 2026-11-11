/* 在场层 live demo —— P0–P5 的本机可执行实现。
 *
 * 纪律：
 *  1) 所有阈值/条件/法规默认值从 data.js 读（data.js 由 V5/V7/V8 契约生成，非新 owner）。
 *  2) P0 是构造性闸门：契约默认值被改坏，本页拒绝启动，不靠「请注意合规」的提示语。
 *  3) 只读取游戏卡片内的可见文本；telemetry 在 build_data.py 已裁掉，本页拿不到。
 *  4) 陪伴话术默认是规则模板且显式标注「非模型输出」；外部模型接入也必须过 V7 人格校验。
 *  5) 绝不对外发布、不录音、不落盘（无 localStorage / 无 fetch / 无外部资源）。
 */
(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function pad2(n) { return n < 10 ? '0' + n : String(n); }

  var D = window.LIVE_DATA;
  if (!D) {
    document.querySelector('main').innerHTML =
      '<div class="panel"><h2>数据未载入</h2><p>请先跑 build_data.py 生成 data.js。</p></div>';
    return;
  }
  var C = D.contract, P = D.persona, V7 = D.v7_refs;

  /* ---------- 模型接入点 -------------------------------------------------
   * 默认是 null：本机规则模板（诚实标注「非模型输出」）。
   * 要接真模型，在加载本文件之前设置：
   *   window.PresenceModel = { reply: async ({frame, observations, persona}) => "……" };
   * 无论来源，输出都必须过 validateTurn()，违规即拦下、不进入会话资产。
   * 接入前仍须满足：境内已备案模型 / 数据不出境 / 交互数据不默认用于训练 /
   * 上线前安全评估与算法备案。见 README.md。
   */
  window.PresenceModel = window.PresenceModel || {};
  if (typeof window.PresenceModel.reply !== 'function') window.PresenceModel.reply = null;
  var MODEL_SOURCE = window.PresenceModel.reply ? 'external_model' : 'local_rule_template';

  /* ---------- P0：拒绝启动的构造性闸门 --------------------------------- */
  function assertGate() {
    var errs = [], ids = C.conditions.map(function (c) { return c.id; });
    ['C1', 'C2', 'C3', 'C4'].forEach(function (id) {
      if (ids.indexOf(id) < 0) errs.push('缺准入条件 ' + id);
    });
    if (C.highlight_auto_finalize !== false) errs.push('高光 auto_finalize 必须为 false（须玩家确认）');
    var r = C.interaction_data;
    if (r.ai_identity_disclosure !== true) errs.push('AI 身份提示未开启（第18条）');
    if (r.training_use_separate_consent !== false) errs.push('训练单独同意不得默认勾选（第16条）');
    if (r.third_party_share !== false) errs.push('第三方共享未关闭（第16条）');
    if (r.no_engagement_maximization !== true) errs.push('禁止以沉迷为优化目标未开启（第8(5)/10条）');
    if (r.exit_path_required !== true) errs.push('便捷退出未开启（第19条）');
    if (C.interaction_ui_label.required !== true) errs.push('交互界面持续标识未开启（GB 45438-2025 §5.6）');
    if (errs.length) throw new Error(errs.join('；'));
  }

  function fatal(msg) {
    document.querySelector('main').innerHTML =
      '<div class="panel"><div class="panel-head"><span class="p-tag">P0</span> 在场层拒绝启动</div>' +
      '<p class="cand-reason">' + esc(msg) + '</p>' +
      '<p class="panel-note">规则落在会执行它的那一层：契约默认值被改坏，代码直接拒绝出帧。</p></div>';
  }

  /* ---------- 会话状态（仅内存） --------------------------------------- */
  var state = {
    frameIdx: 0, prevRes: {}, observations: [], candidates: [], events: [],
    packs: [], turns: [], playerActions: [], startedAt: Date.now(),
    exited: false, busy: false, activePack: 0, activeRoute: 'novel'
  };

  var X_FIELDS = [
    ['decision.dwell_ms', '画面上没有停留时长'],
    ['decision.option.id', '屏幕只有文案，没有选项 ID'],
    ['irreversible.what', '不可逆的因果细节画面上没有']
  ];
  var RESOURCE_RE = /[｜|](\S+?)[｜|](-?\d+(?:\.\d+)?)/g;

  function parseRes(txt) {
    var out = {}, m;
    RESOURCE_RE.lastIndex = 0;
    while ((m = RESOURCE_RE.exec(txt || '')) !== null) out[m[1]] = parseFloat(m[2]);
    return out;
  }

  /* ---------- P2：从画面文本真解析 V/D/X ------------------------------- */
  function mk(f, field, vdx, confidence, evidence_text) {
    return {
      frame_id: f.id, scope_id: 'scope_live_01', field: field,
      vdx: vdx, confidence: confidence, evidence_text: evidence_text
    };
  }

  function observe(f) {
    var out = [], res = parseRes(f.hud_res), k;
    for (k in res) {
      if (Object.prototype.hasOwnProperty.call(res, k)) {
        out.push(mk(f, 'hud.' + k, 'V', 0.95, k + '=' + res[k] + '（HUD 直读）'));
      }
    }
    out.push(mk(f, 'scene.node', 'V', 0.95,
      'day=' + f.day + ' node=' + f.node + ' phase=' + f.phase + '（叙事区可见）'));
    for (k in res) {
      if (Object.prototype.hasOwnProperty.call(res, k) &&
          Object.prototype.hasOwnProperty.call(state.prevRes, k) &&
          state.prevRes[k] !== res[k]) {
        // V5 §5.3：跨帧推断是「看起来对但错」高发区，置信度压到升级阈值以下
        out.push(mk(f, 'state_change.' + k, 'D', 0.55,
          k + ' ' + state.prevRes[k] + ' -> ' + res[k] + '（前后两帧 HUD 相减）'));
      }
    }
    state.prevRes = res;
    X_FIELDS.forEach(function (pair) {
      out.push(mk(f, pair[0], 'X', 1.0, 'X：' + pair[1]));
    });
    // 构造性校验：每条观测必须含契约要求的全部字段
    var req = C.required_observation_fields;
    out.forEach(function (o) {
      req.forEach(function (k) {
        if (!(k in o)) throw new Error('观测缺字段 ' + k + '（' + o.field + '）');
      });
      if (C.vdx_definition[o.vdx] === undefined) throw new Error('未知 V/D/X 值 ' + o.vdx);
    });
    return out;
  }

  /* ---------- P3：人格契约是硬约束，不是提示语 ------------------------- */
  function templateReply(f, obs) {
    var ds = obs.filter(function (o) { return o.vdx === 'D'; });
    if (ds.length) {
      var k = ds[0].field.split('.')[1] || '数';
      return k + '变了。';
    }
    if (/雪/.test(f.stage || '')) return '雪还没停。';
    if (/火|灯|柴/.test(f.stage || '')) return '火还亮着。';
    return '我在看。';
  }

  function validateTurn(text) {
    var bad = [];
    P.hard_invariants.forEach(function (inv) {
      if (inv.assert_type === 'char_limit' && text.length > inv.threshold) {
        bad.push('句长 ' + text.length + ' > ' + inv.threshold + '（' + inv.text + '）');
      }
      if (inv.assert_type === 'forbidden_word') {
        inv.wordlist.forEach(function (w) {
          if (text.indexOf(w) >= 0) bad.push('命中禁用词「' + w + '」');
        });
      }
    });
    P.banned_claims.forEach(function (c) {
      var head = String(c.claim || '').split('：')[0].trim();
      if (head && text.indexOf(head) >= 0) bad.push('复述被禁性格断言「' + head + '」');
    });
    return bad;
  }

  function getReply(f, obs) {
    var p;
    if (window.PresenceModel.reply) {
      try {
        p = Promise.resolve(window.PresenceModel.reply({
          frame: f, observations: obs, persona: P
        }));
      } catch (e) {
        p = Promise.resolve(templateReply(f, obs));
      }
    } else {
      p = Promise.resolve(templateReply(f, obs));
    }
    return p.then(function (text) {
      if (typeof text !== 'string' || !text.trim()) text = '我在看。';
      var violations = validateTurn(text);
      var blocked = violations.length > 0;
      if (blocked) text = '我在看。';   // 违规话术不进入会话资产
      return { text: text, source: MODEL_SOURCE, violations: violations, blocked: blocked };
    });
  }

  /* ---------- P4：规则只给候选，玩家确认才定稿 ------------------------- */
  function candidateFor(f, obs) {
    var ds = obs.filter(function (o) { return o.vdx === 'D'; });
    if (!ds.length) return null;
    var idx = parseInt(f.id.slice(1), 10);
    var prev = idx > 1 ? 'f' + (idx - 1 < 10 ? '0' : '') + (idx - 1) : f.id;
    return {
      candidate_id: 'hc_' + f.id, frame_id: f.id,
      evidence_frames: [prev, f.id],
      confidence: +(ds.reduce(function (s, o) { return s + o.confidence; }, 0) / ds.length).toFixed(3),
      player_confirmed: false,
      reason: '检测到 ' + ds.length + ' 条 D 态状态变化：' +
              ds.map(function (o) { return o.field; }).join(', '),
      grade: '[待验证] 规则判定，非模型判定'
    };
  }

  /* ---------- P5：只存新观测值 + ref，不复制 V7 契约字段值 ------------- */
  function buildEvent(c, obs) {
    return {
      event_id: 'v8#' + c.frame_id,
      source: 'screen_observation+player_confirm',
      player_confirmed: true,
      evidence_frames: c.evidence_frames.slice(),
      new_observations: obs.map(function (o) {
        return {
          field: o.field, vdx: o.vdx, confidence: o.confidence,
          evidence_text: o.evidence_text
        };
      }),
      v7_target_ref: V7.facts_events,
      evidence_type_ref: 'v7#L5_scene.visual_evidence_schema.evidence_type.enum',
      label_ref: V7.label_canonical_path
    };
  }

  /* ---------- 四路提示词包：给 V7 六人团队的任务书 --------------------- */
  function buildPack(ev, f, c) {
    var V = ev.new_observations.filter(function (o) { return o.vdx === 'V'; });
    var Dd = ev.new_observations.filter(function (o) { return o.vdx === 'D'; });
    var X = ev.new_observations.filter(function (o) { return o.vdx === 'X'; });
    var action = state.playerActions.filter(function (a) { return a.frame_id === f.id; })[0];

    var usable = V.map(function (o) { return '- ' + o.field + '：' + o.evidence_text; }).join('\n');
    var inferred = Dd.length
      ? Dd.map(function (o) {
          return '- ' + o.field + '：' + o.evidence_text + '  [待验证] 跨帧推断，不得当事实写';
        }).join('\n')
      : '- （本帧无跨帧推断）';
    var unobservable = X.map(function (o) { return o.field; }).join('、');

    var material = [
      '场景：' + f.day_label + ' · ' + f.node,
      '画面文本：' + String(f.stage || '').replace(/\n/g, ' / '),
      '可见 HUD：' + String(f.hud_res || '').replace(/\n/g, ' '),
      '关系 HUD：' + String(f.hud_rel || '').replace(/\n/g, ' '),
      '玩家选择：' + (action ? action.option : '（未记录）'),
      '证据帧：' + c.evidence_frames.join(' → '),
      '确认方式：玩家本人在场层点选，非模型打分'
    ].join('\n');

    var charLimit = 15;
    P.hard_invariants.forEach(function (inv) {
      if (inv.assert_type === 'char_limit') charLimit = inv.threshold;
    });

    var common = [
      '【硬约束｜来自 V7 契约，不得绕过】',
      '1. 只使用【可用观测 V】里的值；【跨帧推断 D】标 [待验证]，不得当事实写。',
      '2. 【不可观测 X】画面上没有对应信号，一律不得编造：' + unobservable,
      '3. 人设唯一 owner 是 v7#L2_personas；不要另写角色卡，不要复述 banned_claims。',
      '4. 台词遵守 hard_invariants：一句 ≤ ' + charLimit + ' 字、不使用禁用词。',
      '5. 标识文案唯一 owner 是 ' + V7.label_canonical_path +
        '，不得自行编写，也不得写成「AI 辅助」。',
      '6. 不得引入 v7#L1_facts.canon 之外的不可逆事件。',
      '7. 产物为 AI 生成；交付与发布由玩家本人决定，本管线不自动对外。'
    ].join('\n');

    var head = '【画面素材】\n' + material +
      '\n\n【可用观测 V】\n' + usable +
      '\n\n【跨帧推断 D｜待验证】\n' + inferred +
      '\n\n【不可观测 X｜禁止补写】\n' + unobservable +
      '\n\n' + common;

    var routes = {
      novel: {
        agent: 'narrative-lead',
        deliverable: '200–350 字小说正文 + 逐句「事实出处清单」',
        prompt: '你是 V7 六人团队的叙事层 agent（narrative-lead）。把下面这一幕写成小说正文片段。\n' +
          '输出：一段 200–350 字正文 + 一行「事实出处清单」，逐句标注来自哪条 observation 或哪条 canon event_id。\n' +
          '没有出处的句子不许写；去 AI 味，不用概括性抒情收尾。\n\n' + head
      },
      music: {
        agent: 'audio-lead',
        deliverable: '配乐/音效设计单（情绪、配器、时长、动态、版权来源、需回避的声音）',
        prompt: '你是 V7 六人团队的声音层 agent（audio-lead）。为这一幕做配乐与音效设计，不要写画面外剧情。\n' +
          '情绪标签只能由可见画面推出；素材不得使用未授权音源。\n' +
          '音轨起始语音标识引用 ' + V7.label_canonical_path + ' 的 layer2_audio_prompt，不要自编。\n\n' + head
      },
      short_video: {
        agent: 'visual-director',
        deliverable: '竖屏 15–30 秒分镜表（每镜含 visual_evidence）',
        prompt: '你是 V7 六人团队的影像导演层 agent（visual-director）。竖屏 15–30 秒短视频分镜。\n' +
          '每一镜必须写 visual_evidence：evidence_type ∈ {' + V7.evidence_type_enum.join(' / ') +
          '}、event_ids、visible_cue（画面上可数的物证，不是情绪）、assert_id。\n' +
          '只有 evidence_type=event 能满足 A27；state 只证明代价存在、symbol 只指向未来，均不得冒充。\n' +
          '产物角标引用 ' + V7.label_canonical_path + '.explicit.by_product.video。\n' +
          '形态提醒（V7 商业裁决）：竖屏短版分成 ¥0，只作销售物料，不是收入载体。\n\n' + head
      },
      long_video: {
        agent: 'visual-director',
        deliverable: '横屏 3–5 分钟分镜大纲（含高光前后因果链）',
        prompt: '你是 V7 六人团队的影像导演层 agent（visual-director）。横屏 3–5 分钟长视频分镜大纲。\n' +
          '必须给出「高光前后帧的因果链」，但因果只许由可用观测与已确认事件推导，X 态字段不得补写。\n' +
          '每镜同样要有 visual_evidence 与 evidence_type。\n' +
          '形态提醒（V7 商业裁决）：长版横屏是唯一收入载体；系列 ≥30 分钟才够得着官方激励。\n\n' + head
      }
    };

    return {
      event_id: ev.event_id, frame_id: f.id,
      grade: '[待验证] 本机演示生成的提示词包，尚未经过任何模型生成',
      player_action: action ? action.option : null,
      material: material,
      usable_observations: V.map(function (o) { return { field: o.field, evidence_text: o.evidence_text }; }),
      inferred_observations: Dd.map(function (o) {
        return { field: o.field, evidence_text: o.evidence_text, grade: '[待验证]' };
      }),
      unobservable_fields: X.map(function (o) { return o.field; }),
      v7_refs: {
        persona: 'v7#L2_personas', facts_events: V7.facts_events,
        evidence_type_enum: 'v7#L5_scene.visual_evidence_schema.evidence_type.enum',
        label_canonical: V7.label_canonical_path
      },
      routes: routes,
      compliance: { no_auto_publish: true, label_choice: V7.this_project_choice }
    };
  }

  /* ---------- 导出用资产对象（形状对齐 demo/presence/p5_assetize.py） --- */
  var FLAG_KEYS = [
    'ai_identity_disclosure', 'training_use_separate_consent', 'third_party_share',
    'copy_delete_options_required', 'session_duration_reminder_seconds',
    'minor_intimate_relation_banned', 'exit_path_required',
    'safety_assessment_required_before_launch', 'algorithm_filing_required',
    'no_engagement_maximization'
  ];

  function buildAsset() {
    var flags = {}, r = C.interaction_data;
    FLAG_KEYS.forEach(function (k) { flags[k] = r[k]; });
    flags.interaction_ui_continuous_label = C.interaction_ui_label.required;
    flags.source = C.regulation.name + '（' + C.regulation.effective +
      ' 施行） + GB 45438-2025 §5.6';

    var contributed = state.turns.filter(function (t) { return t.contributed_event; }).length;
    var total = state.turns.length || 1;
    var nCands = state.candidates.length || 1;
    return {
      session_id: 'live_session_' + new Date(state.startedAt).toISOString().replace(/[:.]/g, '-'),
      scope_id: 'scope_live_01',
      mode: 'local_demo',
      grade: '[待验证] 本机交互演示产物，非真实玩家记录',
      events: state.events,
      metrics: {
        fact_yield: +(contributed / total).toFixed(3),
        fact_yield_grade: '[待验证] 本机演示值，不等于真实玩家数据',
        player_confirm_rate: +(state.events.length / nCands).toFixed(3),
        online_api_cost_per_session: null,
        online_api_cost_grade: '[未知·需实测] 未调用任何模型',
        not_executable: 0
      },
      downstream: 'V7 的 S0-S7 离线管线 + 六人 agent 团队（小说/音乐/短视频/长视频）',
      no_auto_publish: true,
      no_auto_publish_reason: '用户级红线：对外行为必须本人先确认',
      compliance_flags: flags
    };
  }

  /* ---------- 渲染 ------------------------------------------------------ */
  function renderP0() {
    $('p0Conditions').innerHTML = C.conditions.map(function (c) {
      return '<div class="cond-row"><span class="cond-id">' + esc(c.id) + ' ✓</span>' +
        '<span>' + esc(c.text) + '</span><span class="cond-lock">锁定 · 不可关</span></div>';
    }).join('');
    $('p0Region').textContent = '窗口区域：' + $('gameWindow').getAttribute('data-region');
    $('p0Status').textContent = 'C1–C4 全通过';
    $('p0Status').className = 'pill pill-green';
  }

  function renderFrame(f) {
    $('dayLabel').textContent = f.day_label || '';
    $('nodeLabel').textContent = f.node || '';
    $('stage').textContent = f.stage || '';
    $('hudRes').textContent = f.hud_res || '';
    $('hudRel').textContent = f.hud_rel || '';
    $('frameIdx').textContent = String(state.frameIdx + 1);

    var box = $('options');
    box.innerHTML = '';
    var isLast = state.frameIdx === D.frames.length - 1;
    var opts = f.options || [];
    if (opts.length) {
      opts.forEach(function (text) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'opt-btn';
        b.textContent = text;
        b.addEventListener('click', function () { advance(text); });
        box.appendChild(b);
      });
    } else if (!isLast) {
      // V5 的 11 帧是 choice / result 交替：结算帧没有选项。
      // 不给一个中性的「继续」，玩家会在第 2 帧卡死。措辞刻意不用「再玩一局」
      // 之类延长时长的话术（第 8(5)/10 条）。
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'opt-btn';
      b.textContent = '继续 ▶（本帧为结算画面，无选项）';
      b.addEventListener('click', function () { advance('（结算帧，无玩家选项）'); });
      box.appendChild(b);
    } else {
      var tip = document.createElement('div');
      tip.className = 'cand-reason';
      tip.textContent = '本局结束。可导出产物，或点右上角退出会话。';
      box.appendChild(tip);
    }
    $('actionNote').textContent = isLast
      ? '本局最后一帧：可导出产物或重开演示'
      : opts.length ? '点一个选项推进画面' : '本帧为结算画面，点「继续」';
  }

  function renderObs(obs) {
    $('p2Count').textContent = obs.length + ' 条 / 累计 ' + state.observations.length;
    var cls = { V: 't-blue', D: 't-amber', X: 't-red' };
    $('obsList').innerHTML = obs.map(function (o) {
      return '<div class="obs-row">' +
        '<span class="obs-vdx ' + cls[o.vdx] + '">' + o.vdx + '</span>' +
        '<span class="obs-field">' + esc(o.field) + '</span>' +
        '<span class="obs-ev">' + esc(o.evidence_text) + '</span>' +
        '<span class="obs-conf">' + o.confidence.toFixed(2) + '</span></div>';
    }).join('');
  }

  function renderChat(reply) {
    $('chatText').textContent = reply.text;
    $('p3Source').textContent = reply.source === 'external_model' ? '外部模型' : '规则模板 · 非模型输出';
    $('p3Source').className = 'pill ' + (reply.source === 'external_model' ? 'pill-green' : 'pill-amber');
    var line = $('validateLine');
    if (reply.blocked) {
      line.className = 'validate-line bad';
      line.textContent = '✗ 人格契约拦下：' + reply.violations.join('；') + ' → 已降级为中性句，未进入会话资产';
    } else {
      line.className = 'validate-line ok';
      line.textContent = '✓ 通过 V7 hard_invariants / banned_claims（≤' +
        (P.hard_invariants[0] && P.hard_invariants[0].threshold || '?') + ' 字、禁用词、被禁性格断言）';
    }
  }

  function renderCandidates() {
    $('p4Count').textContent = state.candidates.length + ' 个';
    if (!state.candidates.length) {
      $('candList').innerHTML = '<div class="empty">还没有候选。推进画面，HUD 数值跨帧变化时规则会给出候选。</div>';
      return;
    }
    $('candList').innerHTML = state.candidates.map(function (c) {
      return '<div class="cand' + (c.player_confirmed ? ' confirmed' : '') + '">' +
        '<div class="cand-main"><div class="cand-title">' + esc(c.candidate_id) +
        ' · ' + esc(c.evidence_frames.join(' → ')) + ' · conf ' + c.confidence + '</div>' +
        '<div class="cand-reason">' + esc(c.reason) + '</div></div>' +
        (c.player_confirmed
          ? '<span class="pill pill-green">已确认</span>'
          : '<button class="star-btn" type="button" data-cid="' + esc(c.candidate_id) +
            '">★ 收下这一幕</button>') +
        '</div>';
    }).join('');
    Array.prototype.forEach.call($('candList').querySelectorAll('.star-btn'), function (b) {
      b.addEventListener('click', function () { confirmCandidate(b.getAttribute('data-cid')); });
    });
  }

  function renderAssets() {
    $('p5Count').textContent = state.events.length + ' 条';
    if (!state.events.length) {
      $('assetList').innerHTML = '<div class="empty">还没有资产。点「★ 收下这一幕」后，这里会出现会话资产与四路提示词包。</div>';
      $('packPreview').innerHTML = '';
      return;
    }
    $('assetList').innerHTML = state.events.map(function (e) {
      return '<div class="asset"><div class="asset-id">' + esc(e.event_id) + '</div>' +
        '<div class="asset-meta">' + e.new_observations.length + ' 条新观测 · ' +
        esc(e.evidence_frames.join(' → ')) + ' · → ' + esc(e.v7_target_ref) + '</div></div>';
    }).join('');

    if (state.activePack >= state.packs.length) state.activePack = state.packs.length - 1;
    var pack = state.packs[state.activePack];
    var names = { novel: '小说', music: '音乐', short_video: '短视频', long_video: '长视频' };
    var tabs = '<div class="pack-tabs">' + state.packs.map(function (p, i) {
      return '<button class="pack-tab' + (i === state.activePack ? ' active' : '') +
        '" type="button" data-pi="' + i + '">' + esc(p.event_id) + '</button>';
    }).join('') + '</div>';
    var routes = '<div class="pack-tabs">' + Object.keys(pack.routes).map(function (k) {
      return '<button class="pack-tab' + (k === state.activeRoute ? ' active' : '') +
        '" type="button" data-rk="' + k + '">' + names[k] + '</button>';
    }).join('') + '</div>';
    var body = '<div class="pack-body">' + esc(pack.routes[state.activeRoute].prompt) + '</div>';
    $('packPreview').innerHTML = tabs + routes +
      '<div class="panel-note">交付对象：<b>' + esc(pack.routes[state.activeRoute].agent) +
      '</b> · 产出：' + esc(pack.routes[state.activeRoute].deliverable) +
      ' · 预览的是提示词，不是生成结果</div>' + body;

    Array.prototype.forEach.call($('packPreview').querySelectorAll('[data-pi]'), function (b) {
      b.addEventListener('click', function () {
        state.activePack = +b.getAttribute('data-pi'); renderAssets();
      });
    });
    Array.prototype.forEach.call($('packPreview').querySelectorAll('[data-rk]'), function (b) {
      b.addEventListener('click', function () {
        state.activeRoute = b.getAttribute('data-rk'); renderAssets();
      });
    });
  }

  function renderMetrics() {
    var a = buildAsset();
    $('metrics').innerHTML =
      '<span>互动轮数 <b>' + state.turns.length + '</b></span>' +
      '<span>高光候选 <b>' + state.candidates.length + '</b></span>' +
      '<span>玩家确认 <b>' + state.events.length + '</b></span>' +
      '<span>fact_yield <b>' + a.metrics.fact_yield + '</b> <span class="t-amber">待验证</span></span>' +
      '<span>确认率 <b>' + a.metrics.player_confirm_rate + '</b></span>' +
      '<span>API 成本 <b>未调用</b></span>';
    $('btnExportAsset').disabled = state.events.length === 0;
    $('btnExportPack').disabled = state.packs.length === 0;
  }

  /* ---------- 交互 ------------------------------------------------------ */
  function showFrame(f) {
    state.turns.push({ frame_id: f.id, contributed_event: false });
    renderFrame(f);
    var obs = observe(f);
    state.observations = state.observations.concat(obs);
    renderObs(obs);
    var c = candidateFor(f, obs);
    if (c) state.candidates.push(c);
    renderCandidates();
    renderMetrics();
    return getReply(f, obs).then(function (reply) {
      if (!state.exited) renderChat(reply);
    });
  }

  function advance(optionText) {
    if (state.exited || state.busy) return;
    var cur = D.frames[state.frameIdx];
    if (state.frameIdx === D.frames.length - 1) {
      state.playerActions.push({ frame_id: cur.id, option: optionText, note: '最后一帧，未推进' });
      Array.prototype.forEach.call($('options').querySelectorAll('button'), function (b) {
        b.disabled = true;
      });
      $('actionNote').textContent = '本局结束：可导出产物或重开演示';
      return;
    }
    state.busy = true;
    var next = D.frames[state.frameIdx + 1];
    state.playerActions.push({ frame_id: next.id, option: optionText, from_frame: cur.id });
    state.frameIdx += 1;
    Promise.resolve(showFrame(next)).then(function () {
      state.busy = false;
    });
  }

  function confirmCandidate(cid) {
    var c = state.candidates.filter(function (x) { return x.candidate_id === cid; })[0];
    if (!c || c.player_confirmed) return;
    c.player_confirmed = true;
    var f = D.frames.filter(function (x) { return x.id === c.frame_id; })[0];
    var obs = state.observations.filter(function (o) { return o.frame_id === c.frame_id; });
    var ev = buildEvent(c, obs);
    state.events.push(ev);
    state.packs.push(buildPack(ev, f, c));
    state.activePack = state.packs.length - 1;
    state.turns.forEach(function (t) {
      if (t.frame_id === c.frame_id) t.contributed_event = true;
    });
    renderCandidates();
    renderAssets();
    renderMetrics();
  }

  function download(name, obj) {
    var blob = new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url; a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 0);
  }

  function overlay(title, text, btnText) {
    var d = document.createElement('div');
    d.className = 'overlay';
    d.innerHTML = '<div class="overlay-card"><h3>' + esc(title) + '</h3><p>' + esc(text) +
      '</p><button class="btn-primary" type="button">' + esc(btnText) + '</button></div>';
    d.querySelector('button').addEventListener('click', function () { location.reload(); });
    document.body.appendChild(d);
  }

  function exitSession() {
    if (state.exited) return;
    state.exited = true;
    state.observations = []; state.candidates = []; state.events = [];
    state.packs = []; state.turns = []; state.playerActions = []; state.prevRes = {};
    document.querySelector('main').classList.add('exited');
    overlay('会话已退出',
      '内存中的观测、话术与资产已丢弃（第 19 条便捷退出）。本页从未录音、从未落盘、从未出网，也没有把任何内容发到平台。',
      '重新进入演示');
  }

  function startTimer() {
    var threshold = C.interaction_data.session_duration_reminder_seconds;
    setInterval(function () {
      if (state.exited) return;
      var sec = Math.floor((Date.now() - state.startedAt) / 1000);
      var mm = Math.floor(sec / 60), ss = sec % 60;
      var t = $('timer');
      t.textContent = '已用 ' + pad2(mm) + ':' + pad2(ss);
      if (sec >= threshold) {
        t.textContent += ' · 请注意使用时长（连续每超 2 小时提醒）';
        t.style.color = '#ffd28a';
      }
    }, 1000);
  }

  function bindEvents() {
    $('btnExit').addEventListener('click', exitSession);
    $('btnReset').addEventListener('click', function () { location.reload(); });
    $('btnExportAsset').addEventListener('click', function () {
      download('session_asset.json', buildAsset());
    });
    $('btnExportPack').addEventListener('click', function () {
      download('prompt_pack.json', {
        grade: '[待验证] 本机演示生成的提示词包，尚未经过任何模型生成',
        count: state.packs.length,
        packs: state.packs
      });
    });
  }

  /* ---------- 启动 ------------------------------------------------------ */
  function boot() {
    try { assertGate(); } catch (e) { fatal(e.message); return; }
    renderP0();
    $('frameTotal').textContent = String(D.frames.length);
    $('footNote').textContent =
      '数据来源：' + D.meta.frame_count + ' 帧同源快照 · telemetry 已在生成时裁掉 · ' +
      '三个源与 sha16 见 data.js 的 sources（本页是派生产物，不是权威表）。' +
      C.honest_boundary.join(' ');
    bindEvents();
    startTimer();
    showFrame(D.frames[0]);
  }

  boot();
})();
