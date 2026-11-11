#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""字段级可观测性矩阵：屏幕捕捉到底能拿到日志的百分之多少？

方法（关键，先读）：
  1. 把日志拆成"原子字段"单元（46 条事件 → 每个 key 算一个单元）。
  2. 每个字段声明它依赖哪些【屏幕信号源】，分三级：
       V = 直接可读（屏幕上写着同样的值）
       D = 需跨帧推断（屏幕上没有，但可由前后帧唯一确定）
       X = 不可观测（屏幕上没有对应信号，或存在多解）
  3. 消融：逐个关掉信号源，重算召回率。
     这一步比基线更重要 —— 它回答"换一个游戏，会掉到多少"。

为什么用"理想 OCR 上界"而不是真跑 VLM：
  本机 GTX 1650 只有 4GB 显存，跑不了 Qwen3-VL-8B（需 6GB）。
  而理想 OCR（100% 准确）是任何视觉模型的【理论上界】。
  如果上界都低于判定线，真 VLM 不必测；如果上界够但余量小，真 VLM 必然不达标。
用法：python exp/field_matrix.py
"""
import json
import os
import sys
from collections import defaultdict, OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(HERE, 'frames.json'), encoding='utf-8'))
LOG = DATA['log']

# ---------------------------------------------------------------- 信号源
# 严格版 = 真实玩家能看见的游戏界面（不含右栏遥测流）
ALL_SOURCES = OrderedDict([
    ('stage_title',    '章节标题「第 一 日 · 叩门」'),
    ('stage_prose',    '叙事正文 / 结果文本'),
    ('options_label',  '选项按钮文字「开门，把人让进来」'),
    ('options_hint',   '选项按钮的代价文案「粮 −3　人心 +1」'),
    ('hud_res',        '侧栏资源数值「粮 8」'),
    ('hud_rel',        '侧栏关系数值「韩七 · 柳娘 +1」'),
    ('ending_stats',   '结局页统计「5 决策点 / 46 日志条数 / 3 不可逆 / 3/3 生还」'),
    ('telemetry',      '★右栏遥测流（= 游戏把日志打在屏幕上，真实游戏没有）'),
])

# ---------------------------------------------------------------- 字段规则
# visible:  需要哪些源才能【直接】读到
# derivable:需要哪些源才能【跨帧推断】出来
# 空集 = 恒不可观测
RULES = {
    # ---- 通用信封（与内容无关的技术字段）
    'ts':                       (set(), set(), '时间戳（毫秒偏移）'),
    'player_id':                (set(), set(), '玩家 ID'),
    'session_id':               (set(), set(), '会话 ID'),
    'build_version':            (set(), set(), '构建版本'),

    # ---- session_start
    'session_start.seed':       (set(), set(), '随机种子'),
    'session_start.policy':     (set(), set(), '策略标签'),
    'session_start.res':        ({'hud_res'}, set(), '初始资源'),
    'session_start.rel':        ({'hud_rel'}, set(), '初始关系'),

    # ---- scene_enter
    'scene_enter.day':          ({'stage_title'}, set(), '第几日'),
    'scene_enter.node':         (set(), set(), '节点 ID d1_knock'),
    'scene_enter.node_title':   (set(), {'stage_title'}, '节点标题（屏幕写"日"、日志写"夜"，措辞不一致）'),
    'scene_enter.alive':        (set(), set(), '存活名单（屏幕从不显示谁还活着）'),

    # ---- decision
    'decision.node':            (set(), set(), '节点 ID'),
    'decision.day':             ({'stage_title'}, set(), '第几日'),
    'decision.option':          (set(), set(), '选项 ID（屏幕只有文案，没有 id）'),
    'decision.option_label':    ({'options_label'}, set(), '选项文案'),
    'decision.opt.id':          (set(), set(), '三个选项的 ID 列表'),
    'decision.opt.hint':        ({'options_hint'}, set(), '三个选项的代价文案'),
    'decision.state_before.res':({'hud_res'}, set(), '决策前资源'),
    'decision.state_before.rel':({'hud_rel'}, set(), '决策前关系'),
    'decision.dwell_ms':        (set(), set(), '犹豫时长 ★ 屏幕上完全没有'),
    'decision.alive':           (set(), set(), '决策时存活名单'),
    'decision.prior_decisions': (set(), {'stage_prose'}, '此前所有决策（只能从叙事回忆里拼）'),

    # ---- state_change
    'state_change.key':         (set(), {'hud_res'}, '资源键（label→key 需外部词表）'),
    'state_change.label':       ({'hud_res'}, set(), '资源名「粮」'),
    'state_change.delta':       (set(), {'hud_res'}, '变化量（须跨帧相减）'),
    'state_change.before':      (set(), {'hud_res'}, '变化前（上一帧）'),
    'state_change.after':       ({'hud_res'}, set(), '变化后（本帧）'),
    'state_change.reason':      (set(), set(), '变化原因标签 main/roll_pass/roll_fail ★'),

    # ---- relation_change
    'relation_change.a':        (set(), {'hud_rel'}, '关系甲方（屏幕是「韩七·柳娘」，顺序不可知）'),
    'relation_change.b':        (set(), {'hud_rel'}, '关系乙方'),
    'relation_change.delta':    (set(), {'hud_rel'}, '关系变化量'),
    'relation_change.before':   (set(), {'hud_rel'}, '变化前（上一帧）'),
    'relation_change.after':    ({'hud_rel'}, set(), '变化后（本帧带正负号）'),
    'relation_change.flipped':  (set(), {'hud_rel'}, '是否翻转（异号可推）'),
    'relation_change.reason':   (set(), set(), '变化原因标签 ★'),

    # ---- dialogue
    'dialogue.character':       ({'stage_prose'}, set(), '说话人'),
    'dialogue.line':            ({'stage_prose'}, set(), '台词'),
    'dialogue.node':            (set(), set(), '所属节点'),

    # ---- outcome
    'outcome.node':             (set(), set(), '节点'),
    'outcome.option':           (set(), set(), '选项 ID'),
    'outcome.branch':           (set(), {'stage_prose'}, '分支 main/fail（结果页"结果/意外"可推）'),
    'outcome.text':             ({'stage_prose'}, set(), '结果叙述'),
    'outcome.severity':         (set(), set(), '严重度标签 ★'),
    'outcome.turn':             (set(), set(), '是否转折点 ★'),

    # ---- irreversible
    'irreversible.what':        (set(), {'stage_prose', 'ending_stats'}, '不可逆事件内容（只在叙事里隐含，结局页只给计数）'),
    'irreversible.node':        (set(), set(), '节点'),
    'irreversible.day':         ({'stage_title'}, set(), '第几日'),
    'irreversible.flag':        (set(), {'stage_prose'}, '不可逆标记（只能从语义推断）'),

    # ---- session_end
    'session_end.ending':       (set(), set(), '结局 ID（屏幕只有标题，没有 ID）'),
    'session_end.ending_title': ({'stage_prose'}, set(), '结局标题「都在」'),
    'session_end.days':         (set(), {'ending_stats'}, '天数'),
    'session_end.final_state.res': ({'hud_res'}, set(), '终局资源'),
    'session_end.final_state.rel': ({'hud_rel'}, set(), '终局关系'),
    'session_end.survivors':    (set(), {'ending_stats'}, '生还者名单（屏幕只有"3/3"，不说是谁）'),
}

# ---------------------------------------------------------------- V4 资产层真正吃的关键字段
# 依据：V4/demo/pipeline/run_all.py 里实际被读取的字段
CRITICAL = OrderedDict([
    # 只列 run_all.py / regress.py 里真正被读取的字段（已逐条 grep 核实）
    ('relation_change.delta',    ('S3 conflict / relchg 打分',      'run_all.py:163,176')),
    ('relation_change.flipped',  ('S3 转折点加权（×2）',             'run_all.py:176')),
    ('relation_change.a',        ('S3 按角色累计关系净值',           'run_all.py:163')),
    ('relation_change.b',        ('S3 按角色累计关系净值',           'run_all.py:164')),
    ('state_change.delta',       ('S3 cost 维度',                   'run_all.py:173')),
    ('state_change.after',       ('S3 归零判定（代价）',             'run_all.py:172')),
    ('irreversible.what',        ('S4 canon_events 正史禁区',        'run_all.py:7 处')),
    ('dialogue.character',       ('S4 behavior_evidence 取证',       'run_all.py S4')),
    ('dialogue.line',            ('S4 取证 / S5 台词素材',            'run_all.py S4')),
    ('decision.option',          ('S2 beat 归属 / S5 选材',          'run_all.py:175')),
    ('decision.option_label',    ('S5 渲染简报',                     'run_all.py:179')),
    ('outcome.text',             ('S5 渲染素材',                     'run_all.py:178')),
    ('decision.dwell_ms',        ('★只透传到简报，未参与任何打分',    'run_all.py:426')),
])

# 被 grep 证实【完全未被消费】的字段：alive / severity / branch / turn / ending / prior_decisions
# 它们不进 CRITICAL，但在报告里要说明 —— 免得把"日志里有"当成"管线要用"。
NOT_CONSUMED = ['scene_enter.alive', 'decision.alive', 'outcome.severity',
                'outcome.turn', 'outcome.branch', 'session_end.ending',
                'decision.prior_decisions', 'session_start.seed']

# 特别注意：S3 的 cost 维度真正读的是 NODES（游戏元数据）里的 hint，不是日志字段。
# 日志里的 options_visible[].hint 是冗余副本 —— 同一事实两个 owner，正是工程规范要禁止的。
HINT_SOURCE = {'from': 'game_engine.NODES[..].options[..].hint（元数据）',
               'log_copy': 'decision.options_visible[].hint（冗余副本，管线未读）',
               'screen': '选项按钮上的文案，屏幕上直接可见'}


def expand_events(log):
    """把日志展开成 (字段全名, 事件) 的原子单元列表"""
    units = []
    for e in log:
        t = e['event_type']
        c = e.get('context', {})
        for k in ('ts', 'player_id', 'session_id', 'build_version'):
            units.append(('%s' % k, e))
        if t == 'session_start':
            units += [('session_start.seed', e), ('session_start.policy', e),
                      ('session_start.res', e), ('session_start.rel', e)]
        elif t == 'scene_enter':
            units += [('scene_enter.%s' % k, e) for k in ('day', 'node', 'node_title', 'alive')]
        elif t == 'decision':
            units += [('decision.%s' % k, e) for k in
                      ('node', 'day', 'option', 'option_label', 'state_before.res',
                       'state_before.rel', 'dwell_ms', 'alive', 'prior_decisions')]
            units += [('decision.opt.id', e), ('decision.opt.hint', e)]
        elif t == 'state_change':
            units += [('state_change.%s' % k, e) for k in
                      ('key', 'label', 'delta', 'before', 'after', 'reason')]
        elif t == 'relation_change':
            units += [('relation_change.%s' % k, e) for k in
                      ('a', 'b', 'delta', 'before', 'after', 'flipped', 'reason')]
        elif t == 'dialogue':
            units += [('dialogue.%s' % k, e) for k in ('character', 'line', 'node')]
        elif t == 'outcome':
            units += [('outcome.%s' % k, e) for k in
                      ('node', 'option', 'branch', 'text', 'severity', 'turn')]
        elif t == 'irreversible':
            units += [('irreversible.%s' % k, e) for k in ('what', 'node', 'day', 'flag')]
        elif t == 'session_end':
            units += [('session_end.%s' % k, e) for k in
                      ('ending', 'ending_title', 'days', 'final_state.res',
                       'final_state.rel', 'survivors')]
    return units


# 遥测流能"直接读到"的字段 —— 仅用于 B0 对照。
# B0 不是合法场景：真实游戏没有这块面板，它是我们为调试加的。
# 它唯一的作用是证明：一旦游戏自曝日志，屏幕捕捉就退化成"读日志"，实验失去意义。
TELEMETRY_DIRECT = {
    'decision.node', 'decision.option', 'decision.dwell_ms',
    'state_change.delta', 'state_change.after',
    'relation_change.delta', 'relation_change.after', 'relation_change.flipped',
    'irreversible.what', 'dialogue.character', 'dialogue.line',
    'scene_enter.node_title', 'session_end.ending', 'session_end.survivors',
    'session_start.seed',
}

# 技术信封：与"内容"无关的字段，屏幕上本就不该有。
# 它们 100% 不可观测，但会稀释比例，所以主指标单独剔除、另列说明。
ENVELOPE = {'ts', 'player_id', 'session_id', 'build_version'}

BASE = {'stage_title', 'stage_prose', 'options_label', 'options_hint',
        'hud_res', 'hud_rel', 'ending_stats'}

# ---------------------------------------------------------------- 事件级判定
# 字段级回答"能读出多少细节"，事件级回答"能不能认出发生了这件事"。
# 用户真正想要的是后者："捕捉关键性动作/画面"。所以两者都要给。
# 判定：complete=核心字段可读；partial=只读到表层、丢了关键属性；none=认不出
EVENT_LEVEL = OrderedDict([
    # 事件类型:      (事件数, A0, A3, 说明)
    ('scene_enter',   (5,  'complete', 'complete', '章节标题「第 三 日 · 狼」直接写着')),
    ('decision',      (5,  'complete', 'partial',  'A0 有代价文案；A3 只知道"选了哪个"，不知道代价')),
    ('dialogue',      (8,  'complete', 'complete', '台词原样打在画面上')),
    ('outcome',       (5,  'complete', 'complete', '结果叙述即屏幕正文')),
    ('state_change',  (7,  'complete', 'none',     'A0 靠 HUD 跨帧相减；A3 无 HUD')),
    ('relation_change', (11, 'complete', 'none',   'A0 靠关系条跨帧相减；A3 无关系条')),
    ('irreversible',  (3,  'partial',  'partial',  '3 条里 2 条能从画面推出、1 条（手部筋断）推不出')),
    ('session_start', (1,  'partial',  'none',     '初始值可见，但 seed/policy 不可见')),
    ('session_end',   (1,  'complete', 'complete', '结局标题 + 生还数 + 不可逆计数都在结局页')),
])

# ---------------------------------------------------------------- 人工逐条核对
# 规则表对"叙事文本里隐含"这类字段只能一刀切，会高估。
# 这里逐条核对 3 条 irreversible，用"屏幕文本能否推出该事件已不可逆"作判据。
MANUAL_AUDIT = {
    'irreversible.what': [
        {'what': '马厩被拆，老马当夜冻死', 'screen': '老马是第二天早上硬掉的',
         'verdict': 'D', 'note': '能推出"马死了"，但日志说"当夜"、屏幕说"第二天早上"，时间细节不一致'},
        {'what': '韩七右手筋被咬断，此后不能再拉弓', 'screen': '右手垂着，血顺着袖口往下滴',
         'verdict': 'X', 'note': '只写出"手受伤"，"筋断""不能拉弓"画面上没有 —— 而"不可逆"正靠这两点'},
        {'what': '药箱从此是空的', 'screen': '空药箱…以后谁再病，就只能看着了',
         'verdict': 'D', 'note': '对白直接点明"以后再也没有"，可推出不可逆'},
    ]
}


UNITS = expand_events(LOG)

# 把人工核对结果烘焙到具体实例上（规则表对"文本里隐含"的字段只能一刀切）
_OVERRIDE_SEQ = {'irreversible.what': [m['verdict'] for m in MANUAL_AUDIT['irreversible.what']]}
VERDICT_BY_POS = {}
_cnt = defaultdict(int)
for _pos, (_f, _e) in enumerate(UNITS):
    _i = _cnt[_f]; _cnt[_f] += 1
    if _f in _OVERRIDE_SEQ and _i < len(_OVERRIDE_SEQ[_f]):
        VERDICT_BY_POS[_pos] = _OVERRIDE_SEQ[_f][_i]


def score(active):
    """给定启用的信号源集合，返回 field -> [V,D,X]"""
    tel = 'telemetry' in active
    tally = defaultdict(lambda: [0, 0, 0])
    for pos, (field, _e) in enumerate(UNITS):
        vis, der, _desc = RULES[field]
        forced = VERDICT_BY_POS.get(pos)
        if forced == 'X':
            tally[field][2] += 1
        elif vis and vis <= active:
            tally[field][0] += 1
        elif tel and field in TELEMETRY_DIRECT:
            tally[field][0] += 1          # 遥测流直接给出
        elif der and der <= active:
            tally[field][1] += 1
        else:
            tally[field][2] += 1
    return tally


def summarize(active, label):
    tally = score(active)
    # 主指标：剔除技术信封
    V = sum(v[0] for f, v in tally.items() if f not in ENVELOPE)
    D = sum(v[1] for f, v in tally.items() if f not in ENVELOPE)
    X = sum(v[2] for f, v in tally.items() if f not in ENVELOPE)
    tot = V + D + X
    eV = sum(tally[f][0] for f in ENVELOPE)

    # 关键字段：按"字段类"等权看覆盖率，避免单元数加权掩盖信息价值
    covered = 0
    cdetail = []
    for f, (usage, _w) in CRITICAL.items():
        v, d, x = tally[f]
        state = 'V' if v else ('D' if d else 'X')
        if state != 'X':
            covered += 1
        cdetail.append((f, state, usage))
    return {
        'label': label,
        'sources': sorted(active),
        'content_units': tot,
        'V': V, 'D': D, 'X': X,
        'envelope_X': eV,
        'recall_loose': round((V + D) / max(1, tot), 3),
        'recall_strict': round(V / max(1, tot), 3),
        'critical_covered': covered,
        'critical_total': len(CRITICAL),
        'critical_rate': round(covered / len(CRITICAL), 3),
        'critical_detail': cdetail,
        # hint 不在日志字段里（来自游戏元数据），单独记：它是"屏幕有、日志无"的唯一一项
        'hint_visible': ('options_hint' in active) or ('telemetry' in active),
    }


SCENARIOS = [
    ('A0 完整界面（本 demo）', BASE),
    ('A1 去掉代价文案 hint',   BASE - {'options_hint'}),
    ('A2 去掉资源/关系数值',    BASE - {'hud_res', 'hud_rel'}),
    ('A3 无 hint 无数值（≈叙事/动作 3A）', BASE - {'options_hint', 'hud_res', 'hud_rel'}),
    ('A4 只剩叙事正文（≈纯过场/播片）', {'stage_prose', 'stage_title'}),
    ('B0 A0 + 遥测流（作弊对照）', BASE | {'telemetry'}),
]

if __name__ == '__main__':
    print('=' * 84)
    print('字段级可观测性矩阵　|　日志 %d 条事件　|　内容字段单元 %d 个（已剔除技术信封 %d 个）'
          % (len(LOG), sum(1 for f, _ in UNITS if f not in ENVELOPE),
             sum(1 for f, _ in UNITS if f in ENVELOPE)))
    print('=' * 84)

    rows = [summarize(s, n) for n, s in SCENARIOS]
    print('\n%-32s %5s %5s %5s %9s %9s %9s %6s' %
          ('场景', 'V', 'D', 'X', '直接可读', 'V+D', '关键类覆盖', 'hint'))
    print('-' * 84)
    for r in rows:
        print('%-32s %5d %5d %5d %8.1f%% %8.1f%% %6d/%d %6s' % (
            r['label'], r['V'], r['D'], r['X'],
            r['recall_strict'] * 100, r['recall_loose'] * 100,
            r['critical_covered'], r['critical_total'],
            '可读' if r['hint_visible'] else '丢失'))

    print('\n【关键字段逐项】A0 = 本 demo 完整界面，A3 = 无 hint 无数值（≈叙事/动作 3A）')
    print('%-28s %-24s %-4s %-4s %s' % ('字段', 'V4 里的用途', 'A0', 'A3', '变化'))
    a0 = rows[0]['critical_detail']
    a3 = rows[3]['critical_detail']
    for (f1, s1, u1), (_f2, s2, _u2) in zip(a0, a3):
        print('%-28s %-24s %-4s %-4s %s' % (f1, u1, s1, s2, '← 掉落' if s1 != s2 else ''))

    print('\n【A0 下恒不可观测的字段】（屏幕捕捉的结构性盲区，与 UI 设计无关）')
    tally = score(BASE)
    blind = [(f, x, RULES[f][2]) for f, (v, d, x) in tally.items()
             if v == 0 and d == 0 and x > 0 and f not in ENVELOPE]
    for f, x, desc in blind:
        print('  X  %-28s ×%-3d  %s' % (f, x, desc))

    # ---------------- 事件级 ----------------
    print('\n' + '=' * 84)
    print('事件级：能不能"认出发生了这件事"（这才是"捕捉关键动作"的字面诉求）')
    print('=' * 84)
    print('%-18s %4s %-10s %-10s %s' % ('事件类型', '条数', 'A0', 'A3', 'A3 为什么掉'))
    print('-' * 84)
    stat = {'complete': 0, 'partial': 0, 'none': 0}
    stat3 = {'complete': 0, 'partial': 0, 'none': 0}
    for ev, (n, a0, a3, note) in EVENT_LEVEL.items():
        stat[a0] += 1; stat3[a3] += 1
        print('%-18s %4d %-10s %-10s %s' % (ev, n, a0, a3, note))
    print('-' * 84)
    print('A0：完整 %d 种 / 部分 %d 种 / 认不出 %d 种（共 %d 种事件）'
          % (stat['complete'], stat['partial'], stat['none'], len(EVENT_LEVEL)))
    print('A3：完整 %d 种 / 部分 %d 种 / 认不出 %d 种'
          % (stat3['complete'], stat3['partial'], stat3['none']))
    print('注：决策点本身在两场景下都 5/5 可识别（按钮就在屏幕上），'
          '丢的是"这个决定的代价"，不是"这里有个决定"。')

    # ---------------- 人工核对 ----------------
    print('\n' + '=' * 84)
    print('人工逐条核对：不可逆事件（规则表会高估，故逐条看屏幕原文）')
    print('=' * 84)
    for m in MANUAL_AUDIT['irreversible.what']:
        print('  日志：%s' % m['what'])
        print('  屏幕：%s' % m['screen'])
        print('  判定：%s　%s\n' % (m['verdict'], m['note']))

    out = {
        'generated_from': 'exp/frames.json',
        'log_events': len(LOG),
        'content_units': rows[0]['content_units'],
        'envelope_units': sum(1 for f, _ in UNITS if f in ENVELOPE),
        'scenarios': rows,
        'blind_spots_in_A0': [{'field': f, 'count': x, 'desc': d} for f, x, d in blind],
        'event_level': {k: {'count': v[0], 'A0': v[1], 'A3': v[2], 'note': v[3]}
                        for k, v in EVENT_LEVEL.items()},
        'event_level_summary': {'A0': stat, 'A3': stat3, 'event_kinds': len(EVENT_LEVEL)},
        'manual_audit': MANUAL_AUDIT,
    }
    json.dump(out, open(os.path.join(HERE, 'results.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('→ exp/results.json')
