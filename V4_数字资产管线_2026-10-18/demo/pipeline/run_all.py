# -*- coding: utf-8 -*-
"""
《七日·柳驿》→ NAP 资产包 → 四产物
S1 规范化 / S2 因果图 / S3 戏剧性筛选 / S4 资产实例化 / S5 渲染简报
S6（一致性回归）在 regress.py，因为它要跑在"已经写出来的产物"上。

用法： python pipeline/run_all.py

三条设计原则（对应 02_项目设计书.md）：
  1. 资产（S4）从「全部会话」聚合 —— 一个玩家的一局只能证明部分人设
  2. 产物（S5）只从「定稿局」渲染 —— 内容是一次性消耗品
  3. 每段都打印可核对的中间数字，不产出黑箱结论
"""
import json, os, re, hashlib
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
DEMO = P('data', 'raw_logs', 'session_demo.jsonl')
SIM_DIR = P('data', 'simulated')
META = P('data', 'game_meta.json')

def jload(p):
    with open(p, encoding='utf-8') as f: return json.load(f)

def jdump(obj, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: json.dump(obj, f, ensure_ascii=False, indent=2)

def read_jsonl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()]

def hr(t):
    print('\n' + '=' * 68); print('  ' + t); print('=' * 68)

META_D = jload(META)
CHARS = META_D['characters']
NODES = {n['id']: n for n in META_D['nodes']}
NAME = {'hanqi': '韩七', 'liuniang': '柳娘', 'ashi': '阿石'}
THEME = {'d1_knock': '收留与代价', 'd2_wood': '拆梁', 'd3_wolves': '断手',
         'd4_fever': '最后一副药', 'd5_last': '分粮'}
STAGING = {
    'd1_knock':  {'loc': '柳驿正堂 / 门内', 'light': '一盏油灯，冷蓝夜色从门缝渗入', 'shot': '固定中景，门闩特写切入'},
    'd2_wood':   {'loc': '后院马厩', 'light': '雪地反光，无直射，灰白', 'shot': '低机位仰拍横梁，斧落时手持微晃'},
    'd3_wolves': {'loc': '外栏 / 雪地', 'light': '马灯孤光 + 十几对绿眼反光', 'shot': '大远景压夜空，接刀锋特写'},
    'd4_fever':  {'loc': '药柜前 / 土炕', 'light': '灶火橙，全场唯一暖光源', 'shot': '过肩双人，切阿石面部大特写'},
    'd5_last':   {'loc': '灶房', 'light': '将熄的灶火，粥面反光', 'shot': '俯拍一锅粥，缓推至四只碗'},
}
STAGING_NOTE = {'d1_knock': '门缝的光比人重要', 'd2_wood': '斧头落下时不要切走',
                'd3_wolves': '绿眼只给反光，不给实体', 'd4_fever': '全片唯一暖光在这里',
                'd5_last': '四个碗，不要拍第五个'}

# ============================================================
# S1 规范化
# ============================================================
REQUIRED = ['ts', 'player_id', 'session_id', 'event_type', 'context', 'build_version']

def s1_normalize():
    hr('S1 规范化：原始 JSONL → 标准事件流')
    demo = read_jsonl(DEMO)
    sims = {}
    for fn in sorted(os.listdir(SIM_DIR)):
        if fn.endswith('.jsonl'):
            sims[fn[:-6]] = read_jsonl(os.path.join(SIM_DIR, fn))
    sessions = {'demo': demo}
    sessions.update(sims)

    issues = []
    total = 0
    for sid, evs in sessions.items():
        for e in evs:
            total += 1
            for k in REQUIRED:
                if k not in e: issues.append({'session': sid, 'ts': e.get('ts'), 'missing': k})
            if not re.match(r'^\d+\.\d+\.\d+$', str(e.get('build_version', ''))):
                issues.append({'session': sid, 'ts': e.get('ts'), 'error': 'bad build_version'})
            e['eid'] = '%s#%03d' % (sid, e.get('ts', 0))
            e['_src'] = sid

    # 语义化：把 (key, delta) 变成一句人话
    for sid, evs in sessions.items():
        for e in evs:
            c = e.get('context', {})
            t = e['event_type']
            if t == 'state_change':
                e['_semantic'] = '%s%s（%s→%s）' % (c['label'], ('+' if c['delta'] > 0 else '') + str(c['delta']), c['before'], c['after'])
            elif t == 'relation_change':
                e['_semantic'] = '%s↔%s %s（%s→%s%s）' % (
                    NAME.get(c['a'], c['a']), NAME.get(c['b'], c['b']),
                    ('+' if c['delta'] > 0 else '') + str(c['delta']), c['before'], c['after'],
                    '，关系翻转' if c.get('flipped') else '')
            elif t == 'decision':
                e['_semantic'] = '在「%s」选择：%s' % (NODES[c['node']]['title'], c['option_label'])
            elif t == 'irreversible':
                e['_semantic'] = c['what']
            elif t == 'outcome':
                e['_semantic'] = c['text']
            elif t == 'dialogue':
                e['_semantic'] = '%s：%s' % (NAME.get(c['character'], c['character']), c['line'])

    print('  会话数 %d（定稿 1 + 模拟 %d）' % (len(sessions), len(sims)))
    print('  事件总数 %d，定稿局 %d 条' % (total, len(demo)))
    print('  定稿局事件分布 %s' % dict(Counter(e['event_type'] for e in demo)))
    print('  schema 违规 %d 条｜派生字段 eid / _semantic / _src 已注入' % len(issues))
    return sessions, issues, demo

# ============================================================
# S2 因果图
# ============================================================
def split_beats(evs):
    beats, cur = [], None
    for e in evs:
        if e['event_type'] == 'scene_enter':
            cur = {'node': e['context']['node'], 'day': e['context']['day'], 'events': [e]}
            beats.append(cur)
        elif cur is not None:
            cur['events'].append(e)
    return beats

def s2_causal(demo):
    hr('S2 因果图：事件流 → 编年史骨架')
    beats = split_beats(demo)
    edges, turning = [], []

    for b in beats:
        ds = [e for e in b['events'] if e['event_type'] == 'decision']
        if not ds: continue
        d = ds[0]; b['decision'] = d
        for e in b['events']:
            rel = {'state_change': 'causes', 'relation_change': 'causes',
                   'outcome': 'results_in', 'irreversible': 'costs', 'roll': 'triggers'}.get(e['event_type'])
            if rel: edges.append({'from': d['eid'], 'to': e['eid'], 'rel': rel, 'node': b['node']})
            if e['event_type'] == 'relation_change' and e['context'].get('flipped'):
                turning.append({'eid': e['eid'], 'node': b['node'], 'why': '关系翻转：' + e['_semantic']})

    for i in range(1, len(beats)):
        if 'decision' not in beats[i]: continue
        prev = [e for e in beats[i - 1]['events'] if e['event_type'] == 'irreversible']
        if prev:
            edges.append({'from': prev[-1]['eid'], 'to': beats[i]['decision']['eid'],
                          'rel': 'constrains', 'node': beats[i]['node']})
            turning.append({'eid': beats[i]['decision']['eid'], 'node': beats[i]['node'],
                            'why': '前一夜的不可逆代价成为这一夜的既定处境（%s）' % prev[-1]['_semantic']})

    print('  beat 数 %d（按 scene_enter 切分）' % len(beats))
    print('  因果边 %d 条（causes / results_in / costs / triggers / constrains）' % len(edges))
    print('  转折点 %d 个：' % len(turning))
    for t in turning: print('    · %s' % t['why'])
    return beats, edges, turning

# ============================================================
# S3 戏剧性筛选
# ============================================================
def score_beat(b):
    evs = b['events']; d = b['decision']
    rel = [e for e in evs if e['event_type'] == 'relation_change']
    st = [e for e in evs if e['event_type'] == 'state_change']
    irr = [e for e in evs if e['event_type'] == 'irreversible']
    outs = [e for e in evs if e['event_type'] == 'outcome']

    per = defaultdict(float)
    for e in rel:
        per[e['context']['a']] += e['context']['delta']
        per[e['context']['b']] += e['context']['delta']
    pos = max([v for v in per.values() if v > 0], default=0)
    neg = max([-v for v in per.values() if v < 0], default=0)
    conflict = min(pos, neg)                       # 两个方向同时存在才算冲突

    hint = next((o['hint'] for o in NODES[b['node']]['options'] if o['id'] == d['context']['option']), '')
    turn = 0.0
    if irr:
        turn = 0.5 if any(k in hint for k in ('不可逆', '受伤', '归零')) else 1.0

    zeroed = sum(1 for e in st if e['context']['after'] == 0 and e['context']['delta'] < 0)
    cost = len(irr) + zeroed
    relchg = sum(abs(e['context']['delta']) for e in rel) + 2 * sum(1 for e in rel if e['context'].get('flipped'))

    return {'node': b['node'], 'day': b['day'], 'option': d['context']['option'],
            'conflict': conflict, 'turn': turn, 'cost': cost, 'relchg': relchg, 'irrev': len(irr),
            'outcome': outs[-1]['context']['text'] if outs else '', 'hint': hint,
            'option_label': d['context']['option_label']}

def s3_dramatic(beats):
    hr('S3 戏剧性筛选：编年史 → 章节（补上"不知道哪个事件值得放大"）')
    raws = [score_beat(b) for b in beats if 'decision' in b]
    dims = ['conflict', 'turn', 'cost', 'relchg', 'irrev']
    W = {'conflict': 0.25, 'turn': 0.25, 'cost': 0.20, 'relchg': 0.20, 'irrev': 0.10}
    mx = {d: max([r[d] for r in raws] + [1e-9]) for d in dims}
    for r in raws:
        r['norm'] = {d: round(r[d] / mx[d], 3) for d in dims}
        r['score'] = round(sum(r['norm'][d] * W[d] for d in dims), 3)

    ranked = sorted(raws, key=lambda x: -x['score'])
    print('  %-12s %-4s %-7s %-6s %-6s %-6s %-8s %s' % ('node', 'day', 'score', '冲突', '转折', '代价', '关系变动', '不可逆'))
    for r in ranked:
        print('  %-12s %-4d %-7.3f %-6.2f %-6.2f %-6.2f %-8.2f %d' % (
            r['node'], r['day'], r['score'], r['norm']['conflict'], r['norm']['turn'],
            r['norm']['cost'], r['norm']['relchg'], r['irrev']))

    order = sorted(raws, key=lambda x: x['day'])
    chapters = []
    for i, r in enumerate(order):
        nxt = order[i + 1] if i + 1 < len(order) else None
        chapters.append({
            'id': 'ch%02d' % (i + 1), 'node': r['node'], 'day': r['day'], 'theme': THEME[r['node']],
            'score': r['score'], 'dramatic_rank': [x['node'] for x in ranked].index(r['node']) + 1,
            'hook': NODES[r['node']]['text'].split('\n')[0],
            'turn': r['outcome'].split('。')[0] + '。',
            'cliff': NODES[nxt['node']]['text'].split('\n')[0] if nxt else '雪停了。',
            'option': r['option'], 'option_label': r['option_label']
        })
    ok = sum(1 for c in chapters if c['hook'] and c['turn'] and c['cliff'])
    print('\n  章节装配 %d 章，hook/turn/cliff 三件套完整 %d/%d' % (len(chapters), ok, len(chapters)))
    print('  主场景 %s「%s」 %.3f｜次场景 %s「%s」 %.3f' % (
        ranked[0]['node'], THEME[ranked[0]['node']], ranked[0]['score'],
        ranked[1]['node'], THEME[ranked[1]['node']], ranked[1]['score']))
    return chapters, ranked

# ============================================================
# S4 资产实例化（跨全部会话聚合）
# ============================================================
def s4_asset(chapters, ranked, sessions, demo):
    hr('S4 资产实例化：跨 %d 局聚合 → NAP v0.1' % len(sessions))
    ns = len(sessions)
    idx = defaultdict(list)
    for sid, evs in sessions.items():
        for e in evs:
            t = e['event_type']; c = e.get('context', {})
            if t == 'decision': idx[('decision', c['option'])].append(e)
            elif t == 'dialogue': idx[('line', c['character'])].append(e)
            elif t == 'relation_change':
                idx[('rel', c['a'], c['b'])].append(e)
                idx[('rel', c['b'], c['a'])].append(e)
            elif t == 'irreversible': idx[('irr',)].append(e)

    def ref(e):
        return {'event_id': e['eid'], 'session': e['_src'], 'what': e.get('_semantic', e['event_type'])}

    def nsess(evs): return len(set(e['_src'] for e in evs))
    def strength(n): return 'strong' if n >= 5 else ('medium' if n >= 2 else ('weak' if n == 1 else 'none'))

    # ---- 逐条 claim 取证：不仅找证据，还要判定"主张是否成立" ----
    h_lines = idx[('line', 'hanqi')]
    h_maxlen = max([len(e['context']['line']) for e in h_lines], default=0)

    rel_mono = defaultdict(list)
    for e in idx[('rel', 'hanqi', 'liuniang')]:
        rel_mono[e['_src']].append(e['context']['delta'])
    mono_ok = sum(1 for v in rel_mono.values() if all(d <= 0 for d in v))
    mono_total = len(rel_mono)

    n_open = nsess(idx[('decision', 'open')])
    n_shut = nsess(idx[('decision', 'shut')])
    n_half = nsess(idx[('decision', 'half')])
    n_med = nsess(idx[('decision', 'medicine')])
    n_hill = nsess(idx[('decision', 'hill')])
    n_guard = nsess(idx[('decision', 'guard')])
    n_rel_h = len([e for e in idx[('rel', 'hanqi', 'liuniang')] if e['context']['delta'] < 0])
    h_lines_food = [e for e in h_lines if '粮' in e['context']['line']]

    # (角色, 主张, 证据, 可核对统计, 主张是否成立, 该主张能否被本日志检验)
    CLAIMS = [
        ('hanqi', '寡言：台词始终不超过十五个字', h_lines,
         '最长台词 %d 字（阈值 15），共 %d 句' % (h_maxlen, len(h_lines)),
         h_maxlen <= 15, True),
        ('hanqi', '护短：会为阿石承担代价',
         [e for e in idx[('rel', 'hanqi', 'ashi')] if e['context']['delta'] > 0] +
         [e for e in idx[('irr',)] if '右手' in e['context']['what']],
         '向阿石关系提升 %d 次；为护人付出不可逆代价 %d 次' % (
             len([e for e in idx[('rel', 'hanqi', 'ashi')] if e['context']['delta'] > 0]),
             len([e for e in idx[('irr',)] if '右手' in e['context']['what']])),
         True, True),
        ('hanqi', '不信外人：对外来者先算粮，不先算人',
         h_lines_food + [e for e in idx[('rel', 'hanqi', 'liuniang')] if e['context']['delta'] < 0],
         '以"粮"为由劝阻 %d 次；因用人决策与柳娘关系下降 %d 次。但玩家实际选择：开门 %d 局 / 闭门 %d 局 / 半袋 %d 局'
         % (len(h_lines_food), n_rel_h, n_open, n_shut, n_half),
         True, True),
        ('liuniang', '仁心：为救人可以耗尽药箱',
         idx[('decision', 'medicine')] + [e for e in idx[('rel', 'liuniang', 'ashi')] if e['context']['delta'] > 0],
         '%d/%d 局用掉最后一副药；向阿石关系提升 %d 次' % (
             n_med, ns, len([e for e in idx[('rel', 'liuniang', 'ashi')] if e['context']['delta'] > 0])),
         n_med >= 1, True),
        ('liuniang', '记仇：与韩七的关系只降不升',
         [e for e in idx[('rel', 'hanqi', 'liuniang')] if e['context']['delta'] < 0],
         '%d/%d 局中该关系单调不增（%.0f%%）' % (mono_ok, mono_total, 100.0 * mono_ok / max(1, mono_total)),
         mono_total > 0 and mono_ok / mono_total >= 0.8, True),
        ('liuniang', '算得清：每次资源分配都会表态', idx[('rel', 'hanqi', 'liuniang')],
         '因资源分配与韩七发生关系变动 %d 次，其中负向 %d 次' % (len(idx[('rel', 'hanqi', 'liuniang')]), n_rel_h),
         True, True),
        ('ashi', '想被认可：主动请命承担危险任务',
         idx[('decision', 'hill')] + idx[('decision', 'fight')],
         '%d/%d 局主动上山；%d 局在风雪中出战' % (n_hill, ns, nsess(idx[('decision', 'fight')])),
         n_hill >= 1, True),
        ('ashi', '嘴硬：把"我能行"挂在嘴上',
         [e for e in idx[('outcome',)] if False],
         '该口癖只出现在结果的叙述文本里，未作为对话事件记录 —— 需在 S0 埋点补充 dialogue 事件',
         False, False),
        ('ashi', '怕黑：夜间不敢独处',
         idx[('decision', 'guard')],
         '%d/%d 局选择集体守夜；但日志中不存在"夜间独处"分支，该主张无法被本游戏检验' % (n_guard, ns),
         False, False),
    ]

    W = {'strong': 1.0, 'medium': 0.7, 'weak': 0.4, 'contested': 0.0, 'untested': 0.0, 'unverified': 0.0}
    characters = {}
    print('\n  逐角色取证（✓成立 / ⚠被日志推翻 / ○无法检验 / ✗无证据）：')
    for cid, cm in CHARS.items():
        ev_list, other = [], []
        for c_cid, claim, evs, stat, holds, testable in CLAIMS:
            if c_cid != cid: continue
            if not testable:
                other.append({'claim': claim, 'status': 'untested', 'reason': stat, 'stat': stat})
                continue
            if not evs:
                other.append({'claim': claim, 'status': 'unverified', 'reason': '日志中未出现相关行为', 'stat': stat})
                continue
            s = nsess(evs)
            st = 'contested' if not holds else ('strong' if s >= 5 else ('medium' if s >= 2 else 'weak'))
            rec = {'claim': claim, 'support_sessions': s, 'status': st, 'stat': stat,
                   'event_refs': [ref(e) for e in evs[:4]]}
            (ev_list if holds else other).append(rec)

        all_c = ev_list + other
        conf = round(sum(W[x['status']] for x in all_c) / max(1, len(all_c)), 2)
        characters[cid] = {
            'id': cid, 'name': cm['name'], 'age': cm['age'], 'role': cm['role'],
            'traits': cm['traits'], 'address': cm['address'], 'voice': cm['voice'],
            'invariants': cm['invariants'],
            'behavior_evidence': ev_list, 'disputed': other, 'confidence': conf,
            'views': {k: 'char_%s_%s.png' % (cid, k) for k in ('front', 'side', 'back', 'three_quarter')},
            'expressions': ['中性', '喜', '怒', '哀', '惊', '惧', '厌', '思', '疲', '痛', '嘲', '决'],
            'actions': ['行走', '战斗', '受伤', '交谈', '沉默', '拾取', '回望', '倒下']
        }
        print('  %s：成立 %d 条｜被推翻/无法检验 %d 条｜confidence=%.2f' % (cm['name'], len(ev_list), len(other), conf))
        for x in ev_list: print('    ✓ %s  ← %s' % (x['claim'], x['stat']))
        for x in other:
            mark = {'contested': '⚠ 被日志推翻', 'untested': '○ 无法检验', 'unverified': '✗ 无证据'}[x['status']]
            print('    %s：%s  ← %s' % (mark, x['claim'], x['stat']))

    # ---- L3 关系（定稿局） ----
    rel_tl = defaultdict(list); final_rel = {}
    for e in demo:
        if e['event_type'] == 'relation_change':
            k = '|'.join(sorted([e['context']['a'], e['context']['b']]))
            rel_tl[k].append({'before': e['context']['before'], 'after': e['context']['after'],
                              'flipped': e['context'].get('flipped', False), 'eid': e['eid']})
            final_rel[k] = e['context']['after']
    relations = [{'a': k.split('|')[0], 'b': k.split('|')[1], 'strength': v,
                  'timeline': rel_tl[k],
                  'note': '只降不升' if all(x['after'] <= x['before'] for x in rel_tl[k]) and v < 0 else ''}
                 for k, v in final_rel.items()]
    relations.sort(key=lambda x: x['strength'])

    # ---- L1 正史 ----
    canon = [{'event_id': e['eid'], 'day': e['context']['day'], 'what': e['context']['what'],
              'semantic': e['_semantic']} for e in demo if e['event_type'] == 'irreversible']

    # ---- L0 manifest ----
    raw = open(DEMO, 'rb').read()
    manifest = {
        'asset_id': 'nap_liuyi_v01', 'name': '柳驿·三人',
        'version': '0.1.0', 'build': META_D['build'], 'created_at': '2026-10-18',
        'source_build': 'liuyi@%s' % META_D['build'],
        'license': {'scope': 'self', 'territory': 'CN', 'term': 'perpetual', 'exclusivity': 'exclusive'},
        'provenance': {'capture_method': 'self_build',
                       'log_hash': 'sha256:' + hashlib.sha256(raw).hexdigest()[:32],
                       'consent_ref': 'N/A（自研游戏，无第三方玩家数据）',
                       'sessions_aggregated': ns, 'events_total': sum(len(v) for v in sessions.values())},
        'ai_label': {'explicit': '本内容由 AI 辅助生成；人物与情节源自《七日·柳驿》玩家行为日志',
                     'implicit': {'c2pa': 'pending', 'metadata_key': 'nap_liuyi_v01'}},
        'registration': '未登记（本地存证见 provenance.log_hash）'
    }

    render = {}
    for cid, c in characters.items():
        render[cid] = {
            'prompt_template': '%s，%d岁，%s，%s；外观锚点：%s' % (
                c['name'], c['age'], c['role'], '、'.join(c['traits']), '、'.join(c['invariants'][:1])),
            'negative': '不得违反：' + '；'.join(c['invariants']),
            'refs': {'lora': 'lora_%s_v0.1.safetensors' % cid, 'seed': 20261018,
                     'ip_adapter': 'char_%s_34.png' % cid},
            'assertions': c['invariants']
        }

    nap = {
        'L0_manifest': manifest,
        'L1_world': {'title': META_D['title'],
                     'rules': ['五日之内必须撑到雪停', '离开驿站视为放弃驿丞身份'],
                     'timeline': '第一夜 → 第五夜', 'factions': ['柳驿', '山中狼群', '外来流民']},
        'L2_character': characters,
        'L3_relation': relations,
        'L4_chronicle': {'chapters': chapters, 'canon_events': canon,
                         'pov_candidates': ['hanqi', 'liuniang', 'ashi'],
                         'dramatic_ranking': [{'node': r['node'], 'score': r['score']} for r in ranked]},
        'L5_scene': [{'node': n, **STAGING[n], 'note': STAGING_NOTE[n]} for n in STAGING],
        'L6_render': render,
        'L7_derivatives': []
    }
    jdump(nap, P('assets', 'NAP_v0.1.json'))
    print('\n  → assets/NAP_v0.1.json 正史 %d / 角色 %d / 关系 %d / 章节 %d / 模板 %d'
          % (len(canon), len(characters), len(relations), len(chapters), len(render)))
    return nap

# ============================================================
# S5 渲染简报（交给下游写手 / LLM 的输入）
# ============================================================
def s5_brief(nap, demo, ranked):
    hr('S5 渲染简报：同一份资产 → 四个产物')
    chars = nap['L2_character']
    best = ranked[0]; second = ranked[1]

    # 定稿局的实际台词（产物只能引用这些，不许新编）
    lines = [{'who': e['context']['character'], 'line': e['context']['line'], 'eid': e['eid']}
             for e in demo if e['event_type'] == 'dialogue']

    beats = []
    for b in split_beats(demo):
        d = next((e for e in b['events'] if e['event_type'] == 'decision'), None)
        if d is None: continue
        beats.append({
            'node': b['node'], 'day': b['day'], 'title': NODES[b['node']]['title'],
            'text': NODES[b['node']]['text'],
            'choice': d['context']['option_label'],
            'outcome': next((e['context']['text'] for e in b['events'] if e['event_type'] == 'outcome'), ''),
            'irreversible': [e['context']['what'] for e in b['events'] if e['event_type'] == 'irreversible'],
            'dwell_ms': d['context']['dwell_ms'],
            'score': next(r['score'] for r in ranked if r['node'] == b['node'])
        })

    common = {
        'asset_version': nap['L0_manifest']['version'],
        'ai_label': nap['L0_manifest']['ai_label']['explicit'],
        'canon_forbidden': [c['what'] for c in nap['L4_chronicle']['canon_events']],
        'banned_claims': {k: [u['claim'] for u in v['disputed']] for k, v in chars.items()},
        'confidence': {k: v['confidence'] for k, v in chars.items()},
    }

    brief = {
        'meta': common,
        'source_beats': beats,
        'lines_allowed': lines,
        'relations_final': {('%s·%s' % (NAME[r['a']], NAME[r['b']])): r['strength'] for r in nap['L3_relation']},
        'outputs': {
            'script': {
                'spec': '1 集，1.5 分钟，场景 ≤3，出场角色 ≤4，必须有 hook/turn/cliff',
                'primary_beat': best['node'], 'secondary_beat': second['node'],
                'must_use_lines': [l for l in lines],
                'forbid': ['不得新增日志中不存在的事件', '不得让已死角色出场']
            },
            'novel': {
                'spec': '单章 2,500–3,000 字，单一 POV，第 1–3 日',
                'pov': 'liuniang',
                'pov_reason': '三人在 %s 中的证据强度：%s｜选择柳娘是因为她在"最后一副药"这场里是唯一有权做决定的人' % (
                    '定稿局', '、'.join('%s %.2f' % (v['name'], v['confidence']) for v in chars.values())),
                'forbid': ['不得写第 5 日之后', '不得使用未证实的人设']
            },
            'commentary': {
                'spec': '3 分钟口播稿（≈750 字），前 3 秒钩子，每 20 秒一个信息增量',
                'angle': '以"药箱空了"这个代价为主线，反推玩家的每一个选择',
                'must_mention': [c['what'] for c in nap['L4_chronicle']['canon_events']]
            },
            'video': {
                'spec': '60 秒，12 个镜头，每镜头 ≤5 秒',
                'beat_order': [best['node'], second['node'], 'd5_last'],
                'per_shot_required': ['景别', '运镜', '画面', '生成 prompt', '不可变锚点'],
                'cost_basis': '可灵 1080p 含音轨 $0.14/秒；60 秒 × 5 次重试 ≈ $42 ≈ ¥300（后期筛选用 480p）'
            }
        }
    }
    jdump(brief, P('outputs', 'render_brief.json'))
    print('  → outputs/render_brief.json')
    print('  主场景 %s（%.3f）｜次场景 %s（%.3f）' % (best['node'], best['score'], second['node'], second['score']))
    print('  可用台词 %d 句｜正史禁区 %d 条｜被推翻/无法检验的人设 %d 条' % (
        len(lines), len(common['canon_forbidden']),
        sum(len(v) for v in common['banned_claims'].values())))
    print('  四产物：剧本 / 小说 / 解说 / 视频分镜 —— 共用同一份 L2/L3/L4，不重复造')
    return brief

def main():
    print('\n《七日·柳驿》→ NAP → 四产物｜六段管线')
    sessions, issues, demo = s1_normalize()
    beats, edges, turning = s2_causal(demo)
    chapters, ranked = s3_dramatic(beats)
    nap = s4_asset(chapters, ranked, sessions, demo)
    jdump({'issues': issues, 'edges': edges, 'turning_points': turning},
          P('data', 'causal_graph.json'))
    s5_brief(nap, demo, ranked)
    hr('S6 一致性回归')
    print('  运行：python pipeline/regress.py（需要 outputs/ 下已有成稿）')

if __name__ == '__main__':
    main()
