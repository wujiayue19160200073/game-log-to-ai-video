# -*- coding: utf-8 -*-
"""
S3 NAP 补充 + S4 提示词包生成。

产出两个东西：
  1. `NAP_v0.2.json` —— 在 V4 的 NAP v0.1 基础上补齐【缺失字段】：
       L2.persona / L2.forbidden / L2.arc
       L6.negatives（顶层） / L6.style_bible / L6.model_registry
       L4.facts（numeric_claims 带 scope，解决 D6「46 还是 902」）
     补的字段全部标 `derived_from`，说明它是从哪个已有字段推出来的。
     **不凭空造事实**：能被 NAP 已有字段支撑的才补，撑不住的写进 `forbidden` 或 `banned`。

  2. `prompt_pack_v0.1.json` —— 结构化提示词包，承载 narrative-lead 的四层约束：
       L-A 事实层 / L-B 人设层 / L-C 风格层 / L-D 产物层
     （narrative-lead 的 02 文档用 L1/L2/L3/L4 命名同一组层，本包两套名字都记，
      字段名一律对齐他的 schema，避免各写各的。）

     每个 shot 的 prompt 都带 `trace`，写明它由 NAP 的哪些字段支撑、
     引用了哪些 event_id —— 这是 V4 §4 S5「回写 L7.derivatives」的落地形态。
"""

import hashlib
import json
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compliance                                       # noqa: E402  标识文案唯一读取入口

# ---------------------------------------------------------------- 风格锚（单一真值）

#: L3 风格层的 style_line —— 逐字进每一个生图/生视频 prompt（narrative-lead §2.4 铁律 2）
STYLE_LINE = ('19th-century northern courier station, deep winter snow night, '
               'oil-lamp and stove-fire as the only warm source, cold blue moonlight elsewhere, '
               'film grain, low saturation, shallow depth of field, East European / Nordic realism')

#: L6.negatives 段 1：画质类（跨镜头常量）
NEGATIVES_QUALITY = [
    'blur', 'flicker', 'distorted face', 'warped limbs', 'deformed hands', 'extra fingers',
    'low quality', 'artifacts', 'glitch', 'text overlay', 'watermark', 'modern objects',
    'neon colors', 'cartoon or anime faces',
]

#: L6.negatives 段 2：世界规则类（由 L1.world.rules 与 timeline 派生）
NEGATIVES_WORLD = [
    'electric light', 'electricity', 'modern signage', 'printed signage',
    'contemporary clothing', 'glasses', 'wristwatch', 'plastic',
]

#: 角色英文指称串 —— 全表唯一，A18（跨镜头指称一致）靠它判定。
#: 取自 NAP 的 role 字段，**不写 "soldier"**（V4 Demo 用 old soldier 与 role='驿卒' 语义错位，D14）
CHAR_EN = {
    'hanqi': {
        'ref': '@hanqi_ref',
        'designation': 'the lean man in the dark brown hemp courier coat',
        'role_en': 'courier',
    },
    'liuniang': {
        'ref': '@liuniang_ref',
        'designation': 'the woman in the dark blue cotton robe',
        'role_en': 'healer woman',
    },
    'ashi': {
        'ref': '@ashi_ref',
        'designation': 'the lean sixteen-year-old stable boy',
        'role_en': 'stable boy',
    },
}

#: 视觉外观锚 —— **只放 NAP 里有出处的**。
#: V4 Demo 分镜表写了「左眉尾浅疤 / 发髻低挽 / 灰白短须 / 指甲短平」，NAP 里全无出处（D15），
#: 这类凭空发明的细节会把幻觉写进渲染约束。这里只保留 invariants 中【画幅内可见】的那一条。
VISUAL_ANCHORS = {
    'hanqi': [
        {'text': '左手小指断了一截', 'source': 'L2_character.hanqi.invariants[0]',
         'en': 'left little finger missing its tip', 'visual': True},
    ],
    'liuniang': [],   # NAP 里没有画幅内可判定的外观锚 —— 留空，不发明
    'ashi': [],       # 同上
}

#: NAP 里【非视觉】的 invariants —— 它们约束文本层，不进 image prompt
NON_VISUAL_INVARIANTS = {
    'hanqi': ['从不主动说"对不起"', '一句话不超过十五个字'],
    'liuniang': ['称阿石为"石头"', '救人不问代价，但事后一定讨回来', '从不饮酒'],
    'ashi': ['口癖"我能行"', '紧张时摸后颈', '从不在人前哭'],
}

#: 叙事层规则（必须可判定，narrative-lead §2.4 铁律 3）
NARRATIVE_RULES = [
    '每个具体事件或物件必须在 NAP 的 canon / beat 原文 / behavior_evidence 里有出处，否则不得写入正文',
    '每章至少 2 处必须来自 behavior_evidence 的行为细节',
    '单一 POV 限知视角，禁止全知',
    '环境描写不超过该段字数的 40%',
    '引号句必须原样来自 allowed_dialogue，不得改字、不得新造',
]

#: 角色声纹规则（从 NAP voice + invariants 派生）
VOICE_RULES = {
    'hanqi': {'max_line_chars': 15, 'rate': '慢', 'timbre': '沙', 'no_apology': True,
              'edge_tts_voice': 'zh-CN-YunxiNeural'},
    'liuniang': {'rate': '稳', 'timbre': '清', 'never_drinks': True,
                 'edge_tts_voice': 'zh-CN-XiaoxiaoNeural'},
    'ashi': {'rate': '快', 'timbre': '亮', 'max_lines_per_ep': 1,
             'edge_tts_voice': 'zh-CN-YunyangNeural'},
}


# ---------------------------------------------------------------- invariants → 可执行规则

def invariant_to_rule(inv):
    """把一条 invariant（自然语言）翻译成机器可判定的规则。

    返回 None 表示这条 invariant **不可自动判定**（属于 soft trait，
    需要 LLM-judge + 人工金标准，不能写成确定性断言 —— narrative-lead §3.4）。

    这是「invariants → 断言」的唯一入口：断言集与角色资产从同一张表长出来，
    所以不可能出现「断言和资产对不上」。
    """
    if '不超过十五个字' in inv or '不超过15个字' in inv:
        return {'assert_type': 'char_limit', 'detection': 'regex_len', 'threshold': 15,
                'scope': 'dialogue', 'forbidden_text': '「%s」的台词超过 15 个字'}
    if '对不起' in inv:
        return {'assert_type': 'forbidden_word', 'detection': 'wordlist',
                'wordlist': ['对不起', '抱歉', '对不住', '是我错', '我错了', '我没护住'],
                'scope': 'dialogue', 'forbidden_text': '「%s」说了道歉'}
    if '左手小指' in inv or '断了一截' in inv:
        return {'assert_type': 'forbidden_pattern', 'detection': 'regex',
                'pattern': r'(右手|完好的左手|五指齐全)[^。！？\n]{0,10}(小指|手指)',
                'scope': 'text',
                'forbidden_text': '「%s」的断指位置被写成右手或完好'}
    if '石头' in inv:
        return {'assert_type': 'address_map', 'detection': 'address',
                'scope': 'dialogue', 'forbidden_text': '「%s」称阿石时没用「石头」'}
    if '饮酒' in inv or '酒' in inv:
        return {'assert_type': 'forbidden_word', 'detection': 'wordlist',
                'wordlist': ['喝酒', '喝干', '饮酒', '敬酒', '喝酒了'],
                'scope': 'text', 'forbidden_text': '「%s」饮酒'}
    if '人前哭' in inv or '哭' in inv:
        return {'assert_type': 'forbidden_pattern', 'detection': 'regex',
                'pattern': r'阿石[^。！？\n]{0,16}(哭|流泪|掉泪|抽泣)',
                'scope': 'text', 'forbidden_text': '「%s」在人前哭'}
    if '摸后颈' in inv:
        return {'assert_type': 'forbidden_pattern', 'detection': 'regex',
                'pattern': r'阿石[^。！？\n]{0,16}(不见人影|失踪|离开驿站|走掉)',
                'scope': 'text', 'forbidden_text': '「%s」消失了（紧张时摸后颈的锚点未兑现）'}
    return None


def build_forbidden(cid, char):
    """L2.forbidden —— 从 invariants + 能力映射派生，每条带出处。"""
    out = []
    for inv in char.get('invariants', []):
        rule = invariant_to_rule(inv)
        if rule:
            out.append({
                'text': rule['forbidden_text'] % char['name'],
                'source_invariant': inv,
                'assert_type': rule['assert_type'],
                'detection': rule['detection'],
            })
        else:
            out.append({
                'text': '不得违反「%s」' % inv,
                'source_invariant': inv,
                'assert_type': 'undecidable_by_rule',
                'detection': 'manual_or_judge',
            })
    # NAP v0.1 没有 forbidden 字段，这里补的是从「能力边界」派生的（narrative-lead D19）
    extra = {
        'hanqi': [{'text': '不得出现完整的左手五指（NAP invariants：左手小指断了一截）',
                   'source_invariant': '左手小指断了一截',
                   'assert_type': 'forbidden_pattern', 'detection': 'regex'}],
        'liuniang': [{'text': '不得写「药箱里还有药」（NAP canon：药箱从此是空的）',
                      'source_invariant': 'L4_chronicle.canon_events',
                      'assert_type': 'forbidden_pattern', 'detection': 'regex'}],
        'ashi': [{'text': '不得写「口癖我能行」为渲染约束（该 claim 在 NAP 中 status=untested）',
                  'source_invariant': 'L2_character.ashi.disputed',
                  'assert_type': 'forbidden_pattern', 'detection': 'regex'}],
    }
    out.extend(extra.get(cid, []))
    return out


# ---------------------------------------------------------------- NAP 补充

def supplement_nap(nap, log, sessions_aggregated=21, events_total=902):
    """在 NAP v0.1 上补齐缺失字段，产出 NAP v0.2（不修改 v0.1 原件）。

    补的每一项都写 `derived_from`，能追到 v0.1 的哪个字段。
    """
    nap = json.loads(json.dumps(nap))       # 深拷贝，不改原件
    chars = nap['L2_character']

    # ---- L2.persona / forbidden / arc ----
    for cid, ch in chars.items():
        ch['persona'] = {
            'traits': ch.get('traits', []),
            'values': [],          # v0.1 无依据 → 留空，不编
            'taboos': [],
            'derived_from': 'L2_character.%s.traits' % cid,
            'note': 'values/taboos 在 v0.1 中无出处，按「不凭空造事实」原则留空',
        }
        ch['forbidden'] = build_forbidden(cid, ch)
        # arc：从 L3 关系的最终强度 + L4 章节里的转折点推
        rel_final = {}
        for r in nap['L3_relation']:
            rel_final.setdefault(r['a'], []).append((r['b'], r['strength']))
            rel_final.setdefault(r['b'], []).append((r['a'], r['strength']))
        mine = rel_final.get(cid, [])
        ch['arc'] = {
            'start_state': '在柳驿当%s，尚未为任何人事付出过不可逆代价' % ch.get('role', '—'),
            'end_state': ('与 %s 的关系净值 %s' % ('、'.join(b for b, _ in mine),
                                                '、'.join(str(s) for _, s in mine))
                          if mine else '—'),
            'turning_points': [e['event_id'] for e in nap['L4_chronicle']['canon_events']],
            'derived_from': 'L3_relation[*].strength + L4_chronicle.canon_events[*].event_id',
            'note': 'start_state 为叙事性描述，数值部分全部来自关系表',
        }

    # ---- L4.facts：numeric_claims 必须带 scope（修 D6）----
    nap['L4_chronicle']['facts'] = {
        'numeric_claims': [
            {'claim': '定稿局事件总数', 'value': 46, 'unit': '条',
             'source': 'V4 demo/outputs/render_brief.json + V5 exp/frames.json meta.event_count',
             'scope': '单局（本次抓帧的这一局）'},
            {'claim': '对局合计事件数', 'value': events_total, 'unit': '条',
             'source': 'L0_manifest.provenance.events_total',
             'scope': '%d 局合计' % sessions_aggregated},
            {'claim': '聚合局数', 'value': sessions_aggregated, 'unit': '局',
             'source': 'L0_manifest.provenance.sessions_aggregated', 'scope': '资产包聚合口径'},
        ],
        'timeline_bounds': {'min_day': 1, 'max_day': 4,
                            'note': '小说只写第 1–4 日；第 5 日「分粮」留给短剧与解说'},
        'derived_from': 'L0_manifest.provenance + L4_chronicle.chapters',
    }

    # ---- L6 顶层：negatives / style_bible / model_registry ----
    l6 = nap['L6_render']
    l6['negatives'] = {
        'segment_1_quality': NEGATIVES_QUALITY,
        'segment_2_world': NEGATIVES_WORLD,
        'segment_3_asset_derived': {
            cid: [f"{c['name']}：" + r['text'] for r in c['forbidden']
                  if r.get('detection') in ('regex', 'wordlist')]
            for cid, c in chars.items()
        },
        'note': '段 3 只收【图像上看得见的违反形态】；「从不主动道歉」这类无视觉对应的约束不进 negatives',
    }
    l6['style_bible'] = {
        'style_bible_id': 'liuyi_snow_v1',
        'hash': 'sha256:' + hashlib.sha256(STYLE_LINE.encode('utf-8')).hexdigest()[:32],
        'style_line': STYLE_LINE,
        'negatives_global': NEGATIVES_QUALITY + NEGATIVES_WORLD,
        'narrative_rules': NARRATIVE_RULES,
        'voice_rules': VOICE_RULES,
        'note': 'hash 变了才算版本升级；style_line 必须逐字进每个 prompt',
    }
    l6['model_registry'] = [
        {'model': 'gemini-3.1-flash-lite', 'role': '视觉转文字（字段抽取）',
         'source': 'V6 §六 推荐', 'last_regression_pass': None, 'pass_rate': None},
        {'model': 'doubao-seedance-2-5-260628', 'role': '文生视频',
         'source': '火山方舟模型页', 'last_regression_pass': None, 'pass_rate': None},
        {'model': 'kling-v2-6', 'role': '图生视频（备选）',
         'source': '可灵官方文档', 'last_regression_pass': None, 'pass_rate': None},
        {'model': 'doubao-speech-2.0', 'role': '语音合成',
         'source': '火山引擎语音合成文档', 'last_regression_pass': None, 'pass_rate': None},
        {'model': 'edge-tts', 'role': '语音合成（仅内部试听，无商用授权）',
         'source': 'learn.microsoft.com/questions/6007729', 'last_regression_pass': None, 'pass_rate': None},
    ]
    # L6.per-character：把 ip_adapter 的悬空引用修掉（D17），并把视觉锚写进 prompt_template
    for cid, ch in chars.items():
        views = ch.get('views', {})
        anchor_ids = list(views.keys())
        l6[cid]['refs'] = {
            'lora': l6[cid]['refs']['lora'],
            'seed': l6[cid]['refs']['seed'],
            'ip_adapter': 'char_%s_%s.png' % (cid, 'front' if 'front' in anchor_ids else anchor_ids[0]),
            'ip_adapter_status': 'fixed:v0.2 指向 L2_character.%s.views 中真实存在的键' % cid,
            'reference_images': ['char_%s_%s.png' % (cid, v) for v in anchor_ids],
        }
        vis = VISUAL_ANCHORS.get(cid, [])
        l6[cid]['prompt_template'] = (
            '%s，%d岁，%s；外观锚点：%s' % (
                ch['name'], ch['age'], ch['role'],
                '、'.join(v['text'] for v in vis) if vis else '（NAP 中暂无画幅内可判定的外观锚）'))
        l6[cid]['appearance_anchors'] = vis
        # untested 的 claim 不得进 assertions（修 D18）
        banned = [d['claim'] for d in ch.get('disputed', [])]
        l6[cid]['assertions'] = [inv for inv in ch.get('invariants', [])
                                 if not any(b and b[:8] in inv for b in banned)]
        l6[cid]['banned_claims'] = banned

    nap['L0_manifest']['version'] = '0.2.0'
    nap['L0_manifest']['supplement_note'] = (
        'v0.2 在 v0.1 基础上补 L2.persona/forbidden/arc、L4.facts、'
        'L6.negatives/style_bible/model_registry，并修正 refs.ip_adapter 悬空与 untested claim 泄漏')
    nap['L0_manifest']['derived_from'] = 'V4 demo/assets/NAP_v0.1.json'

    # ---- L7.derivatives 回写：导演层氛围细节的权威出处（修 D25 / A20）----
    # 实测：visual-director 定稿表的 must_show 里有 9 项氛围/表演细节
    # （「掌心恰好三截干根」「手指在抖」「柳娘深蓝布袄」…），NAP 正史事实里没有，
    # A20 会正确报 fail。按 V4 §4 S5「回写 L7.derivatives」把它们连同出处登记进 L7，
    # 让 must_show 能追溯到具体资产字段 —— **而不是放宽 A20 让它恒真**：
    # 断言仍会抓「pack 里手写了一个不在任何权威表的 must_show」（反例已证明）。
    director_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'assets', 'L5_scene_shots_v1.json')
    if isinstance(nap.get('L7_derivatives'), list) and os.path.exists(director_path):
        with open(director_path, encoding='utf-8') as f:
            director = json.load(f)
        cues = []
        for i, row in enumerate(director.get('L5_scene', [])):
            for cue in (row.get('must_show') or []):
                cues.append({
                    'shot_id': 'S%02d' % row['shot_index'],
                    'cue': cue,
                    'source': 'visual-director:L5_scene_shots_v1.json#L5_scene[%d].must_show' % i,
                    'note': '导演层氛围/表演细节，非正史事实；不进 L2 人设锚',
                })
        nap['L7_derivatives'].append({
            'derivative_id': 'director_atmosphere_cues_v1',
            'derived_from': 'visual-director:L5_scene_shots_v1.json',
            'kind': 'visual_cue_registry',
            'cues': cues,
            'note': '供 A20 校验 must_show 是否有权威出处；这些 cue 不是 NAP 正史事实，'
                    '仅用于画面分镜，不参与角色一致性判定',
        })
    return nap


# ---------------------------------------------------------------- 四层构建

def build_layer_a(nap, log):
    """L-A 事实层（= narrative-lead 的 L1 facts）。"""
    chars = nap['L2_character']
    allowed = []
    for e in log:
        if e['event_type'] == 'dialogue':
            allowed.append({'who': e['context']['character'], 'line': e['context']['line'],
                            'eid': e.get('eid')})
    address = []
    for cid, ch in chars.items():
        for other, term in (ch.get('address') or {}).items():
            address.append({'from': cid, 'to': other, 'term': term})
    canon = [{'event_id': c['event_id'], 'day': c['day'], 'what': c['what'],
              'immutability': 'irreversible',
              'must_appear_in': ['novel', 'script', 'commentary']}
             for c in nap['L4_chronicle']['canon_events']]
    return {
        'layer': 'L-A', 'alias_in_narrative_lead_doc': 'L1', 'name': '事实层',
        'canon': canon,
        'forbidden_events': [
            {'text': '药箱里还有药', 'reason': '与 %s 矛盾' % nap['L4_chronicle']['canon_events'][2]['event_id'],
             'source_event_id': nap['L4_chronicle']['canon_events'][2]['event_id']},
            {'text': '韩七右手仍能拉弓', 'reason': '与 %s 矛盾' % nap['L4_chronicle']['canon_events'][1]['event_id'],
             'source_event_id': nap['L4_chronicle']['canon_events'][1]['event_id']},
            {'text': '马厩还在', 'reason': '与 %s 矛盾' % nap['L4_chronicle']['canon_events'][0]['event_id'],
             'source_event_id': nap['L4_chronicle']['canon_events'][0]['event_id']},
        ],
        'timeline_bounds': nap['L4_chronicle']['facts']['timeline_bounds'],
        'numeric_claims': nap['L4_chronicle']['facts']['numeric_claims'],
        'allowed_dialogue': allowed,
        'address_map': address,
    }


def build_layer_b(nap):
    """L-B 人设层（= narrative-lead 的 L2 personas）。hard / soft / banned 三分类。"""
    chars = nap['L2_character']
    out = {}
    for cid, ch in chars.items():
        hard, soft, banned = [], [], []
        for inv in ch.get('invariants', []):
            rule = invariant_to_rule(inv)
            if rule:
                hard.append({'text': inv, 'assert_type': rule['assert_type'],
                             'detection': rule['detection'],
                             'threshold': rule.get('threshold'),
                             'wordlist': rule.get('wordlist'),
                             'pattern': rule.get('pattern'),
                             'scope': rule.get('scope'),
                             'evidence_event_ids': [e['event_id'] for e in
                                                    sum([c.get('event_refs', []) for c in ch.get('behavior_evidence', [])], [])
                                                    if cid in e.get('what', '')][:4]})
            else:
                soft.append({'text': inv, 'assert_type': 'undecidable_by_rule',
                             'detection': 'manual_or_judge'})
        for ev in ch.get('behavior_evidence', []):
            soft.append({'claim': ev['claim'], 'evidence_event_ids': [e['event_id'] for e in ev.get('event_refs', [])],
                         'support_sessions': ev.get('support_sessions'), 'stat': ev.get('stat'),
                         'usage': '可作为动机解释，不可作为必然行为'})
        for d in ch.get('disputed', []):
            banned.append({'claim': d['claim'], 'status': d['status'], 'reason': d.get('reason'),
                           'usage': '禁止作为性格断言'})
        out[cid] = {
            'character_id': cid, 'name': ch['name'], 'confidence': ch.get('confidence'),
            'hard_invariants': hard, 'soft_traits': soft, 'banned_claims': banned,
            'forbidden': ch.get('forbidden', []),
            'behavior_whitelist': [{'behavior': ev['claim'],
                                    'source': ev['event_refs'][0]['event_id'] if ev.get('event_refs') else None,
                                    'note': ev.get('stat')}
                                   for ev in ch.get('behavior_evidence', [])],
            'appearance_anchors': VISUAL_ANCHORS.get(cid, []),
            'address': ch.get('address', {}),
            'voice': ch.get('voice', {}),
        }
    return {'layer': 'L-B', 'alias_in_narrative_lead_doc': 'L2', 'name': '人设层', 'characters': out}


def build_layer_c(nap):
    """L-C 风格层（= narrative-lead 的 L3 style_bible）。"""
    sb = nap['L6_render']['style_bible']
    return {
        'layer': 'L-C', 'alias_in_narrative_lead_doc': 'L3', 'name': '风格层',
        'style_bible_id': sb['style_bible_id'], 'hash': sb['hash'], 'style_line': sb['style_line'],
        'negatives_global': sb['negatives_global'], 'narrative_rules': sb['narrative_rules'],
        'voice_rules': sb['voice_rules'],
    }


def build_layer_d(nap):
    """L-D 产物层（= narrative-lead 的 L4 render_contract）。"""
    brief = nap.get('_render_brief', {})
    return {
        'layer': 'L-D', 'alias_in_narrative_lead_doc': 'L4', 'name': '产物层',
        'render_contracts': {
            'script_episode': {
                'product': 'script_episode', 'duration_sec': 90,
                'hard_limits': {'scenes_max': 3, 'characters_max': 4, 'shots_max': 20,
                                'dialogue_lines_max': 8, 'chars_max': 1800},
                'structure': [
                    {'slot': 'hook', 'window_sec': [0, 3], 'must': ['信息差', '稀缺性'], 'evidence_required': True},
                    {'slot': 'turn', 'window_sec': [25, 45], 'must': ['代价具象化'], 'evidence_required': True},
                    {'slot': 'cliff', 'window_sec': [75, 90], 'must': ['至少两个未决变量'], 'evidence_required': True},
                ],
                'dialogue_policy': {'reuse_only': True, 'allow_new_lines': False,
                                    'source': 'L-A.allowed_dialogue'},
                'assertion_set': ['A1', 'A2', 'A6', 'A7', 'A8'],
            },
            'novel_chapter': {
                'product': 'novel_chapter', 'duration_sec': None,
                'hard_limits': {'chars_min': 2500, 'chars_max': 3000, 'pov_count': 1,
                                'max_day': 4, 'paragraphs_max': 60},
                'structure': [
                    {'slot': 'entry', 'chars_max': 300, 'must': ['角色在做一件有代价的具体事']},
                    {'slot': 'advance', 'chars_range': [900, 1200], 'must': ['每段含一个挂证据的选择']},
                    {'slot': 'cost', 'chars_range': [600, 800], 'must': ['不可逆事件的物证']},
                    {'slot': 'close', 'chars_range': [400, 500], 'must': ['落在账上，不落在感伤上']},
                ],
                'dialogue_policy': {'reuse_only': True, 'allow_new_lines': False,
                                    'source': 'L-A.allowed_dialogue'},
                'assertion_set': ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8'],
            },
            'commentary_3min': {
                'product': 'commentary_3min', 'duration_sec': 180,
                'hard_limits': {'seg_seconds_max': 20, 'seg_chars_range': [80, 100],
                                'segments_min': 9, 'segments_max': 10},
                'structure': [
                    {'slot': 'hook', 'window_sec': [0, 3], 'must': ['具体数量或具体损失']},
                    {'slot': 'increment', 'window_sec': [3, 180], 'must': ['每段一条信息增量']},
                ],
                'dialogue_policy': {'reuse_only': True, 'allow_new_lines': False,
                                    'source': 'L-A.allowed_dialogue'},
                'assertion_set': ['A7', 'A8', 'A9'],
            },
            'video_60s': {
                'product': 'video_60s', 'duration_sec': 58,
                'hard_limits': {'shots': 12, 'shot_seconds_max': 6, 'ratio': '9:16'},
                'structure': [
                    {'slot': 'hook', 'window_sec': [0, 5], 'must': ['稀缺性']},
                    {'slot': 'turn', 'window_sec': [20, 38], 'must': ['代价具象化']},
                    {'slot': 'cliff', 'window_sec': [47, 58], 'must': ['两个未决变量']},
                ],
                'dialogue_policy': {'reuse_only': True, 'allow_new_lines': False,
                                    'source': 'L-A.allowed_dialogue'},
                'assertion_set': ['A10', 'A11', 'A12', 'A13'],
                'duration_note': '58s = 12 镜 4/5/6s 交替（visual-director §2.4 定稿表），'
                                 '留 2s 余量给合规标识段与转场缓冲；'
                                 '**不是** V4 Demo 的 12×5s=60s（全等长是硬伤 B）',
            },
        },
    }


# ---------------------------------------------------------------- 角色锚卡

def build_anchor_cards(nap):
    """角色视觉锚卡 —— 字段定义对齐 visual-director 03 文档 §3.3。

    每个 immutable 项必须绑 assert_id + fail_mode + severity，否则不会被检查 = 等于没写。
    """
    chars = nap['L2_character']
    cards = {}
    for cid, ch in chars.items():
        immutable = []
        for i, inv in enumerate(VISUAL_ANCHORS.get(cid, [])):
            immutable.append({
                'field': 'anchor_%d' % i, 'value': inv['en'],
                'fail_mode': '手部崩坏/左右颠倒' if 'finger' in inv['en'] else '特征漂移',
                'assert_id': 'A2.%s.appearance' % cid, 'severity': 'blocker',
                'nap_source': inv['source'],
            })
        # 只有画幅内可判定的属性才写进 immutable；其余进 tolerant
        tolerant = [
            {'field': 'eye_color', 'value': '深褐', 'note': '低分辨率不可判定，不写进断言',
             'nap_source': None},
            {'field': 'hair', 'value': None, 'note': 'NAP 中无画幅内可判定的外观锚，不发明',
             'nap_source': None},
        ]
        if cid == 'hanqi':
            immutable.append({
                'field': 'right_hand_state', 'value': '第 3 镜之后右手垂落不可用',
                'fail_mode': '把断手画在断手之前', 'assert_id': 'S1.hanqi.right_hand_state',
                'severity': 'blocker', 'nap_source': 'L4_chronicle.canon_events[1]',
            })
        cards[cid] = {
            'id': cid, 'name': ch['name'],
            'identity_lock': {'immutable': immutable, 'tolerant': tolerant},
            'body': {'height_cm': None, 'build': None, 'posture': None,
                     'note': 'NAP v0.1 无体格字段 → 留空，不发明'},
            'wardrobe': {
                'base': {'id': '%s_base_01' % cid,
                         'layers': None, 'materials': None,
                         'colors': None,
                         'must_have': [], 'must_not_have': [],
                         'note': 'NAP v0.1 无服装字段 → 留空。'
                                 '服装锚一旦凭空发明，就会成为第二个幻觉源（D15 同类问题）'},
                'variants': {},
            },
            'reference_pack': {
                'id_images': ['char_%s_%s.png' % (cid, v) for v in ch.get('views', {})],
                'ip_adapter_faceid': {'weight': 0.8, 'note': 'FaceID 权重 0.7–0.85，超过会 uncanny'},
                'lora': {'file': None, 'status': '本阶段不训练（36 镜 < 100 张复用临界点）'},
                'note': '参考图必须用与生视频同一个模型生成（latent space 一致）',
            },
            'probes': {'probe_set_id': '%s_v1' % cid,
                       'assertions': ['A1.%s.persona' % cid, 'A2.%s.appearance' % cid]},
            'confidence': ch.get('confidence'),
            'designation_en': CHAR_EN[cid]['designation'],
            'reference_marker': CHAR_EN[cid]['ref'],
        }
    return cards


# ---------------------------------------------------------------- 分镜与 prompt

#: 本地兜底的镜头表（12×5s = 60s）。
#: ⚠️ 这是**旧口径**：visual-director 的 §2.4 定稿表已把「12 镜全等长」列为硬伤 B，
#:    改为 4/5/6s 交替、总 58s。若 assets/L5_scene_shots_v1.json 存在，以它为准。
SHOT_PLAN = [
    # (beat, 景别, 运镜, 画面, 角色, 时长秒)
    ('d4_fever', '大特写', '固定，微手持呼吸感',
     '一只摊开的手掌，掌心三小截深褐色干根；手指在抖', ['liuniang'], 5),
    ('d4_fever', '中近景', '缓推',
     '药柜前，柳娘背影，药包放在案上未拆；墙上影子很大', ['liuniang'], 5),
    ('d4_fever', '近景', '固定',
     '土炕上阿石的脸，红得发亮，嘴唇干裂；柳娘手背贴上去', ['liuniang', 'ashi'], 5),
    ('d2_wood', '全景（雪）', '白闪后固定',
     '雪地过曝，后院马厩，仰角横梁', [], 5),
    ('d2_wood', '中景', '手持微晃',
     '韩七扛斧站在梁下，老马在画外打响鼻', ['hanqi'], 5),
    ('d2_wood', '特写', '固定',
     '斧刃切进木梁，木屑飞起；斧刃有缺口', ['hanqi'], 5),
    ('d3_wolves', '大远景', '固定，压夜空',
     '雪地上一片绿眼反光，不给实体；马灯倒地', [], 5),
    ('d3_wolves', '近景', '手持',
     '刀刃上雪，右手垂着，血顺着袖口往下滴', ['hanqi'], 5),
    ('d4_fever', '中景', '缓降',
     '韩七蹲在雪地抽烟，手抖，点不着火；柳娘递火', ['hanqi', 'liuniang'], 5),
    ('d4_fever', '近景', '固定',
     '药锅，药汁翻滚，浮一层薄沫，深褐近黑', [], 5),
    ('d5_last', '俯拍', '缓推',
     '灶房一锅稀粥，四只碗，没有第五只', [], 5),
    ('d5_last', '中景', '固定',
     '四只碗围在灶台边，灶火将熄；柳娘把碗里稠的拨给阿石', ['liuniang', 'ashi'], 5),
]

#: 英文景别代号 → 中文（visual-director 的 L5_scene 用英文代号，中文版分镜表用中文）
SHOT_SIZE_CN = {
    'ECU': '大特写', 'CU': '近景', 'MS': '中景', 'MS2': '中近景',
    'LS': '全景', 'ELS': '大远景', 'WS': '全景',
}

#: visual-director 的角色状态 → 本项目的角色 id（state_in/state_out 用于时序断言）
STATE_CHAR = {'hanqi': 'hanqi', 'liuniang': 'liuniang', 'ashi': 'ashi'}


def load_director_shots(assets_dir):
    """读 visual-director 的镜级定稿表（若存在）。

    **它优先于本地兜底表** —— 镜序、镜长、beat_role、must_show/must_not_show、
    ref_assets、visual_evidence 都是导演层 owner 的字段，
    管线不该自己另编一套（V4 Demo 的 12×5s 全等长就是各写各的产物）。
    """
    p = os.path.join(assets_dir, 'L5_scene_shots_v1.json')
    if not os.path.exists(p):
        return None
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def _nap_trace_for_beat(nap, beat, chars_in_shot):
    """为一个 shot 找出 NAP 出处（字段路径 + event_id）。

    canon_events 没有 node 字段，只有 day → 先用 chapters 把 beat 映射到 day，
    再用 day 找 canon 事件。
    角色的行为证据 event_id 也一并挂上 —— 每个有角色出镜的镜头，
    都要能回答「这个角色的这个行为，出处在哪个事件」。
    """
    l5 = next((s for s in nap['L5_scene'] if s['node'] == beat), {})
    chap = next((c for c in nap['L4_chronicle']['chapters'] if c['node'] == beat), {})
    day = chap.get('day')
    canon = [c for c in nap['L4_chronicle']['canon_events'] if c.get('day') == day]
    traces = []
    if l5:
        traces.append('L5_scene[%s]' % beat)
    if chap:
        traces.append('L4_chronicle.chapters[%s]' % chap['id'])
    for cid in chars_in_shot:
        traces.append('L2_character.%s' % cid)
    eids = [c['event_id'] for c in canon]
    # 角色行为证据的本局事件 ID
    for cid in chars_in_shot:
        for ev in nap['L2_character'][cid].get('behavior_evidence', []):
            for e in (ev.get('event_refs') or []):
                if e['event_id'].startswith('demo#') and e['event_id'] not in eids:
                    eids.append(e['event_id'])
    return traces, eids, l5, chap


def build_shots(nap, log, director=None):
    """构建 12 个镜头的完整 prompt 包（含 L-A/B/C/D 四层的引用与 trace）。

    镜头源优先级：visual-director 的 `L5_scene_shots_v1.json` > 本地兜底 SHOT_PLAN。
    用导演表时，镜长、beat_role、must_show/must_not_show、ref_assets、
    visual_evidence（带 event_id）全部来自导演层 owner 的字段。
    """
    chars = nap['L2_character']
    canon_by_id = {c['event_id']: c for c in nap['L4_chronicle']['canon_events']}
    shots = []

    if director:
        rows = director['L5_scene']
        source = 'visual-director:L5_scene_shots_v1.json'
    else:
        rows = []
        for i, (beat, size, move, visual, who, dur) in enumerate(SHOT_PLAN):
            rows.append({'shot_index': i + 1, 'node': beat, 'duration_s': dur,
                         'shot_size': size, 'cam_move': move, 'visual_zh': visual,
                         'ref_assets': [CHAR_EN[c]['ref'] for c in who],
                         'must_show': [], 'must_not_show': [],
                         'visual_evidence': [], 'beat_role': None, 'cause_type': None,
                         'state_in': None, 'state_out': None})
        source = 'local_fallback:SHOT_PLAN（12×5s，visual-director 定稿表缺失时的兜底）'

    for row in rows:
        beat = row['node']
        size = SHOT_SIZE_CN.get(row.get('shot_size'), row.get('shot_size'))
        move = row.get('cam_move')
        dur = row.get('duration_s', 5)
        visual = row.get('visual_zh', '')
        who = _chars_of_refs(row.get('ref_assets') or [])
        traces, eids, l5, chap = _nap_trace_for_beat(nap, beat, who)

        # ---- ① 参考段：只对【画面里出现该角色】的镜头加 @参考 ----
        ref_parts = []
        for cid in who:
            ref_parts.append('%s, %s' % (CHAR_EN[cid]['ref'], CHAR_EN[cid]['designation']))
        seg_ref = ', '.join(ref_parts) if ref_parts else ''

        # ---- ② 外观锚段：只写 NAP 有出处的视觉锚 ----
        anchors = []
        for cid in who:
            for a in VISUAL_ANCHORS.get(cid, []):
                anchors.append(a['en'])
        seg_anchor = ', '.join(anchors) if anchors else ''

        # ---- ③ 动作与运镜段（英文，含光线条件） ----
        light = l5.get('light', 'cold blue night light') if l5 else 'cold blue night light'
        act_en = {
            'd4_fever': 'standing beside an old medicine cabinet with a paper packet on the table',
            'd2_wood': 'standing under a wooden crossbeam in a snow-covered stable yard',
            'd3_wolves': 'standing in falling snow with a short blade, breath fogging',
            'd5_last': 'standing beside a stove in a dark kitchen, steam rising',
        }.get(beat, 'standing still in a snow-lit interior')
        seg_act = '%s, %s, %s, %s, %s' % (act_en, size_en(size), move_en(move), light,
                                           'shallow depth of field')
        prompt_parts = [p for p in (seg_ref, seg_anchor, seg_act, STYLE_LINE) if p]
        prompt = ', '.join(prompt_parts)

        # ---- negatives：通用段 + 导演表的 must_not_show + 角色派生 ----
        neg = list(NEGATIVES_QUALITY) + list(NEGATIVES_WORLD)
        neg += ['fifth person', 'crowd in background', 'character smiling']
        for mns in (row.get('must_not_show') or []):
            neg.append(_neg_of_zh(mns))
        for cid in who:
            for a in VISUAL_ANCHORS.get(cid, []):
                if 'finger' in a['en']:
                    neg.append('intact left hand, all five fingers')
            if cid == 'hanqi' and beat in ('d3_wolves', 'd5_last'):
                neg.append('raising right hand')
                neg.append('right hand gripping the axe')
        if beat == 'd4_fever':
            neg.append('green herbal decoction')
            neg.append('bright green liquid')
        neg = [n for n in dict.fromkeys(neg) if n]

        # ---- 导演表带来的 visual_evidence（带 event_id）→ 追加到 trace ----
        for ev in (row.get('visual_evidence') or []):
            for eid in (ev.get('event_ids') or []):
                if eid not in eids:
                    eids.append(eid)

        shots.append({
            'shot_id': 'S%02d' % row['shot_index'],
            'index': row['shot_index'],
            # 镜级契约字段（visual-director I1/I2）：A27「不可逆事件必须有画面」
            # 依赖 shot_index + visual_evidence[].event_ids 做映射，必须原样带进 pack。
            'shot_index': row['shot_index'],
            'visual_evidence': row.get('visual_evidence') or [],
            'time_in': row.get('time_in'), 'time_out': row.get('time_out'),
            'duration_sec': dur,
            'beat': beat, 'chapter_id': chap.get('id'),
            'beat_role': row.get('beat_role'), 'cause_type': row.get('cause_type'),
            'state_in': row.get('state_in'), 'state_out': row.get('state_out'),
            'shot_size': size, 'cam_move': move,
            'visual_zh': visual,
            'must_show': row.get('must_show') or [],
            'characters_in_frame': who,
            'prompt': prompt,
            'prompt_segments': {
                'L-D_shot': seg_ref,        # 产物层：镜头专属（参考标记）
                'L-B_appearance': seg_anchor,  # 人设层：外观锚
                'L-D_action': seg_act,        # 产物层：动作与运镜
                'L-C_style': STYLE_LINE,      # 风格层：逐字
            },
            'negative_prompt': ', '.join(neg),
            'references': [CHAR_EN[c]['ref'] for c in who],
            'shot_source': source,
            'trace': {
                'nap_fields': traces,
                'event_ids': eids,
                'layer_refs': [
                    'L-A.canon[%s]' % (eids[0] if eids else 'none'),
                    'L-B.characters.%s' % (','.join(who) if who else 'none'),
                    'L-C.style_bible.style_line',
                    'L-D.render_contracts.video_60s',
                ],
                'nap_version': nap['L0_manifest']['version'],
                'director_evidence': row.get('visual_evidence') or [],
            },
        })
    # 时间轴：优先用导演表的 time_in/time_out，缺失则按镜长累加
    if any(s['time_in'] is None for s in shots):
        t = 0.0
        for s in shots:
            s['time_in'] = t
            s['time_out'] = t + s['duration_sec']
            t = s['time_out']
    return shots


def _chars_of_refs(refs):
    """把 ['@hanqi_ref'] 反查成角色 id 列表。"""
    out = []
    for r in refs:
        for cid, info in CHAR_EN.items():
            if r == info['ref'] and cid not in out:
                out.append(cid)
    return out


def _neg_of_zh(text):
    """中文 must_not_show → 英文负面词（只做已知映射，其余原样保留但标 neutral）。"""
    m = {
        '现代物件': 'modern objects', '霓虹色': 'neon colors', '卡通脸': 'cartoon or anime faces',
        '角色微笑': 'character smiling', '第五个人': 'fifth person',
        '完好的斧刃': 'clean new axe blade, unchipped blade edge',
    }
    return m.get(text, text)


def size_en(size):
    m = {'大特写': 'extreme close-up', '特写': 'close-up', '近景': 'close shot',
         '中近景': 'medium close shot', '中景': 'medium shot', '全景（雪）': 'wide shot',
         '大远景': 'extreme wide shot', '俯拍': 'high angle shot'}
    return m.get(size, 'medium shot')


def move_en(move):
    m = {'固定': 'locked-off camera', '固定，微手持呼吸感': 'locked-off camera with faint handheld breathing',
         '缓推': 'slow dolly in', '手持微晃': 'handheld with slight shake', '缓降': 'slow dolly down',
         '白闪后固定': 'white flash then locked-off', '固定，压夜空': 'locked-off, low against the night sky',
         '手持': 'handheld'}
    return m.get(move, 'locked-off camera')


# ---------------------------------------------------------------- BGM / TTS

BGM_PROMPTS = [
    {
        'cue': 'A', 'window_sec': [0, 25], 'emotion': 'tense',
        'prompt': ('Form: 30-second instrumental underscore for a short-form video, single continuous arc, '
                   'no intro build-up, starts immediately at low energy and rises to one hard peak at 12 seconds, '
                   'then sustains and decays to near-silence at the end. One shot, no loop points. '
                   'Instrumentation: felt piano (single note attacks, close-mic\'d), bowed low strings '
                   '(cello, viola) entering at 8 seconds, bowed metal scrape for texture, '
                   'sub-bass sine pulse at 45 Hz, no drum kit, no cymbal, no plucked strings. '
                   'Tempo: 66 BPM, rubato, no visible beat. '
                   'Mood: clinical dread, not horror; restrained tension that tightens rather than startles; '
                   'the feeling of counting remaining resources. '
                   'Texture: early-1970s Nordic folk record, mono, tape saturation at 3.5x, thin and cold, '
                   'close-mic\'d foley presence, large empty room recorded close, no reverb tail longer than 0.8s. '
                   'Avoid: no vocals, no choir, no bright major key, no triumphant brass, no riser sweeps, '
                   'no EDM drop, no piano arpeggios, no glockenspiel, no whistle, no skippable intro.'),
        'source': 'V7 04_声音与音乐层 §1.3 ①',
    },
    {
        'cue': 'B', 'window_sec': [25, 40], 'emotion': 'suspense',
        'prompt': ('Form: 30-second instrumental tension bed for a short-form video, pulse-driven with a '
                   'repeating 4-beat cell that changes exactly once at 16 seconds, ends with a hard stop '
                   'not a fade. Instrumentation: dry low woodblock or muted frame drum as pulse, upright bass '
                   'playing short pizzicato notes on the off-beat, prepared piano with damped felt, one bowed '
                   'metal object, no melodic lead instrument, no synth pads. '
                   'Tempo: 88 BPM, straight, mechanically even on the pulse. '
                   'Mood: impending, workmanlike dread; something is about to be cut; the tension of a '
                   'decision being made by someone who has already decided. '
                   'Texture: 1978 European crime-film score, mono, dry studio, close-mic\'d percussion with '
                   'room reflections, tape hiss, hard transients with no smoothing. '
                   'Avoid: no vocals, no melodic hook, no warm pad, no strings swell, no taiko drum, '
                   'no tribal percussion, no suspense-riser white noise, no horror sting hit, '
                   'no single dramatic piano stab, no choir.'),
        'source': 'V7 04_声音与音乐层 §1.3 ③',
    },
    {
        'cue': 'C', 'window_sec': [40, 60], 'emotion': 'release',
        'prompt': ('Form: 25-second instrumental outro for a short-form video, single sustained texture that '
                   'thickens from three layers to five while getting quieter, ends unresolved on a bare '
                   'low string, deliberately no resolution cadence. '
                   'Instrumentation: low string quartet section (cello, viola, violin 2) playing long '
                   'sustained bowed tones, one lonely English horn or low clarinet phrase, brushed low-level '
                   'noise bed, no percussion. Tempo: 48 BPM, slow, the phrase slightly behind the beat. '
                   'Mood: exhausted tenderness, aftermath of a cost already paid; not sadness, not comfort; '
                   'the specific quiet of clearing a table after someone dies. '
                   'Texture: 1990s Scandinavian chamber recording, small hall, high dynamic range, '
                   'gentle tape hiss, no compression pumping, strings recorded with lots of bow noise. '
                   'Avoid: no vocals, no humming, no piano chords, no major key, no resolution on the tonic, '
                   'no bell, no music box, no celesta, no pad synth, no guitar, no "beautiful moment" swell.'),
        'source': 'V7 04_声音与音乐层 §1.3 ②',
    },
]

#: TTS 情绪标注 —— 依据【关键词】而非情绪词（audio-lead §1.5 P3）
EMOTION_KEYWORDS = [
    (('空', '死', '断', '赔光', '没了', '冻毙', '归零'), 'sad', 4),
    (('代价', '后果', '不可逆', '从此'), 'sad', 3),
    (('注意', '它从不', '真正的', '机制', '关键'), 'neutral', 4),
    (('第一次', '终于', '还在', '一起'), 'happy', 3),
]


def emotion_for(text):
    """按关键词给一段 TTS 文本打情绪标记（确定性规则，可复现）。"""
    for kws, emo, scale in EMOTION_KEYWORDS:
        if any(k in text for k in kws):
            return emo, scale
    return 'neutral', 3


def build_tts_track(shots, nap):
    """给每个镜头配一句解说 + 情绪标记 + 音色。

    句子全部由 NAP 字段拼成（不新编事实），并标注出处。
    镜头顺序与 visual-director 的定稿表一致，所以解说句也按新镜序排。
    """
    canon = nap['L4_chronicle']['canon_events']
    chars = nap['L2_character']
    lines = [
        ('药箱空了。', canon[2]['event_id'], 'liuniang', 'zh-CN-XiaoxiaoNeural'),
        ('柳娘把最后一副药下了。她擦了半夜药箱。', canon[2]['event_id'], 'liuniang', 'zh-CN-XiaoxiaoNeural'),
        ('阿石烧到骨头里。柳娘的手背贴上他的额头。', canon[2]['event_id'], 'liuniang', 'zh-CN-XiaoxiaoNeural'),
        ('韩七站在门框外，半边身子在暗处。他要说话。', 'L4_chronicle.chapters[ch04].hook',
         'hanqi', 'zh-CN-YunxiNeural'),
        ('驿丞的手按下药包。画面里没有脸。', 'L4_chronicle.chapters[ch04].turn',
         'liuniang', 'zh-CN-XiaoxiaoNeural'),
        ('雪把马厩埋了。柴堆见底，撑不到雪停。', 'L4_chronicle.chapters[ch02].hook',
         'liuniang', 'zh-CN-XiaoxiaoNeural'),
        ('那根横梁是韩七亲手搭的。他自己动的手。', canon[0]['event_id'], 'hanqi', 'zh-CN-YunxiNeural'),
        ('斧刃有缺口。他一斧一斧劈开自己的梁。', canon[0]['event_id'], 'hanqi', 'zh-CN-YunxiNeural'),
        ('他从梁上取下刀。手抖，刀掉了一次又捡起。', canon[1]['event_id'], 'hanqi', 'zh-CN-YunxiNeural'),
        ('他出去四十分钟。回来时右手垂着，血往下滴。', canon[1]['event_id'], 'hanqi', 'zh-CN-YunxiNeural'),
        ('一锅稀得能照见人影的粥。四个人分着喝。', 'L4_chronicle.chapters[ch05].turn',
         'liuniang', 'zh-CN-XiaoxiaoNeural'),
        ('倒扣的空药箱。柳娘拿布擦。窗外雪里两点绿眼反光。', canon[2]['event_id'],
         'liuniang', 'zh-CN-XiaoxiaoNeural'),
    ]
    track = []
    for shot, (text, src, cid, voice) in zip(shots, lines):
        emo, scale = emotion_for(text)
        track.append({
            'shot_id': shot['shot_id'],
            'text': text,
            'emotion': emo, 'emotion_scale': scale,
            'voice': voice,
            'speaker_char': cid,
            'source': src,
            'is_fixture': True,
        })
    return track


# ---------------------------------------------------------------- 提示词包总装

def build_prompt_pack(nap, log, mode, fixture_note=None, director=None):
    """组装完整的提示词包 JSON。"""
    layer_a = build_layer_a(nap, log)
    layer_b = build_layer_b(nap)
    layer_c = build_layer_c(nap)
    layer_d = build_layer_d(nap)
    shots = build_shots(nap, log, director=director)
    tts = build_tts_track(shots, nap)
    for s, t in zip(shots, tts):
        s['tts'] = {k: t[k] for k in ('text', 'emotion', 'emotion_scale', 'voice', 'source')}
        s['bgm_cue'] = 'A' if s['time_in'] < 25 else ('B' if s['time_in'] < 40 else 'C')

    pack = {
        'schema_version': '0.1.0',
        'asset_version': nap['L0_manifest']['version'],
        'generated_by': {
            'mode': mode,
            'pipeline': 'V7 demo/pipeline/run_all.py',
            'is_fixture': mode == 'fixture',
            'fixture_notice': fixture_note,
        },
        'layer_mapping': {
            'L-A': '事实层（narrative-lead 02 文档称 L1 facts）',
            'L-B': '人设层（narrative-lead 02 文档称 L2 personas）',
            'L-C': '风格层（narrative-lead 02 文档称 L3 style_bible）',
            'L-D': '产物层（narrative-lead 02 文档称 L4 render_contract）',
        },
        'L-A': layer_a, 'L-B': layer_b, 'L-C': layer_c, 'L-D': layer_d,
        'character_anchor_cards': build_anchor_cards(nap),
        'shots': shots,
        'bgm_prompts': BGM_PROMPTS,
        'tts_track': tts,
        'provenance': {
            'nap_asset_id': nap['L0_manifest']['asset_id'],
            'nap_version': nap['L0_manifest']['version'],
            'log_hash': nap['L0_manifest']['provenance']['log_hash'],
            'capture_method': nap['L0_manifest']['provenance']['capture_method'],
            # 标识文案一律走契约权威源（compliance），不复制 V4 的 L0_manifest.ai_label：
            # V4 那份含「AI 辅助」旧措辞，直接复制会让违规文案在每次重跑时复活。
            'ai_label': {
                'corner_badge': compliance.badge_text(),
                'audio_prompt': compliance.audio_prompt(),
                'product_video': compliance.product_label('video'),
                'accepted_phrases': compliance.accepted_phrases(),
                'source': 'V7/04_prompt_layers.json#L0_ai_label_canonical',
            },
        },
    }
    return pack
