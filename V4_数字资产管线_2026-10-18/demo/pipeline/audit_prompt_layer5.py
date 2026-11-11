# -*- coding: utf-8 -*-
"""审计 4R2：修正证据匹配（连续子串最长匹配），验证小说可挂靠率"""
import json, re, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
NAP = json.load(open(P('assets', 'NAP_v0.1.json'), encoding='utf-8'))
RB = json.load(open(P('outputs', 'render_brief.json'), encoding='utf-8'))
novel = open(P('outputs', '小说_第01章.md'), encoding='utf-8').read()
nbody = novel.split('## 一', 1)[1].split('> **渲染记录**')[0]
nflat = re.sub(r'[^一-鿿]', '', nbody)
print('小说正文汉字数 %d' % len(nflat))

evidence = []
for l in RB['lines_allowed']:
    evidence.append(('lines_allowed/' + l['eid'], l['line']))
for c in NAP['L4_chronicle']['canon_events']:
    evidence.append(('canon/' + c['event_id'], c['what']))
for b in RB['source_beats']:
    evidence.append(('beat/' + b['node'], b['text']))
    evidence.append(('beat/' + b['node'], b['outcome']))
for cid, c in NAP['L2_character'].items():
    for ev in c.get('behavior_evidence', []):
        evidence.append(('ev/' + ev['claim'][:8], ev['stat']))
        for er in ev.get('event_refs', []):
            evidence.append(('ev/' + er['event_id'], er['what']))

# 最长公共子串式匹配：取每条证据里长度>=4 的最长汉字片段
def frags(txt, minlen=4):
    flat = re.sub(r'[^一-鿿]', '', txt)
    out = []
    for L in range(len(flat), minlen - 1, -1):
        for i in range(len(flat) - L + 1):
            sub = flat[i:i + L]
            if sub not in out:
                out.append(sub)
        if out:
            break
    return out

hit = 0
seen = set()
for src, txt in evidence:
    for f in frags(txt):
        if f in nflat and f not in seen:
            seen.add(f)
            hit += 1
            print('  ✓ %-24s ← %s' % (f[:24], src))
            break
print()
print('可挂靠证据的正文细节：%d 处' % hit)

# 反向：正文里有多少"专名/物件"是无出处的
print()
print('=== 专名与物件清单核对（正文出现 vs 证据池出现） ===')
POOL = re.sub(r'[^一-鿿]', '', json.dumps(NAP, ensure_ascii=False) + json.dumps(RB, ensure_ascii=False))
props = ['木头鸟', '小刀', '稻草', '草', '热水', '缝', '米', '升', '手抖', '端碗',
         '柴堆', '青石', '门槛', '麦种', '绳', '斧头', '刀', '手', '碗', '门闩']
for p in props:
    if p in nflat:
        print('  %-8s 正文:有  证据池:%s' % (p, '有' if p in POOL else '★无'))
