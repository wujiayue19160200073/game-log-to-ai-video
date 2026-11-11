# -*- coding: utf-8 -*-
"""审计 4（精修）：剧本台词逐句出处分类 / 小说行为细节挂靠率"""
import json, re, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
NAP = json.load(open(P('assets', 'NAP_v0.1.json'), encoding='utf-8'))
RB = json.load(open(P('outputs', 'render_brief.json'), encoding='utf-8'))

print('=' * 72)
print('审计 13R：剧本台词逐句出处（先剔除元信息行）')
print('=' * 72)
sc = open(P('outputs', '剧本_第01集.md'), encoding='utf-8').read()
# 只取 S1/S2/S3 场景正文，排除头部元信息与文末表格
body = sc[sc.index('## S1'):sc.index('## 结构核验')]
DLG = re.compile(r'^\*\*([\u4e00-\u9fff]{2,4})\*\*(?:（[^）]*）)?[：:]\s*(.+)$', re.M)
allowed = {l['line'] for l in RB['lines_allowed']}
beattext = ' '.join(b['text'] + ' ' + b['outcome'] for b in RB['source_beats'])
lines = [(n, l.strip()) for n, l in DLG.findall(body)]
print('  场景正文台词 %d 句（字幕单列）' % len(lines))
cat = {'allowed': [], 'beat': [], 'new': []}
for n, l in lines:
    if n == '字幕':
        cat['new'].append((n, l, '字幕'))
        continue
    if l in allowed:
        cat['allowed'].append((n, l))
    elif l in beattext:
        cat['beat'].append((n, l))
    else:
        cat['new'].append((n, l, '★无出处'))
for k, label in [('allowed', '来自 lines_allowed'), ('beat', '来自 beat text/outcome'), ('new', '★无出处')]:
    print('  --- %s: %d 句 ---' % (label, len(cat[k])))
    for it in cat[k]:
        print('      %s：%s' % (it[0], it[1]))
print()
print('  剧本「结构核验」表自称：复用台词 6 句，全部来自 lines_allowed ✅ 未新编')
print('  实测：lines_allowed %d 句 + beat 出处 %d 句 + 无出处 %d 句 = %d'
      % (len(cat['allowed']), len(cat['beat']), len(cat['new']), len(lines)))
print('  → 无出处句占比 %d%%' % round(100.0 * len(cat['new']) / len(lines)))

print()
print('=' * 72)
print('审计 14R：小说行为细节能否挂到 behavior_evidence / beat')
print('=' * 72)
novel = open(P('outputs', '小说_第01章.md'), encoding='utf-8').read()
nbody = novel.split('## 一', 1)[1].split('> **渲染记录**')[0]
nflat = re.sub(r'[^\u4e00-\u9fff]', '', nbody)

# 证据源：L4 canon_events + render_brief beat 的 text/outcome + L2 event_refs.what
evidence = []
for c in NAP['L4_chronicle']['canon_events']:
    evidence.append(('canon/' + c['event_id'], c['what']))
for b in RB['source_beats']:
    evidence.append(('beat/' + b['node'], b['text']))
    evidence.append(('beat/' + b['node'], b['outcome']))
for cid, c in NAP['L2_character'].items():
    for ev in c.get('behavior_evidence', []):
        evidence.append(('ev/' + ev['claim'][:10], ev['stat']))
        for er in ev.get('event_refs', []):
            evidence.append(('ev/' + er['event_id'], er['what']))

hit = 0
for src, txt in evidence:
    flat = re.sub(r'[^\u4e00-\u9fff]', '', txt)
    for frag in re.split(r'[，。；、（）()：:；？！]', flat):
        if len(frag) >= 4 and frag in nflat:
            hit += 1
            print('  ✓ %-22s ← %s' % (frag[:22], src))
            break
print('  小计：可挂靠证据的行为细节 %d 处' % hit)

print()
print('  未挂靠的具体新增细节（抽样，已在审计1 列出 15 项）：')
print('    木头鸟 / 小刀 / 铺了草 / 煮了一锅热水 / 缝手 / 四升半 / 一天一升 / 端碗都端不稳')
print('  → 违反 V4 设计书 §5「无日志未支持的事件」，且 regress.py 现有 10 条断言无一能检出')
