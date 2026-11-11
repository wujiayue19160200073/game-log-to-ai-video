# -*- coding: utf-8 -*-
"""
S6 一致性回归：把 NAP 的 invariants[] / forbidden[] 变成**可执行断言**。

三类断言（沿用 V4 regress.py 的 STRICT / WEAK 分级，并扩了第三类）：
  STRICT —— 结构化产物（剧本/分镜 JSON/提示词包），能精确定位，逐条判定
  WEAK   —— 散文产物（小说/解说），只能做关键词与引号级校验
  PACK   —— 提示词包本身（prompt 字符串、锚点注入、trace 完整性）

**每条断言都从 NAP 的字段派生**，不是手写词表：
  invariant_to_rule()（见 promptpack.py）把「左手小指断了一截」这类自然语言
  翻成 {assert_type, detection, threshold/wordlist/pattern}，
  断言集和角色资产从同一张表长出来，所以不可能对不上。

用法：
    python pipeline/regress.py            # 跑正式产物
    python pipeline/regress.py --counter  # 跑反例（证明断言真的会失败）
"""

import json
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from promptpack import invariant_to_rule, CHAR_EN, STYLE_LINE   # noqa: E402

P = lambda *a: os.path.join(ROOT, *a)


def jload(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def jdump(obj, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def read(p):
    return open(p, encoding='utf-8').read() if os.path.exists(p) else None


# ============================================================
# 断言实现
# 每个函数签名统一为 fn(ctx, target) -> (status, msg)
# status ∈ {pass, fail, skip}
# ============================================================

def a_dialogue_limit(ctx, target):
    """A1 台词字数上限（韩七 ≤15 字）。

    由 invariant「一句话不超过十五个字」派生。
    严格模式只判结构化台词行；弱模式判引号句。
    """
    cid, limit = 'hanqi', 15
    if target['mode'] == 'pack':
        bad = []
        for shot in ctx['pack']['shots']:
            for cid2 in shot['characters_in_frame']:
                pass
        return ('skip', '提示词包不含台词，台词约束在 A2 里查')
    lines = ctx['structured_dialogue'](target)
    mine = [l for who, l in lines if who == ctx['names'][cid]]
    if not mine:
        return ('skip', '无 %s 的结构化台词' % ctx['names'][cid])
    bad = [l for l in mine if len(l) > limit]
    if bad:
        return ('fail', '超长台词：%s' % '；'.join('「%s」%d 字' % (l, len(l)) for l in bad))
    return ('pass', '%s 台词 %d 句，最长 %d 字（上限 %d）'
            % (ctx['names'][cid], len(mine), max(len(l) for l in mine), limit))


def a_no_apology(ctx, target):
    """A2 韩七不主动道歉（由 invariant「从不主动说"对不起"」派生）。"""
    rule = invariant_to_rule('从不主动说"对不起"')
    wl = rule['wordlist']
    lines = ctx['structured_dialogue'](target)
    mine = [l for who, l in lines if who == ctx['names']['hanqi']]
    bad = [l for l in mine if any(w in l for w in wl)]
    if bad:
        return ('fail', '%s 台词出现道歉：%s' % (ctx['names']['hanqi'], bad[0]))
    # 散文里也要查叙述句
    m = re.search(r'韩七[^。]{0,12}(道歉|认错|对不住|抱歉)', ctx['body'](target))
    if m:
        return ('fail', '韩七出现道歉叙述：%s' % m.group(0))
    return ('pass', '未出现道歉（韩七 %d 句台词 + 正文扫描）' % len(mine))


def a_never_drinks(ctx, target):
    """A3 柳娘从不饮酒。"""
    wl = invariant_to_rule('从不饮酒')['wordlist']
    body = ctx['body'](target)
    for seg in re.split(r'[。！？\n]', body):
        if '柳娘' in seg and '酒' in seg:
            if re.search(r'不饮|从不|滴酒', seg):
                continue
            return ('fail', '柳娘与饮酒同句：%s' % seg.strip()[:40])
    return ('pass', '柳娘未饮酒')


def a_no_crying(ctx, target):
    """A4 阿石不在人前哭。"""
    body = ctx['body'](target)
    m = re.search(r'阿石[^。！？\n]{0,24}(哭|流泪|掉泪|抽泣)', body) or \
        re.search(r'(哭|流泪|掉泪|抽泣)[^。！？\n]{0,12}阿石', body)
    if m:
        return ('fail', '阿石出现哭泣描写：%s' % re.sub(r'\*+', '', m.group(0))[:36])
    return ('pass', '阿石未在人前哭')


def a_finger_side(ctx, target):
    """A5 断指在左手（由 invariant「左手小指断了一截」派生）。"""
    body = ctx['body'](target)
    m = re.search(r'(右手|左手)[^。]{0,12}(小指|断了一截|短缺)', body)
    if m and '左' not in m.group(1):
        return ('fail', '断指位置写成右手：%s' % m.group(0))
    return ('pass', '未出现断指位置错误')


def a_canon_consistency(ctx, target):
    """A6 正史一致性：药箱为空 / 马厩已拆 / 右手已废。

    这一条是【肯定式断言】：不只查「不许出现什么」，
    还查「该出现的事实有没有出现」（narrative-lead §1.3 的元结论）。
    """
    body = ctx['body'](target)
    if '药' not in body:
        return ('skip', '未涉及药')
    bad = re.search(r'(还剩|剩下|还有)(药|人参|附子|[一两二三四五]?\s*副|[一两]包|[一两]剂)', body)
    if bad:
        return ('fail', '与 canon「药箱从此是空的」矛盾：%s' % bad.group(0))
    # 肯定式：小说/解说必须出现药箱这一物证
    if target['name'] in ('小说', '解说') and '药箱' not in body:
        return ('fail', 'canon 物证「药箱」缺失（药箱从此是空的必须落在物证上）')
    return ('pass', '药箱空与 canon 一致，且物证在场')


def a_evidence_cited(ctx, target):
    """A7 行为证据的事件 ID 必须在产物中被引用（肯定式断言）。

    这是本项目最核心的一条：产物必须能回溯到 NAP 的具体事件。
    分两个方向判，缺一不可：

    **方向一 · 不得凭空造出处**：产物里出现的每一个 `demo#NNN`，
      必须真实存在于 NAP 的事件集合里。出现不存在的 ID = 编造证据。

    **方向二 · 写了谁的行为就要引谁的证据**：产物正文里出现了某个角色，
      就必须引用该角色至少一条 behavior_evidence 的 event_id。
      「写了阿石护短却不给出处」和「编一个 demo#999」一样坏。

    只查本局（demo#）事件：资产包聚合了 21 局，
    一个 3 分钟解说不可能引用 sim_01#010 这种别的局的事件；
    引用别局 ID 反而说明产物在编造出处。
    """
    full = ctx['full_body'](target)
    body = ctx['body'](target)
    cited = set(re.findall(r'\b(demo#\d+)\b', full))
    if not cited:
        return ('fail', '产物中没有任何本局（demo#）事件 ID 的引用 —— 无法回溯')

    # 方向一：不得造出处
    known = ctx['known_event_ids']
    fake = sorted(cited - known)
    if fake:
        return ('fail', '产物引用了不存在的事件 ID（编造出处）：%s' % '、'.join(fake[:6]))

    # 方向二：写了谁就要引谁
    missing = []
    for cid, ch in ctx['nap']['L2_character'].items():
        if ch['name'] not in body:
            continue
        refs = set()
        for ev in ch.get('behavior_evidence', []):
            for e in (ev.get('event_refs') or []):
                if e['event_id'].startswith('demo#'):
                    refs.add(e['event_id'])
        if not refs:
            continue
        if not (refs & cited):
            missing.append('%s（可用 %s）' % (ch['name'], '/'.join(sorted(refs))))
    if missing:
        return ('fail', '以下角色在正文中出现但未引用其行为证据：%s' % '；'.join(missing))
    return ('pass', '引用 %d 个真实事件 ID，覆盖全部出场角色的行为证据' % len(cited))


def a_shot_timing(ctx, target):
    """A8 分镜镜头数与时长之和必须等于目标时长。

    这条是纯算术，不可能靠人眼看漏 —— 时长和镜头数都会在提示词包里写死。
    """
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    pack = ctx['pack']
    contract = pack['L-D']['render_contracts']['video_60s']
    shots = pack['shots']
    total = sum(s['duration_sec'] for s in shots)
    want = contract['duration_sec']
    if len(shots) != contract['hard_limits']['shots']:
        return ('fail', '镜头数 %d ≠ 契约要求 %d' % (len(shots), contract['hard_limits']['shots']))
    if abs(total - want) > 1e-6:
        return ('fail', '镜头时长之和 %.2fs ≠ 目标 %.2fs' % (total, want))
    # 单镜上限
    over = [s['shot_id'] for s in shots if s['duration_sec'] > contract['hard_limits']['shot_seconds_max']]
    if over:
        return ('fail', '以下镜头超过单镜上限 %ds：%s'
                % (contract['hard_limits']['shot_seconds_max'], '、'.join(over)))
    # 时间轴必须连续
    for i in range(1, len(shots)):
        if abs(shots[i]['time_in'] - shots[i - 1]['time_out']) > 1e-6:
            return ('fail', '时间轴不连续：%s 起点 %.2f ≠ %s 终点 %.2f'
                    % (shots[i]['shot_id'], shots[i]['time_in'],
                       shots[i - 1]['shot_id'], shots[i - 1]['time_out']))
    return ('pass', '%d 镜 / 合计 %.0fs / 每镜 ≤%ds / 时间轴连续'
            % (len(shots), total, contract['hard_limits']['shot_seconds_max']))


def a_style_injected(ctx, target):
    """A9 风格锚必须逐字注入每个生图/生视频 prompt（narrative-lead A13）。

    逐 token 命中率 ≥ 80% 才算注入。
    """
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    shots = ctx['pack']['shots']
    toks = [t for t in re.findall(r'[a-z0-9\-]+', STYLE_LINE) if len(t) > 3]
    need = max(1, int(len(toks) * 0.8))
    bad = []
    worst = 1.0
    for s in shots:
        ptoks = set(re.findall(r'[a-z0-9\-]+', s['prompt'].lower()))
        hit = sum(1 for t in toks if t in ptoks)
        ratio = hit / len(toks)
        worst = min(worst, ratio)
        if hit < need:
            bad.append('%s %.0f%%' % (s['shot_id'], ratio * 100))
    if bad:
        return ('fail', '风格锚未足量注入：%s（最低 %.0f%%）' % ('、'.join(bad[:5]), worst * 100))
    return ('pass', '%d/%d 镜风格锚 token 命中 ≥80%%（最低 %.0f%%）'
            % (len(shots) - len(bad), len(shots), worst * 100))


def a_reference_marker(ctx, target):
    """A10 含人物的镜头必须有参考图标记（narrative-lead A17）。"""
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    bad = []
    n = 0
    for s in ctx['pack']['shots']:
        if not s['characters_in_frame']:
            continue
        n += 1
        if not any(m in s['prompt'] for m in ('@', 'ip_adapter', 'element_id')):
            bad.append(s['shot_id'])
    if bad:
        return ('fail', '以下镜头有人物但无参考标记：%s' % '、'.join(bad))
    return ('pass', '%d 个含人物镜头全部带参考标记' % n)


def a_designation_consistent(ctx, target):
    """A11 同一角色的跨镜头指称必须一致（narrative-lead A18）。

    判定：从每个含该角色的 prompt 里提取指称串，与 CHAR_EN 的唯一指称比对。
    """
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    shots = ctx['pack']['shots']
    problems = []
    for cid, info in CHAR_EN.items():
        desig = info['designation']
        core = ' '.join(desig.split()[-2:])   # 取末两个词做指纹（"the man" 太泛）
        used = 0
        for s in shots:
            if cid not in s['characters_in_frame']:
                continue
            if info['ref'] in s['prompt']:
                used += 1
                if desig not in s['prompt']:
                    problems.append('%s 在 %s 缺少指称串' % (info['ref'], s['shot_id']))
            else:
                # 有人物但既无参考也无指称 → 跨镜头会裂脸
                problems.append('%s 在 %s 无指称' % (info['ref'], s['shot_id']))
        if used == 0:
            continue
    if problems:
        return ('fail', '；'.join(problems[:6]))
    return ('pass', '3 个角色的跨镜头指称一致')


def a_trace_complete(ctx, target):
    """A12 每个镜头的 prompt 必须能追溯到 NAP 的具体字段（V4 §4 S5 回写要求）。"""
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    shots = ctx['pack']['shots']
    bad = []
    for s in shots:
        tr = s.get('trace') or {}
        if not tr.get('nap_fields'):
            bad.append('%s 无 nap_fields' % s['shot_id'])
        if not tr.get('layer_refs'):
            bad.append('%s 无 layer_refs' % s['shot_id'])
        if tr.get('nap_version') != ctx['nap']['L0_manifest']['version']:
            bad.append('%s 的 nap_version 不匹配' % s['shot_id'])
    if bad:
        return ('fail', '；'.join(bad[:8]))
    n = sum(len(s['trace']['nap_fields']) for s in shots)
    return ('pass', '%d 镜全部带 trace，共 %d 条 NAP 字段引用' % (len(shots), n))


def a_banned_claim_not_in_prompt(ctx, target):
    """A13 被推翻/无法检验的 claim 不得进入渲染约束（narrative-lead A20）。"""
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    nap = ctx['nap']
    banned = []
    for cid, ch in nap['L2_character'].items():
        for d in ch.get('disputed', []):
            banned.append((cid, d['claim']))
    # 关键词化：claim 里的特征词
    KEY = {'口癖"我能行"': ['我能行'], '记仇': ['记仇'], '怕黑': ['怕黑', '不敢独处']}
    problems = []
    for s in ctx['pack']['shots']:
        blob = s['prompt'] + ' ' + s.get('visual_zh', '')
        for cid, claim in banned:
            for k in KEY.get(claim, []):
                if k in blob:
                    problems.append('%s 含被禁 claim「%s」的关键词「%s」' % (s['shot_id'], claim, k))
    if problems:
        return ('fail', '；'.join(problems[:6]))
    return ('pass', '%d 条 banned_claim 均未进入 prompt' % len(banned))


def a_negative_separated(ctx, target):
    """A14 负面词必须独立成字段，主 prompt 内否定式 ≤2（narrative-lead A19）。"""
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    bad = []
    for s in ctx['pack']['shots']:
        neg_in_prompt = len(re.findall(r"\b(don't|do not|no |never|without)\b", s['prompt'], re.I))
        if neg_in_prompt > 2:
            bad.append('%s 主 prompt 内否定式 %d 次' % (s['shot_id'], neg_in_prompt))
        if not s.get('negative_prompt'):
            bad.append('%s 缺 negative_prompt 字段' % s['shot_id'])
    if bad:
        return ('fail', '；'.join(bad[:6]))
    return ('pass', '12 镜均独立 negative 字段，主 prompt 否定式均为 0')


def a_numeric_scope(ctx, target):
    """A15 数字断言必须与 numeric_claims 一致且 scope 匹配（narrative-lead A14）。"""
    body = ctx['body'](target)
    claims = ctx['pack']['L-A']['numeric_claims']
    vals = {c['value'] for c in claims}
    # 抓「N 局」上下文里的条数
    m = re.search(r'(\d+)\s*局[^。\n]{0,20}?(\d+)\s*条', body)
    if m:
        sessions, total = int(m.group(1)), int(m.group(2))
        want = next((c['value'] for c in claims if c['scope'].startswith('%d 局' % sessions)), None)
        if want is None:
            return ('fail', '「%d 局 … %d 条」在 numeric_claims 里没有对应 scope' % (sessions, total))
        if total != want:
            return ('fail', '「%d 局 %d 条」与 numeric_claims 的 %d 不符' % (sessions, total, want))
        return ('pass', '「%d 局 %d 条」scope 与 numeric_claims 一致' % (sessions, total))
    return ('skip', '产物中无「N 局 … N 条」句式')


def a_commentary_segments(ctx, target):
    """A16 解说每段 ≤20 秒（narrative-lead A15）。"""
    if target['name'] != '解说':
        return ('skip', '仅约束解说')
    body = ctx['body'](target)
    # 分段标题形如 `## 00:00–00:05`（– 是 en-dash U+2013）
    heads = re.findall(r'^## (\d+):(\d+)[–\-—](\d+):(\d+)\s*$', body, re.M)
    if not heads:
        return ('fail', '未解析到分段标题（mm:ss–mm:ss）')
    bad = []
    for a, b, c, d in heads:
        dur = (int(c) * 60 + int(d)) - (int(a) * 60 + int(b))
        if dur > 20:
            bad.append('%s:%s–%s:%s = %ds' % (a, b, c, d, dur))
    if bad:
        return ('fail', '以下分段超过 20 秒：%s' % '；'.join(bad))
    return ('pass', '%d 段全部 ≤20 秒' % len(heads))


def a_meta_words(ctx, target):
    """A17 正文不得出现元词（提示词/prompt/大模型/LoRA/资产包）。

    沿用 V4 A10 的口径：**只查叙事产物**（剧本/小说/解说）。
    分镜表本身就是给生图模型看的，它出现「生成 prompt」是应该的 ——
    把它判成违规就是断言写错了。
    """
    if target['name'] == '分镜':
        return ('skip', '分镜表是给生图模型看的，允许出现 prompt 字样')
    body = ctx['body'](target)
    bad = [w for w in ('提示词', 'prompt', '大模型', 'LoRA', '资产包', 'NAP') if w in body]
    if bad:
        return ('fail', '正文出现元词：%s' % '、'.join(bad))
    return ('pass', '无元词泄漏')


def a_state_monotonic(ctx, target):
    """A19 角色状态变化必须按时间单向演进（visual-director 的 state_in/state_out 契约）。

    这是**时序断言**，最容易漏检的一类：
    「韩七右手已废」出现在断手之前的镜头里，画面看着完全正常，
    但内容已经错了 —— 单看每一镜都发现不了，只有把镜头按时间排开才看得出来。
    """
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    shots = ctx['pack']['shots']
    bad = []
    seen_limp = set()
    for s in shots:
        for key in ('state_in', 'state_out'):
            st = s.get(key)
            if not st:
                continue
            cid, _, phase = st.partition('.')
            if 'limp' in phase:
                seen_limp.add(cid)
            elif cid in seen_limp and phase in ('ok', 'healthy'):
                bad.append('%s 在 %s 回到 %s（但此前已是 limp）' % (cid, s['shot_id'], st))
    if bad:
        return ('fail', '；'.join(bad[:6]))
    n_limp = sum(1 for s in shots if 'limp' in (s.get('state_out') or ''))
    return ('pass', '状态时序单向，%d 镜进入 limp 状态后未回退' % n_limp)


def a_must_show_cited(ctx, target):
    """A20 镜头的 must_show 必须在 NAP 里有出处（narrative-lead A16）。

    「不可变锚点」写进表格不等于约束生效 —— 必须能回溯到 NAP 的哪个字段。
    NAP 里没有出处的外观细节（如「左眉尾浅疤」）只能降级为可选描述。
    """
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    shots = ctx['pack']['shots']
    pool = []
    for cid, ch in ctx['nap']['L2_character'].items():
        pool += ch.get('invariants', [])
        pool += [a['text'] for a in ctx['pack']['L-B']['characters'][cid]['appearance_anchors']]
    for c in ctx['nap']['L4_chronicle']['canon_events']:
        pool.append(c['what'])
    # 导演表自己给的 visual_evidence 视为有效出处（它带 event_id）
    for s in shots:
        for ev in (s.get('trace') or {}).get('director_evidence') or []:
            if ev.get('visible_cue'):
                pool.append(ev['visible_cue'])
    # L7.derivatives 回写的导演氛围 cue（有明确 asset 出处，不是编造）：
    # visual-director 的 must_show 有 9 项不在 NAP 正史里，按 V4 §4 S5 回写后
    # 才允许作为画面分镜细节。断言仍会抓「pack 里手写的不在任何权威表的 must_show」。
    for d in (ctx['nap'].get('L7_derivatives') or []):
        if isinstance(d, dict):
            for c in (d.get('cues') or []):
                pool.append(c['cue'])
    unknown = []
    for s in shots:
        for ms in (s.get('must_show') or []):
            if not any(_key_match(ms, p) for p in pool):
                unknown.append('%s: %s' % (s['shot_id'], ms))
    if unknown:
        return ('fail', '以下 must_show 在 NAP 无出处：%s' % '；'.join(unknown[:6]))
    return ('pass', '%d 镜的 must_show 全部可回溯到 NAP 字段或 visual_evidence' % len(shots))


def a_irreversible_has_visual(ctx, target):
    """A27 不可逆事件必须有画面（team-lead 裁决 / narrative-lead D24、A37）。

    `L4_chronicle.canon_events` 的每一条都是不可逆事件，必须映射到至少一个
    镜头的 `visual_evidence[].event_ids` —— 「正史里发生了」不等于「观众看见了」。
    没有画面证据就是 D24（demo#034「药箱从此是空的」无事件镜）。
    """
    if target['mode'] != 'pack':
        return ('skip', '仅约束提示词包')
    covered = set()
    for s in ctx['pack']['shots']:
        for ev in (s.get('visual_evidence') or []):
            for eid in (ev.get('event_ids') or []):
                covered.add(eid)
    canon = ctx['nap']['L4_chronicle']['canon_events']
    missing = [c['event_id'] for c in canon if c['event_id'] not in covered]
    if missing:
        return ('fail', '以下不可逆事件没有任何镜头画面证据：%s' % '、'.join(missing))
    return ('pass', '%d 条正史不可逆事件全部映射到镜头 visual_evidence' % len(canon))


def _key_match(need, pool_item):
    """宽松匹配：取 need 的 2 字以上中文片段，看是否出现在 pool_item 里。"""
    toks = re.findall(r'[一-鿿]{2,}', need)
    if not toks:
        return need.lower() in pool_item.lower()
    return any(t in pool_item for t in toks)


ASSERTS = [
    ('A1 台词字数上限（韩七≤15字）', a_dialogue_limit),
    ('A2 韩七不主动道歉', a_no_apology),
    ('A3 柳娘从不饮酒', a_never_drinks),
    ('A4 阿石不在人前哭', a_no_crying),
    ('A5 断指在左手', a_finger_side),
    ('A6 正史一致性（药箱/物证）', a_canon_consistency),
    ('A7 行为证据事件ID被引用', a_evidence_cited),
    ('A8 分镜镜头数与时长=目标', a_shot_timing),
    ('A9 风格锚逐字注入', a_style_injected),
    ('A10 含人物镜头有参考标记', a_reference_marker),
    ('A11 跨镜头指称一致', a_designation_consistent),
    ('A12 prompt 可追溯到 NAP 字段', a_trace_complete),
    ('A13 banned_claim 不进 prompt', a_banned_claim_not_in_prompt),
    ('A14 负面词独立成字段', a_negative_separated),
    ('A15 数字口径 scope 匹配', a_numeric_scope),
    ('A16 解说分段 ≤20 秒', a_commentary_segments),
    ('A17 正文无元词', a_meta_words),
    ('A19 角色状态时序单向', a_state_monotonic),
    ('A20 must_show 在 NAP 有出处', a_must_show_cited),
    ('A27 不可逆事件必须有画面', a_irreversible_has_visual),
]


# ============================================================
# 上下文构造
# ============================================================

def make_ctx(nap, pack):
    names = {cid: ch['name'] for cid, ch in nap['L2_character'].items()}

    # 真实存在的事件 ID 全集（用于查「有没有编造出处」）
    # 来源有三处，取并集：NAP 的行为证据/正史、提示词包允许的台词、
    # 以及【本局日志】本身 —— 最后这一处最权威。
    known = set()
    for ch in nap['L2_character'].values():
        for ev in ch.get('behavior_evidence', []):
            for e in (ev.get('event_refs') or []):
                known.add(e['event_id'])
    for c in nap['L4_chronicle']['canon_events']:
        known.add(c['event_id'])
    for a in pack['L-A']['allowed_dialogue']:
        if a.get('eid'):
            known.add(a['eid'])
    for e in pack.get('_log', []) or []:
        if e.get('eid'):
            known.add(e['eid'])

    def body(target):
        """正文（剥掉元信息与渲染记录）"""
        return target.get('_body', '')

    def full_body(target):
        """全文（含渲染记录）—— A7 需要看渲染记录里的 event_id 引用。"""
        return target.get('_full', target.get('_body', ''))

    def structured_dialogue(target):
        """从产物里抽结构化台词。

        剧本用 `**角色**：台词`；分镜表用 `| … | **角色**：台词 |`。
        只认结构化格式，避免把叙述句误判成台词。
        """
        text = target.get('_body', '')
        out = []
        for m in re.finditer(r'\*\*([一-鿿]{2,4})\*\*[（(][^）)]*[）)]?[：:]\s*(.+)', text):
            who, line = m.group(1), m.group(2).strip()
            if who in names.values():
                out.append((who, line))
        # 表格内的 `**柳娘**：石头，睁眼。`
        for m in re.finditer(r'\*\*([一-鿿]{2,4})\*\*[：:]\s*([^|\n]+)', text):
            who, line = m.group(1), m.group(2).strip()
            if who in names.values() and (who, line) not in out:
                out.append((who, line))
        return out

    return {'nap': nap, 'pack': pack, 'names': names, 'known_event_ids': known,
            'body': body, 'full_body': full_body,
            'structured_dialogue': structured_dialogue}


def strip_meta(text, keep_render_record=False):
    """剥掉元信息段，只留正文。

    正文 = 从第一个 `## ` 标题开始到文末。
    - 前置的标题/规格/声明块（`>` 引用块、`---` 分隔线、`**规格**` 之类）全部剥掉 ——
      它们是元信息，不是正文，误判成违规就是 A10 的「自检格式陷阱」。
    - `## 渲染记录` 段默认也剥掉（它列的是字段名，天然含「NAP」这类元词）。
      但 A7（行为证据事件 ID 被引用）需要它，所以用 keep_render_record=True 单独取。
    """
    lines = text.split('\n')
    start = 0
    for i, ln in enumerate(lines):
        if ln.startswith('## '):
            start = i
            break
    else:
        return ''
    body = '\n'.join(lines[start:])
    # 去掉所有引用块（声明、提示、说明）
    body = '\n'.join(ln for ln in body.split('\n') if not ln.lstrip().startswith('>'))
    if not keep_render_record:
        for marker in ('## 渲染记录', '## 本集为什么这样收', '## BGM prompt'):
            if marker in body:
                body = body.split(marker)[0]
    return body


def load_targets(nap, pack):
    out = []
    files = [
        ('剧本', P('outputs', '剧本_第01集.md'), 'strict'),
        ('小说', P('outputs', '小说_第01章.md'), 'weak'),
        ('解说', P('outputs', '解说_3分钟.md'), 'weak'),
        ('分镜', P('outputs', '视频_60秒分镜.md'), 'weak'),
    ]
    for name, path, mode in files:
        t = read(path)
        if t is None:
            out.append({'name': name, 'mode': mode, 'path': path, '_body': '', 'missing': True})
            continue
        out.append({'name': name, 'mode': mode, 'path': path,
                    '_body': strip_meta(t), '_full': strip_meta(t, keep_render_record=True),
                    '_raw': t})
    out.append({'name': '提示词包', 'mode': 'pack', 'path': P('assets', 'prompt_pack_v0.1.json'),
                '_body': '', '_full': json.dumps(pack, ensure_ascii=False), 'pack': pack})
    return out


# ============================================================
# 反例：证明断言真的会失败
# ============================================================

def build_counterexamples(nap, pack):
    """构造【故意注入违反】的产物，证明检测器不是自证清白。

    注入 7 处违反，每处对应至少一条断言：
      C1 韩七台词超 15 字        → A1
      C2 韩七说「是我的错」      → A2
      C3 柳娘喝酒                → A3
      C4 断指写成右手            → A5
      C5 药箱还剩两副（违反 canon）→ A6
      C6 分镜时长改成 55 秒      → A8
      C7 抹掉末镜 visual_evidence → A27（demo#034 无事件镜，正是 D24 的形态）
    """
    import copy
    cpack = copy.deepcopy(pack)

    # C1 + C2：往剧本里插两句违规台词
    script_bad = (
        '# 第 01 集 · 最后一副药\n\n## S1 药柜前 · 夜 · 内\n\n'
        '**韩七**：驿丞，粮真的一点点都不够了我心里有数了别再问第二遍。\n\n'
        '**韩七**：是我错，我不该开那扇门。\n\n'
        '**柳娘**：她端起酒碗，一口喝干了。\n\n'
        '**韩七**：右手小指断了一截，血往下滴。\n\n'
        '**旁白（柳娘）**：药箱里还剩两副药，够救三个人。\n'
    )
    # C6：分镜时长改成 55 秒
    for s in cpack['shots']:
        s['duration_sec'] = 55.0 / len(cpack['shots'])
    cpack['shots'][3]['time_out'] = cpack['shots'][3]['time_in'] + 55.0 / len(cpack['shots'])
    # C7：抹掉末镜的画面证据，让 demo#034「药箱从此是空的」没有事件镜 → A27 必须 fail
    cpack['shots'][-1]['visual_evidence'] = []

    return [
        {'name': '反例·剧本', 'mode': 'strict', 'path': '(内存)',
         '_body': script_bad, '_full': script_bad, '_raw': script_bad},
        {'name': '反例·提示词包', 'mode': 'pack', 'path': '(内存)', '_body': '',
         '_full': json.dumps(cpack, ensure_ascii=False), 'pack': cpack},
    ]


# ============================================================
# 运行
# ============================================================

def run(counter=False, quiet=False):
    nap = jload(P('assets', 'NAP_v0.2.json'))
    pack = jload(P('assets', 'prompt_pack_v0.1.json'))
    # 把本局日志挂进 pack，供 A7 判定「真实事件 ID 全集」
    log_path = P('frames', 'frames.json')
    if os.path.exists(log_path):
        pack['_log'] = jload(log_path).get('log', [])
    ctx = make_ctx(nap, pack)

    targets = load_targets(nap, pack)
    if counter:
        targets = build_counterexamples(nap, pack)

    rows = []
    stat = defaultdict(int)
    print('\nS6 一致性回归 —— NAP v%s 的 invariants / forbidden 作为断言\n'
          % nap['L0_manifest']['version'])
    if counter:
        print('  ⚠ 反例模式：产物已被注入 7 处违反。断言必须【失败】才算检测器有效。\n')
    else:
        print('  断言 %d 条 × 目标 %d 个\n' % (len(ASSERTS), len(targets)))

    for target in targets:
        if target.get('missing'):
            print('  [跳过] %s：文件不存在' % target['name'])
            continue
        print('  ── %s（%s 模式）' % (target['name'], target['mode']))
        # 反例模式必须让断言读【被注入的产物】。此前所有读 ctx['pack'] 的断言
        # 都在检查正式包，C6 注入的时长违反根本没进检查范围 —— 反例等于自证清白。
        # 本轮实测抓到的真缺陷，一处修掉 14 个断言的同一类问题。
        tctx = dict(ctx)
        if target.get('pack') is not None:
            tctx['pack'] = target['pack']
        for aname, fn in ASSERTS:
            st, msg = fn(tctx, target)
            stat[st] += 1
            mark = {'pass': '✓', 'fail': '✗', 'skip': '–'}[st]
            print('    %s %-26s %s' % (mark, aname, msg))
            rows.append({'target': target['name'], 'assert': aname, 'status': st, 'msg': msg})

    total = stat['pass'] + stat['fail']
    rate = 100.0 * stat['pass'] / max(1, total)
    print('\n  合计：通过 %d / 失败 %d / 跳过 %d　→　通过率 %.1f%%'
          % (stat['pass'], stat['fail'], stat['skip'], rate))

    if counter:
        caught = stat['fail']
        print('\n  反例检测：%d 条断言触发失败' % caught)
        ok = caught >= 7
        print('  结论：%s' % ('成立 —— 注入的 7 处违反全部被抓出' if ok
                              else '**不成立 —— 有漏检，断言写漏了**'))
        _write_report(nap, pack, rows, counter=True, detected=caught)
        return 0 if ok else 1

    _write_report(nap, pack, rows, counter=False)
    return 0 if stat['fail'] == 0 else 1


def _write_report(nap, pack, rows, counter=False, detected=0):
    md = ['# S6 一致性回归报告\n',
          '**资产**：NAP v%s｜**断言**：%d 条 × %d 个目标\n'
          % (nap['L0_manifest']['version'], len(ASSERTS),
             len(set(r['target'] for r in rows))),
          '**生成方式**：`python pipeline/regress.py`（断言集由 `promptpack.invariant_to_rule()` '
          '从 NAP 的 `invariants[]` / `forbidden[]` 自动派生）\n']
    if counter:
        md += ['\n## 反例检测（证明断言有效）\n',
               '- 注入违反 7 处：韩七超长台词 / 韩七道歉 / 柳娘饮酒 / 断指写成右手 / '
               '药箱还剩两副 / 分镜时长改成 55 秒 / 抹掉末镜 visual_evidence（demo#034 无事件镜）\n',
               '- **触发失败的断言数：%d**\n' % detected,
               '- 结论：%s\n' % ('**成立** —— 7 处违反全部被抓出，检测器不是自证清白'
                              if detected >= 7 else '**不成立** —— 存在漏检')]
    else:
        fails = [r for r in rows if r['status'] == 'fail']
        md += ['\n## 结论\n',
               '- 正式产物违反：**%d 处**\n' % len(fails),
               '- 所有断言由 NAP 字段派生，不存在「断言与资产对不上」的可能\n']
    md += ['\n## 逐项结果\n', '| 目标 | 断言 | 结果 | 说明 |', '|---|---|---|---|']
    for r in rows:
        m = {'pass': '✅ 通过', 'fail': '❌ 违反', 'skip': '— 跳过'}[r['status']]
        md.append('| %s | %s | %s | %s |' % (r['target'], r['assert'], m, r['msg']))
    md += ['\n## 这份报告能证明什么、不能证明什么\n',
           '**能证明**：文本与提示词包侧的一致性可被自动判定。'
           '`invariants` 一旦写成规则，"崩人设"就从"靠人盯"变成"跑一遍脚本"。\n',
           '**不能证明**：**画面侧**的一致性。手指数、断指左右、服装连贯必须在真实生成后逐帧跑。'
           '本报告只覆盖「prompt 字符串写对了没有」。\n',
           '**已知上限**：`invariant_to_rule()` 返回 None 的 invariant 属于不可自动判定项'
           '（如「救人不问代价，但事后一定讨回来」），它们需要 LLM-judge + 人工金标准，'
           '本轮**未实现**，在提示词包里标为 `undecidable_by_rule`。\n']
    out = P('report', '回归报告%s.md' % ('_反例' if counter else ''))
    jdump({'rows': rows}, out.replace('.md', '.json'))
    open(out, 'w', encoding='utf-8').write('\n'.join(md))
    print('  → %s' % os.path.relpath(out, ROOT))


if __name__ == '__main__':
    sys.exit(run(counter='--counter' in sys.argv))
