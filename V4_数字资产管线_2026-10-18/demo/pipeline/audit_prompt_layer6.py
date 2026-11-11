# -*- coding: utf-8 -*-
"""审计 5：人设漂移定向核查（木头鸟 / 驿卒=soldier / L6 字段缺失）"""
import json, re, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
NAP = json.load(open(P('assets', 'NAP_v0.1.json'), encoding='utf-8'))

print('=' * 72)
print('审计 17：韩七「不信外人」claim 与小说中韩七行为的冲突')
print('=' * 72)
ev = NAP['L2_character']['hanqi']['behavior_evidence'][2]
print('  claim : %s' % ev['claim'])
print('  stat  : %s' % ev['stat'])
novel = open(P('outputs', '小说_第01章.md'), encoding='utf-8').read()
nbody = novel.split('## 一', 1)[1].split('> **渲染记录**')[0]
i = nbody.index('我回去数米')
j = nbody.index('第二天早上，他削出来的东西')
print()
print('  小说原文（第一夜尾段）：')
for ln in nbody[nbody.index('后半夜我起来添柴'):nbody.index('那孩子走的时候把它攥在手里')].strip().split('\n'):
    print('    ' + ln.strip())
print()
print('  → 韩七（对外来者"先算粮、不先算人"）为流民孩子削了一只木鸟并留在门槛上')
print('  → 这是「不信外人」的直接反例，且无任何 event_id 支撑')
print('  → 现有 regress.py 10 条断言：无一条能检出「人设漂移」或「无出处行为」')

print()
print('=' * 72)
print('审计 18：分镜表英文角色描述 vs NAP role（语义错位）')
print('=' * 72)
sd = open(P('outputs', '视频_60秒分镜.md'), encoding='utf-8').read()
rows = [r for r in sd.split('\n') if re.match(r'^\| \d+ \|', r)]
for r in rows:
    c = [x.strip() for x in r.split('|')]
    if 'soldier' in c[6].lower():
        print('  镜%s prompt 含 "soldier"：%s' % (c[1], c[6][:100]))
print('  NAP 韩七 role = %r（驿卒 ≠ soldier）' % NAP['L2_character']['hanqi']['role'])
print('  NAP 柳娘 role = %r' % NAP['L2_character']['liuniang']['role'])
print('  NAP 阿石 role = %r' % NAP['L2_character']['ashi']['role'])

print()
print('=' * 72)
print('审计 19：设计书 §3.2 要求 vs NAP 实际字段')
print('=' * 72)
need_l2 = ['views', 'expressions', 'actions', 'voice', 'persona', 'behavior_evidence',
           'invariants', 'forbidden', 'arc']
c = NAP['L2_character']['hanqi']
print('  L2 缺失字段: %s' % [k for k in need_l2 if k not in c])
need_l6 = ['negatives', 'refs', 'model_registry']
print('  L6 顶层缺失: %s（实际只有角色键 %s）'
      % ([k for k in need_l6 if k not in NAP['L6_render']], list(NAP['L6_render'].keys())))
print('  L7_derivatives = %r（空 → 产物未回写来源版本）' % NAP['L7_derivatives'])
print('  L6.refs.ip_adapter 悬空: %s'
      % [cid for cid, r in NAP['L6_render'].items()
         if r['refs']['ip_adapter'] not in NAP['L2_character'][cid]['views'].values()])
print('  L4_chronicle 缺 event 级 cause/effect/dramatic_score（只有 chapter 级 score）')
print('  L4 chapters[0] keys = %s' % list(NAP['L4_chronicle']['chapters'][0].keys()))
