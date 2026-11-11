# -*- coding: utf-8 -*-
"""审计 2：跨镜头英文描述词一致性 / refs 指向 / 外观锚点凭空发明 / 解说字数口径"""
import json, re, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
NAP = json.load(open(P('assets', 'NAP_v0.1.json'), encoding='utf-8'))
POOL = json.dumps(NAP, ensure_ascii=False)

print('=' * 72)
print('审计 7：同一角色的英文描述词是否跨镜头一致（Kling 一致性的前提）')
print('=' * 72)
sd = open(P('outputs', '视频_60秒分镜.md'), encoding='utf-8').read()
rows = [r for r in sd.split('\n') if re.match(r'^\| \d+ \|', r)]
desc = {
    '韩七': ['old soldier', 'old man', '52', 'grey-white short beard', 'sweat on temple'],
    '柳娘': ['woman', 'female hand', 'nails'],
    '阿石': ['16-year-old boy', 'boy'],
}
for who, keys in desc.items():
    print('  --- %s ---' % who)
    for r in rows:
        c = [x.strip() for x in r.split('|')]
        idx, pr, anchor = c[1], c[6], c[7]
        found = [k for k in keys if k.lower() in (pr + ' ' + anchor).lower()]
        if found:
            print('    镜%-3s %s' % (idx, found))

print()
print('=' * 72)
print('审计 8：L6 refs 指向的文件是否在 L2 views 中存在')
print('=' * 72)
for cid, r in NAP['L6_render'].items():
    ipa = r['refs'].get('ip_adapter')
    v = NAP['L2_character'][cid]['views']
    ok = ipa in v.values()
    print('  %-10s ip_adapter=%-22s 命中 views: %s' % (cid, ipa, ok))
    if not ok:
        print('             views 实际值: %s' % list(v.values()))

print()
print('=' * 72)
print('审计 9：分镜表「不可变锚点」列里的外观细节是否有资产出处')
print('=' * 72)
for r in rows:
    c = [x.strip() for x in r.split('|')]
    idx, anchor = c[1], c[7]
    for tok in ['左眉尾有一道浅疤', '灰白短须', '发髻低挽', '指甲短平', '深蓝布袄', '斧刃有缺口']:
        if tok in anchor:
            print('    镜%-3s 「%s」 资产出处: %s' % (idx, tok, '有' if tok in POOL else '★无'))

print()
print('=' * 72)
print('审计 10：解说字数口径')
print('=' * 72)
t = open(P('outputs', '解说_3分钟.md'), encoding='utf-8').read()
full = t[t.index('## 00:00'):t.index('## 制作备注')]
han = lambda s: len(re.findall(r'[\u4e00-\u9fff]', s))
print('  正文(含小标题)汉字 = %d' % han(full))
print('  稿内自述字数        = 831')
print('  差值                = %d 字 = %.1f 秒口播时长' % (831 - han(full), (831 - han(full)) / 270 * 60))
print('  稿内称 270 字/分 → 831 字应为 %.2f 分' % (831 / 270))
print('  实测 %d 字 → %.2f 分（低于 3 分钟规格 %.2f 分）' % (han(full), han(full) / 270, 3.0))

print()
print('=' * 72)
print('审计 11：阿石的 disputed claim 是否被提升成了渲染约束')
print('=' * 72)
a = NAP['L2_character']['ashi']
print('  disputed:')
for d in a['disputed']:
    print('    - %s | status=%s | %s' % (d['claim'], d['status'], d.get('reason', '')[:44]))
print('  L6_render.ashi.assertions = %s' % NAP['L6_render']['ashi']['assertions'])
print('  L6_render.ashi.prompt_template = %s' % NAP['L6_render']['ashi']['prompt_template'])
print('  → 「口癖"我能行"」是 untested，却出现在 assertions 与 prompt_template 中')

print()
print('=' * 72)
print('审计 12：分镜表剪辑顺序 vs 镜12 实际内容')
print('=' * 72)
print('  表头声明顺序: %s' % re.search(r'剪辑顺序.*', sd).group(0))
print('  镜12 画面栏  : %s' % rows[-1].split('|')[5].strip())
print('  → 镜12 内容为 d4(药箱空)+d3(绿眼)，不在声明的 d5_last 段内')
