# -*- coding: utf-8 -*-
"""一次性审计：量化 V4 demo 四产物的可校验缺陷（供 02_提示词与文学层 引用为事实基础）"""
import json, re, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
NAP = json.load(open(P('assets', 'NAP_v0.1.json'), encoding='utf-8'))
RB = json.load(open(P('outputs', 'render_brief.json'), encoding='utf-8'))
POOL = json.dumps(NAP, ensure_ascii=False) + json.dumps(RB, ensure_ascii=False)

print('=' * 70)
print('审计 1：小说正文细节是否有资产出处')
print('=' * 70)
novel = open(P('outputs', '小说_第01章.md'), encoding='utf-8').read()
nbody = novel.split('## 一', 1)[1].split('> **渲染记录**')[0]
cands = ['木头鸟', '小刀', '铺了草', '稻草', '煮了一锅热水', '缝手', '缝的是皮',
         '探他的额头', '头磕在青石', '四升半', '端碗都端不稳', '柴堆只剩一层底',
         '二十来步', '一天一升', '手抖']
bad = [c for c in cands if c in nbody and c not in POOL]
print('  正文汉字数: %d' % len(re.findall(r'[\u4e00-\u9fff]', nbody)))
print('  无资产出处的细节 %d/%d:' % (len(bad), len(cands)))
for c in bad:
    print('    - %s' % c)

print()
print('=' * 70)
print('审计 2：引号台词是否越出 lines_allowed')
print('=' * 70)
allowed = {l['line'] for l in RB['lines_allowed']}
for f in ['小说_第01章.md', '解说_3分钟.md', '剧本_第01集.md']:
    t = open(P('outputs', f), encoding='utf-8').read()
    qs = re.findall(r'「([^」]+)」', t)
    out = [q for q in qs if q not in allowed]
    print('  %-16s 引号句%2d  越界%d  %s' % (f, len(qs), len(out), out[:4]))

print()
print('=' * 70)
print('审计 3：分镜表 风格锚 / 不可变锚点 是否真进 prompt')
print('=' * 70)
sd = open(P('outputs', '视频_60秒分镜.md'), encoding='utf-8').read()
rows = [r for r in sd.split('\n') if re.match(r'^\| \d+ \|', r)]
style = ['19c', 'film grain', 'desaturated', 'shallow depth of field']
nolo = 0
for r in rows:
    c = [x.strip() for x in r.split('|')]
    idx, pr, anchor = c[1], c[6], c[7]
    hit = sum(1 for k in style if k.lower() in pr.lower())
    if hit <= 1:
        nolo += 1
    print('  镜%-3s 风格锚%d/4  锚点%d字  prompt含@参考:%s  %s'
          % (idx, hit, len(anchor), '@' in pr, '← 未注入' if hit <= 1 else ''))
print('  未注入风格锚的镜头: %d/%d' % (nolo, len(rows)))

print()
print('=' * 70)
print('审计 4：解说 分段时长 vs 每20秒一个信息增量')
print('=' * 70)
t = open(P('outputs', '解说_3分钟.md'), encoding='utf-8').read()
body = t[t.index('## 00:00'):t.index('## 制作备注')]
cur = None
chunks = []
for ln in body.split('\n'):
    m = re.match(r'^## (\d\d:\d\d)\D+(\d\d:\d\d)\s*(.*)$', ln)
    if m:
        cur = {'a': m.group(1), 'b': m.group(2), 't': m.group(3), 'c': []}
        chunks.append(cur)
    elif cur is not None:
        cur['c'].append(ln)
tot = 0
over = 0
for ch in chunks:
    txt = '\n'.join(ch['c'])
    n = len(re.findall(r'[\u4e00-\u9fff]', txt))
    tot += n
    m1 = int(ch['a'][:2]) * 60 + int(ch['a'][3:])
    m2 = int(ch['b'][:2]) * 60 + int(ch['b'][3:])
    dur = m2 - m1
    if dur > 20:
        over += 1
    print('  %s-%s %3ds %-22s 汉字%3d %s'
          % (ch['a'], ch['b'], dur, ch['t'].strip()[:20], n, '<<< 超20秒' if dur > 20 else ''))
print('  超20秒的分段: %d/%d   正文汉字 %d → %.1f 秒 ≈ %.2f 分'
      % (over, len(chunks), tot, tot / 270 * 60, tot / 270))

print()
print('=' * 70)
print('审计 5：解说数字断言 vs NAP provenance')
print('=' * 70)
prov = NAP['L0_manifest']['provenance']
print('  NAP events_total=%s  sessions_aggregated=%s' % (prov['events_total'], prov['sessions_aggregated']))
for claim in ['46 条事件', '21 局', '20 多局']:
    print('  解说称「%s」 %s' % (claim, 'OK' if claim in body else '★不在文中'))
print('  韩七「护短」stat: %s' % NAP['L2_character']['hanqi']['behavior_evidence'][1]['stat'])
print('  韩七「护短」support_sessions=%s'
      % NAP['L2_character']['hanqi']['behavior_evidence'][1]['support_sessions'])

print()
print('=' * 70)
print('审计 6：NAP L6_render 字段现状（决定 L-D 层要补什么）')
print('=' * 70)
for cid, r in NAP['L6_render'].items():
    print('  %-10s keys=%s' % (cid, list(r.keys())))
print('  L6 顶层 keys = %s  （缺 negatives 通用集 / model_registry / style_anchor）'
      % list(NAP['L6_render'].keys()))
print('  L2 韩七 keys = %s' % list(NAP['L2_character']['hanqi'].keys()))
print('  缺 forbidden[] 字段: %s'
      % ('forbidden' not in NAP['L2_character']['hanqi']))
print('  L4_chronicle keys = %s' % list(NAP['L4_chronicle'].keys()))
