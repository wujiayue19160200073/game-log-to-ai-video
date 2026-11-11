# -*- coding: utf-8 -*-
"""审计 3：剧本台词全量核对 / 小说可支撑的行为细节数 / invariants 可正则化率"""
import json, re, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
NAP = json.load(open(P('assets', 'NAP_v0.1.json'), encoding='utf-8'))
RB = json.load(open(P('outputs', 'render_brief.json'), encoding='utf-8'))

print('=' * 72)
print('审计 13：剧本台词全量核对（剧本用 **名字**： 格式，非「」）')
print('=' * 72)
sc = open(P('outputs', '剧本_第01集.md'), encoding='utf-8').read()
DLG = re.compile(r'\*\*([\u4e00-\u9fff]{2,4})\*\*(?:（[^）]*）)?[：:]\s*(.+)')
allowed = {l['line'] for l in RB['lines_allowed']}
lines = [(n, l.strip()) for n, l in DLG.findall(sc)]
print('  结构化台词 %d 句' % len(lines))
notfrom = [(n, l) for n, l in lines if l not in allowed]
print('  不在 lines_allowed 的: %d 句' % len(notfrom))
for n, l in notfrom:
    print('    %s：%s' % (n, l))
print('  → 剧本自称「复用台词 6 句，全部来自 lines_allowed ✅ 未新编」，实测：'
      '%d/%d 句有出处' % (len(lines) - len(notfrom), len(lines)))

print()
print('  韩七台词字数（invariant: ≤15 字）:')
for n, l in lines:
    if n == '韩七':
        mark = '★%d字' % len(l) if len(l) > 15 else '%d字' % len(l)
        print('    %-20s %s' % (l, mark))

print()
print('=' * 72)
print('审计 14：小说里有多少细节能挂到 behavior_evidence')
print('=' * 72)
novel = open(P('outputs', '小说_第01章.md'), encoding='utf-8').read()
nbody = novel.split('## 一', 1)[1].split('> **渲染记录**')[0]
# 可挂靠的证据锚（来自 behavior_evidence.event_refs.what 原文 + stat 关键词）
anchors = []
for cid, c in NAP['L2_character'].items():
    for ev in c.get('behavior_evidence', []):
        anchors.append((cid, ev['claim'], ev['stat']))
        for er in ev.get('event_refs', []):
            anchors.append((cid, er['what'], er['event_id']))
hit = 0
for cid, txt, eid in anchors:
    key = re.sub(r'[^\u4e00-\u9fff]', '', txt)
    for frag in re.split(r'[，。；、（）()]', key):
        if len(frag) >= 3 and frag in re.sub(r'[^\u4e00-\u9fff]', '', nbody):
            hit += 1
            print('  ✓ [%s] %s ← %s' % (cid, frag[:26], eid))
            break
print('  小计：可挂靠 evidence 的行为细节 %d 处' % hit)

print()
print('=' * 72)
print('审计 15：NAP invariants 的可机器化率（能否写成断言）')
print('=' * 72)
REGEXABLE = [
    (r'称.{1,4}为"[^"]+"', '称谓锁定 → 正则可判'),
    (r'不.{0,4}饮酒', '禁酒 → 关键词+同句可判'),
    (r'从不在人前哭', '禁哭 → 角色邻近正则可判'),
    (r'从不主动说', '禁道歉 → 词表可判'),
    (r'不超过.{1,3}个字', '字数上限 → len() 可判'),
    (r'断了一截', '外观 → 图像侧，不可用文本正则'),
]
for cid, c in NAP['L2_character'].items():
    print('  --- %s（confidence=%s）---' % (c['name'], c['confidence']))
    for inv in c['invariants']:
        kind = '其他（需 LLM-judge / 人工）'
        for pat, desc in REGEXABLE:
            if re.search(pat, inv):
                kind = desc
                break
        print('    %-24s → %s' % (inv, kind))
    print('    disputed（不可用）: %s'
          % [d['claim'][:16] for d in c.get('disputed', [])])

print()
print('=' * 72)
print('审计 16：L6 prompt_template 的实际可用性')
print('=' * 72)
for cid, r in NAP['L6_render'].items():
    print('  --- %s ---' % cid)
    print('    prompt_template: %s' % r['prompt_template'])
    print('    negative      : %s' % r['negative'])
    print('    refs          : %s' % json.dumps(r['refs'], ensure_ascii=False))
    print('    → 全中文，需 L-D 层做「中文锚 → 英文视觉描述」翻译；'
          '当前 negative 把 invariants 当负面词用（语义错位）')
