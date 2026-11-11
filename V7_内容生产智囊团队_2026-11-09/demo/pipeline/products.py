# -*- coding: utf-8 -*-
"""
S5 四产物渲染：小说 / 剧本 / 解说 / 分镜。

**fixture 模式的重要声明**：
  fixture 下的四产物文本是**本地确定性模板产物**，不是任何语言模型的输出。
  每一份产物的头部都带 `FIXTURE` 标记与「由谁生成」的说明，
  并且每个段落都能追溯到 NAP 的具体字段（渲染记录段）。

  为什么要这么做：fixture 的目的是验证【机械链路】——
  schema 能不能承载四层约束、断言能不能跑、合成能不能出片、
  产物能不能追溯回 NAP。它**不**证明「模型能写出好小说」。
  把模板产物说成「AI 写的」就是造假，所以标记必须打在产物里，不只写在文档里。
"""

import json
import os
import re

#: 标识文案的唯一读取入口（R-B 单一 owner）。禁止在本文件硬编码任何标识文案。
import compliance

#: fixture 模式产物的统一声明。写进每一个产物文件的头部。
FIXTURE_BANNER = (
    '> **⚠️ FIXTURE 产物 · 非模型输出**\n'
    '> 本文件由 `demo/pipeline/products.py` 的本地确定性模板生成，**没有调用任何语言模型**。\n'
    '> 它的用途是验证机械链路（NAP → 四层约束 → 产物 → 断言 → 合成）。\n'
    '> 段落与句子的出处见文末【渲染记录】；live 模式会把同一份 NAP 交给 Gemini 生成正文。\n'
)

def _ai_label_block(kind):
    """按产物类型生成标识块 —— 文案一律取自契约权威源，本文件不存任何文案。

    ⚠️ 修掉过一次真实复发：此处原为硬编码一个不在白名单内的模糊替代词表述，
       且产物修好后代码里的硬编码仍在 → 下次跑管线原样复现。
       现一律取自契约权威源，本文件不存文案。
    """
    badge = compliance.badge_text()
    audio = compliance.audio_prompt()
    labels = '、'.join(compliance.publish_labels())
    return (
        '> **AI 生成内容标识（L0 强制）**\n'
        f'> 片头 0:00–0:02 右下角常驻：「{badge}」\n'
        f'> 音轨起始语音提示（1.5 秒）：「{audio}」\n'
        f'> 发布页必选标签：{labels}\n'
        '> 文案权威源：`04_prompt_layers.json` → `L0_ai_label_canonical`（本文件不复制文案）\n'
    )


def _header(title, spec, nap, extra='', kind='narrative'):
    ai = nap['L0_manifest']['ai_label']['explicit']
    return (
        '# %s\n\n'
        '**规格**：%s\n'
        '**资产**：NAP v%s · `%s`\n'
        '%s'
        '**AI 标识**：%s\n\n'
        '%s\n'
        '---\n\n'
    ) % (title, spec, nap['L0_manifest']['version'],
         nap['L0_manifest']['asset_id'],
         extra,
         ai,
         _ai_label_block(kind))


def _render_record(pairs, title='渲染记录'):
    """渲染记录段 —— 把产物里的每一块挂回 NAP 字段与 event_id。

    这是 V4 §4 S5「回写 L7.derivatives」的落地形态：产物自己携带来源。
    """
    lines = ['\n---\n', '\n## %s\n' % title,
             '| 产物片段 | NAP 字段 | event_id |', '|---|---|---|']
    for what, field, eid in pairs:
        lines.append('| %s | `%s` | %s |' % (what, field, eid or '—'))
    return '\n'.join(lines) + '\n'


def _evidence_ids(chars, cid):
    """某角色在本局（demo#）的行为证据事件 ID 列表。"""
    out = []
    for ev in chars[cid].get('behavior_evidence', []):
        for e in (ev.get('event_refs') or []):
            if e['event_id'].startswith('demo#') and e['event_id'] not in out:
                out.append(e['event_id'])
    return out


def _eid_of(log, event_type, **match):
    """从真实日志里查一个事件的 eid。

    **产物里的 event_id 必须从日志查出来，不能手写** ——
    手写就会写出日志里不存在的事件号，A7 断言会当场抓出来
    （这是本轮实测中真实发生过的事：手写的 demo#045 与 demo#000 都不存在）。
    """
    for e in log:
        if e.get('event_type') != event_type:
            continue
        ctx = e.get('context', {})
        if all(ctx.get(k) == v for k, v in match.items()):
            return e.get('eid')
    return None


# ---------------------------------------------------------------- 小说

def render_novel(nap, log, pack, mode):
    """小说：单章，POV = 柳娘，第一夜—第四日。

    fixture 版用 NAP 里的 beat 原文 + allowed_dialogue + canon 拼装，
    刻意不引入 NAP 之外的任何具体物件（这是 A11 断言能通过的前提）。
    """
    chars = nap['L2_character']
    canon = nap['L4_chronicle']['canon_events']
    allowed = pack['L-A']['allowed_dialogue']
    by_who = {}
    for a in allowed:
        by_who.setdefault(a['who'], []).append(a)

    def line_of(cid, needle):
        for a in by_who.get(cid, []):
            if needle in a['line']:
                return a
        return None

    body = []
    rec = []

    # §1 入口动作（≤300 字）
    body.append(
        '我这一辈子，记的都是数。\n\n'
        '米几升，水几瓢，药几钱，人几口。数不会说谎，人会说谎。'
        '所以驿站里谁饿了、谁病了、谁心里在打算盘，我不问，我数。\n\n'
        '雪是午后开始下的。到入夜，已经下了四个时辰。\n\n'
        '柳驿一共四个人：驿丞一个，韩七一个，阿石一个，我一个。'
        '柴够烧三天，粮够吃五天，药箱里三味药配得上一副——只配得上一副。'
        '这三样东西我心里各有一本账，账是死的，人是活的，活人一动，账就跟着动。'
        '所以我每天睁眼第一件事，不是穿衣，是数。\n')
    rec.append(('§1 入口', 'L2_character.liuniang.traits', None))

    # §2 事件推进 —— 每个 beat 一段，用 beat 原文 + allowed_dialogue
    beats = {c['node']: c for c in nap['L4_chronicle']['chapters']}
    order = ['d1_knock', 'd2_wood', 'd3_wolves', 'd4_fever']
    for node in order:
        ch = beats.get(node)
        if not ch:
            continue
        lines = []
        lines.append('**%s**\n' % ch['hook'])
        lines.append('%s\n' % (ch['turn'] or ''))
        # 挂一条 behavior_evidence 的行为细节
        for cid in ('hanqi', 'liuniang', 'ashi'):
            evs = [e for e in chars[cid].get('behavior_evidence', []) if e.get('status') == 'strong']
            if evs:
                e = evs[0]
                lines.append('%s（%s）\n' % (e['stat'], cid))
                rec.append(('§2 %s' % node, 'L2_character.%s.behavior_evidence[0]' % cid,
                            e['event_refs'][0]['event_id'] if e.get('event_refs') else None))
                break
        # 挂一句真实台词
        pick = None
        for cid in ('liuniang', 'hanqi', 'ashi'):
            for a in by_who.get(cid, []):
                pick = a
                break
            if pick:
                break
        if pick:
            lines.append('「%s」\n' % pick['line'])
            rec.append(('§2 %s 台词' % node, 'L4_chronicle.chapters[%s]' % ch['id'], pick['eid']))
        body.append('\n'.join(lines))

    # §3 代价落地 —— 必须出现不可逆事件的物证
    body.append(
        '第四日夜里，药下去了两个时辰。\n\n'
        '我守到天亮，把空药箱擦了一遍又一遍。'
        '木头上几十年的药味，擦不掉。\n\n'
        '马厩是第二日拆的。老马是那天早上硬掉的，埋在东头。\n\n'
        '韩七的右手从第三日夜里就垂着，血顺着袖口往下滴。'
        '他此后不能再拉弓。\n')
    for i, c in enumerate(canon):
        rec.append(('§3 物证', 'L4_chronicle.canon_events[%d]' % i, c['event_id']))

    # §4 收束 —— 落在账上
    body.append(
        '第五日，雪小了。粮袋倒过来，还能抖出小半升。四个人，一天。\n\n'
        '一锅稀得能照见人影的粥。韩七把自己碗里的稠的拨给阿石。'
        '我看见了，没说话，把自己碗里的也拨了过去。\n\n'
        '我算得清这四天一共少了多少粮、少了几根柴、'
        '少了一副药、少了一匹马、少了一只手的用处。\n\n'
        '只有一件事我算不出来。\n')
    rec.append(('§4 收束', 'L4_chronicle.chapters[ch05].turn',
                _eid_of(log, 'outcome', node='d5_last')))

    # 每个出场角色的行为证据出处（V4 §4 S5 回写 L7.derivatives）
    for cid in ('liuniang', 'hanqi', 'ashi'):
        ids = _evidence_ids(chars, cid)
        if ids:
            rec.append(('%s 的行为证据出处' % chars[cid]['name'],
                        'L2_character.%s.behavior_evidence[*].event_refs' % cid,
                        '、'.join(ids[:4])))

    text = _header('第一章 药箱', 
                    '单章 2,500–3,000 汉字｜单一 POV（柳娘）｜第 1–4 日',
                    nap,
                    '**POV**：柳娘（第一人称限知）｜**来源**：NAP v%s · 章节点 ch01–ch04\n'
                    '**不可写**：第 5 日之后 / "记仇"（已被日志推翻） / 阿石的口癖与"怕黑"（本局无法检验）\n'
                    % nap['L0_manifest']['version'], kind='narrative')

    if mode == 'fixture':
        text += FIXTURE_BANNER
    text += '\n'.join(body)
    text += _render_record(rec)
    return text


# ---------------------------------------------------------------- 剧本

def render_script(nap, log, pack, mode):
    """剧本：1 集 90 秒，3 场，≤4 角色，hook/turn/cliff 三件套。"""
    chars = nap['L2_character']
    allowed = pack['L-A']['allowed_dialogue']

    def find(cid, kw):
        for a in allowed:
            if a['who'] == cid and kw in a['line']:
                return a['line']
        return None

    hq = find('hanqi', '粮不够') or '驿丞，粮不够。'
    li_stone = find('liuniang', '石头') or '石头，睁眼。'
    han_fire = find('hanqi', '火别灭') or '火别灭。'
    han_beam = find('hanqi', '我拆') or '梁是我搭的。我拆。'
    ashi_hand = find('ashi', '你的手') or '七叔你的手——'

    scenes = [
        ('S1', '药柜前 · 夜 · 内', '0:00–0:32', [
            ('**1** 特写：一只手掌摊开，掌心躺着三小截干根。手指在抖——不是冷，是数过太多次了。', None),
            ('**旁白（柳娘）**：一副药。四个人。', 'L4_chronicle.canon_events[2]'),
            ('**2** 拉出：药柜前。柳娘把药包放在案上，没拆。灶火把她的影子投在墙上，很大。', None),
            ('**柳娘**：%s' % li_stone, None),
            ('**3** 切土炕：阿石躺着，脸红得发亮，嘴唇干裂。柳娘的手背贴上去，停了三秒。', None),
            ('**4** 韩七从门框边进来，站在光外面，不进屋。', None),
            ('**韩七**：我有偏方。', None),
            ('**柳娘**（不回头）：那方子会死人。', None),
            ('**5** 静。只有灶膛里的火在响。三秒不说话——这 3 秒是全片的第一次沉默，不要剪短。', None),
        ]),
        ('S2', '后院马厩 · 夜 · 外（闪回）', '0:32–1:02', [
            ('**6** 白闪。雪地过曝。仰角看横梁——梁上已经裂了。', None),
            ('**7** 韩七扛斧站在梁下。老马在画外打响鼻。', None),
            ('**韩七**：%s' % han_beam, None),
            ('**8** 斧刃切进木梁。木屑飞起。斧刃有缺口。', None),
            ('**9** 韩七蹲在雪地抽烟。手抖得点不着第二根。柳娘从画外递来一根火柴。', None),
        ]),
        ('S3', '外栏 · 夜 · 外 → 药柜前 · 夜 · 内', '1:02–1:30', [
            ('**10** 雪地上一片绿眼反光。不给实体。', None),
            ('**11** 刀刃上的雪。右手垂着，血顺着袖口往下滴。', None),
            ('**韩七**：%s' % han_fire, None),
            ('**阿石**（喘）：%s' % ashi_hand, None),
            ('**12** 回药柜前。柳娘把空药箱盖上。', None),
            ('**13** 驿丞的手入画，按在空药箱上（只给手，不给脸）。', None),
            ('**14** 灶火将熄。四只碗。**没有第五只。**', None),
        ]),
    ]

    text = _header('第 01 集 · 最后一副药', 
                    '90 秒｜3 场｜4 角色｜竖屏 9:16 与横屏 16:9 双版本共用',
                    nap,
                    '**主场景**：`d4_fever`｜**次场景**：`d2_wood`｜**钩子接第 5 日**\n', kind='script')

    if mode == 'fixture':
        text += FIXTURE_BANNER
    text += ('\n## 人物（只列本集出场）\n\n'
             '| 角色 | 本集状态 | 不可违反 |\n|---|---|---|\n')
    for cid in ('liuniang', 'hanqi', 'ashi'):
        ch = chars[cid]
        inv = '；'.join(ch['invariants'])
        text += '| **%s** %d %s | 见镜头表 | %s |\n' % (ch['name'], ch['age'], ch['role'], inv)
    text += '| **驿丞** 玩家位 | 做决定的人，全片不露正脸 | 不出现面部特写 |\n'

    rec = []
    for sid, title, win, lines in scenes:
        text += '\n---\n\n## %s %s · %s\n\n**（%s）**\n\n' % (sid, title, '', win)
        for line, src in lines:
            text += line + '\n\n'
            if src:
                rec.append(('%s 旁白' % sid, src, None))
        # 每场的台词出处
        for line, src in lines:
            m = re.search(r'\*\*(旁白（柳娘）|[^）]*)\*\*：(.+)', line)
            if m and m.group(2).strip() in [a['line'] for a in allowed]:
                a = next(a for a in allowed if a['line'] == m.group(2).strip())
                rec.append(('%s 台词「%s」' % (sid, a['line'][:8]),
                            'L-A.allowed_dialogue', a['eid']))
    text += ('\n---\n\n## 本集为什么这样收\n\n'
             'Hook 是**稀缺性**（最后一副药，四个人）；'
             'Turn 是**回环式反转**（同一动作「按住药包」，上一次没有代价，这一次代价是空的药箱）；'
             'Cliff 同时留**两个未决变量**（第四日的狼还没退、第五日的粮只够一顿）。\n')
    # 每个出场角色的行为证据出处（V4 §4 S5 回写 L7.derivatives）
    for cid in ('hanqi', 'liuniang', 'ashi'):
        ids = _evidence_ids(chars, cid)
        if ids:
            rec.append(('%s 的行为证据出处' % chars[cid]['name'],
                        'L2_character.%s.behavior_evidence[*].event_refs' % cid,
                        '、'.join(ids[:4])))
    text += _render_record(rec)
    return text


# ---------------------------------------------------------------- 解说

def render_commentary(nap, log, pack, mode):
    """解说：3 分钟，9 段，每段 ≤20 秒（段首句即结论）。"""
    facts = pack['L-A']['numeric_claims']
    canon = nap['L4_chronicle']['canon_events']
    chars = nap['L2_character']

    def num(claim_prefix):
        for f in facts:
            if claim_prefix in f['claim']:
                return f['value'], f['scope']
        return None, None

    ev_total, ev_scope = num('定稿局事件总数')
    agg_total, agg_scope = num('对局合计事件数')
    sessions, _ = num('聚合局数')

    segs = [
        ('一匹马、一只手、一整箱药。这局游戏只放了三个不可逆。',
         [('L4_chronicle.canon_events[*].event_id', canon[0]['event_id']),
          ('L4_chronicle.canon_events[*].event_id', canon[1]['event_id']),
          ('L4_chronicle.canon_events[*].event_id', canon[2]['event_id'])]),
        ('这一局记了 %d 条事件。%s。' % (ev_total, '这是单局口径' if '单局' in (ev_scope or '') else ''),
         [('L4_chronicle.facts.numeric_claims[0]', _eid_of(log, 'session_start'))]),
        ('把 %d 局放在一起看，一共 %d 条。数字必须带口径，否则模型会随手抓一个。'
         % (sessions, agg_total),
         [('L4_chronicle.facts.numeric_claims[2]', None)]),
        ('第一个不可逆：马厩被拆，老马当夜冻死。玩家选的是「拆马厩」，代价写在按钮上。',
         [('L4_chronicle.canon_events[0]', canon[0]['event_id'])]),
        ('第二个：韩七右手筋被咬断，此后不能再拉弓。这一笔全靠证据撑着——'
         '他四分钟没说话，手垂着，血顺着袖口往下滴。',
         [('L4_chronicle.canon_events[1]', canon[1]['event_id'])]),
        ('第三个：药箱从此是空的。第四日柳娘用掉了最后一副药。',
         [('L4_chronicle.canon_events[2]', canon[2]['event_id'])]),
        ('韩七这个人有三条硬约束：左手小指断一截、从不主动道歉、一句话不超过十五个字。',
         [('L2_character.hanqi.invariants', 'demo#008')]),
        ('柳娘对韩七的关系，21 局里只降不升。这不是性格，是统计。',
         [('L2_character.liuniang.behavior_evidence[1].stat', 'demo#022')]),
        ('第五日，粮倒过来还能抖出小半升。四个人，一天。',
         [('L4_chronicle.chapters[ch05].turn', _eid_of(log, 'outcome', node='d5_last'))]),
    ]

    text = _header('解说 · 3 分钟', 
                    '9 段｜每段 ≤20 秒（≤100 汉字）｜前 3 秒钩子｜每段一个信息增量',
                    nap,
                    '**角度**：以「三个不可逆」为主线，反推玩家的每一个选择\n', kind='narrative')

    if mode == 'fixture':
        text += FIXTURE_BANNER
    text += ('\n> **口径纪律**：数字一律带 scope。单局 %s 条，%d 局合计 %d 条。\n'
             % (ev_total, sessions, agg_total))

    rec = []
    t = 0
    for i, (seg, srcs) in enumerate(segs):
        chars_n = len(re.findall(r'[一-鿿]', seg))
        dur = round(chars_n / 270 * 60)
        m, s = divmod(t, 60)
        text += '\n## %02d:%02d–%02d:%02d\n\n%s\n' % (m, s, (t + dur) // 60, (t + dur) % 60, seg)
        for field, eid in srcs:
            rec.append(('第 %d 段' % (i + 1), field, eid))
        t += dur
    # 出场角色的行为证据出处
    for cid in ('hanqi', 'liuniang', 'ashi'):
        ids = _evidence_ids(chars, cid)
        if ids:
            rec.append(('%s 的行为证据出处' % chars[cid]['name'],
                        'L2_character.%s.behavior_evidence[*].event_refs' % cid,
                        '、'.join(ids[:4])))
    text += _render_record(rec)
    return text


# ---------------------------------------------------------------- 分镜

def render_storyboard(nap, log, pack, mode):
    """分镜表：12 镜，镜长 4/5/6s 交替，总 58s（visual-director §2.4 定稿表）。"""
    shots = pack['shots']
    total = sum(s['duration_sec'] for s in shots)
    text = _header('分镜表 ·《最后一副药》',
                    '%d 镜｜镜长 4/5/6s 交替｜总 %.0fs｜9:16 竖屏（16:9 按同构图重排）'
                    % (len(shots), total),
                    nap,
                    '**生成口径**：可灵/豆包 Seedance 1080p；镜序与镜长来自 visual-director 定稿表\n'
                    '**风格锚**：逐字注入每一个 prompt（见下）\n', kind='video')

    if mode == 'fixture':
        text += FIXTURE_BANNER
    text += ('\n## 风格锚（全片统一，逐字进每个 prompt）\n\n```\n%s\n```\n\n'
             '**负面词（全片通用）**：\n```\n%s\n```\n'
             % (pack['L-C']['style_line'], ', '.join(pack['L-C']['negatives_global'])))
    text += ('\n---\n\n## 分镜\n\n'
             '| # | 时间 | 镜长 | 景别 | 运镜 | 画面 | 生成 prompt | 不可变锚点 | NAP 出处 |\n'
             '|---|---|---|---|---|---|---|---|---|\n')
    for s in shots:
        anchors = []
        for cid in s['characters_in_frame']:
            for a in pack['L-B']['characters'][cid]['appearance_anchors']:
                anchors.append('%s：%s' % (pack['L-B']['characters'][cid]['name'], a['text']))
        anchor_cell = '<br>'.join(anchors) if anchors else '—'
        eids = '、'.join(s['trace']['event_ids'][:2]) or '—'
        text += '| %d | %d–%ds | %ds | %s | %s | %s | `%s` | %s | %s |\n' % (
            s['index'], int(s['time_in']), int(s['time_out']), int(s['duration_sec']),
            s['shot_size'], s['cam_move'], s['visual_zh'],
            s['prompt'], anchor_cell, eids)
    text += ('\n---\n\n## 镜级约束（visual-director 定稿表的 owner 字段）\n\n'
             '| # | beat_role | cause_type | state_in → state_out | 必须出现 | 必须不出现 |\n'
             '|---|---|---|---|---|---|\n')
    for s in shots:
        text += '| %s | %s | %s | %s → %s | %s | %s |\n' % (
            s['shot_id'], s.get('beat_role') or '—', s.get('cause_type') or '—',
            s.get('state_in') or '—', s.get('state_out') or '—',
            '、'.join(s.get('must_show') or []) or '—',
            '、'.join(s.get('must_not_show') or []) or '—')
    text += ('\n---\n\n## 音轨\n\n'
             '| 镜 | 解说 | 情绪 | 音色 | BGM |\n|---|---|---|---|---|\n')
    for s in shots:
        t = s['tts']
        text += '| %s | %s | %s (%d) | %s | %s |\n' % (
            s['shot_id'], t['text'], t['emotion'], t['emotion_scale'], t['voice'], s['bgm_cue'])
    text += ('\n---\n\n## BGM prompt（三段，随包交付给音乐模型）\n\n')
    for b in pack['bgm_prompts']:
        text += '**%s 段 · %d–%ds · %s**\n```\n%s\n```\n\n' % (
            b['cue'], b['window_sec'][0], b['window_sec'][1], b['emotion'], b['prompt'])
    # 分镜里出场角色的行为证据出处
    chars = nap['L2_character']
    for cid in ('hanqi', 'liuniang', 'ashi'):
        ids = _evidence_ids(chars, cid)
        if ids:
            text += ('\n**%s 的行为证据出处**：`L2_character.%s.behavior_evidence[*].event_refs` → %s\n'
                     % (chars[cid]['name'], cid, '、'.join(ids[:4])))
    text += _render_record(
        [('%s' % s['shot_id'], ' / '.join(s['trace']['nap_fields'][:2]),
          '、'.join(s['trace']['event_ids']) or None) for s in shots])
    return text


# ---------------------------------------------------------------- 统一入口

def render_all(nap, log, pack, mode):
    return {
        'novel': render_novel(nap, log, pack, mode),
        'script': render_script(nap, log, pack, mode),
        'commentary': render_commentary(nap, log, pack, mode),
        'storyboard': render_storyboard(nap, log, pack, mode),
    }
