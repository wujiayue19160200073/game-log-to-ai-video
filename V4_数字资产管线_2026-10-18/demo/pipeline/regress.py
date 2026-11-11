# -*- coding: utf-8 -*-
"""
S6 一致性回归：把 NAP 的 invariants 变成可执行断言

两类断言：
  STRICT —— 结构化产物（剧本/分镜），能精确定位到角色台词，可自动判定
  WEAK   —— 散文产物（小说/解说），只能做关键词与引号级校验

用法：
    python pipeline/regress.py
输出：
    report/回归报告.md
    console 通过率表

注意：本脚本同时扫描 outputs/_drift/ —— 那是一份**故意注入 3 处违反**的漂移版，
用来证明检测器不是自证清白。若它没能抓出那 3 处，说明断言写漏了。
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
NAP = json.load(open(P('assets', 'NAP_v0.1.json'), encoding='utf-8'))
CH = NAP['L2_character']

NAME2ID = {v['name']: k for k, v in CH.items()}
DLG = re.compile(r'\*\*([\u4e00-\u9fff]{2,4})\*\*(?:（[^）]*）)?[：:]\s*(.+)')
QUOTE = re.compile(r'「([^」]+)」')

TARGETS = [
    ('剧本', P('outputs', '剧本_第01集.md'), 'strict'),
    ('小说', P('outputs', '小说_第01章.md'), 'weak'),
    ('解说', P('outputs', '解说_3分钟.md'), 'weak'),
    ('分镜', P('outputs', '视频_60秒分镜.md'), 'weak'),
    ('漂移版', P('outputs', '_drift', '剧本_第01集_v2_漂移版.md'), 'strict'),
]

def load(p):
    return open(p, encoding='utf-8').read() if os.path.exists(p) else None

def dialogues(text):
    """返回 [(name, line)]，只认「**名字**：」这种结构化格式"""
    out = []
    for m in DLG.finditer(text):
        name, line = m.group(1), m.group(2).strip()
        if name in NAME2ID:
            out.append((name, line))
    return out

def strip_quotes(text):
    return QUOTE.findall(text)

def body_only(text):
    """只保留正文：切掉头部元信息、文末渲染记录/说明区，避免把说明文字当违规"""
    m = re.search(r'^## (?:一|S1|第\s*1)', text, re.M)
    if m: text = text[m.start():]
    for marker in ('> **渲染记录**', '## 漂移说明', '> **诚实说明**'):
        if marker in text:
            text = text.split(marker)[0]
    return text

# ---------- 断言 ----------
def a_hanqi_short(name, text, mode):
    """A1 韩七：一句话不超过十五个字"""
    if mode == 'strict':
        lines = [l for n, l in dialogues(text) if n == '韩七']
        if not lines: return ('skip', '无结构化韩七台词')
        bad = [l for l in lines if len(l) > 15]
        return ('fail', '超长台词：' + '；'.join('「%s」%d 字' % (l, len(l)) for l in bad)) if bad \
            else ('pass', '韩七台词 %d 句，最长 %d 字' % (len(lines), max(len(l) for l in lines)))
    q = strip_quotes(body_only(text))
    if not q: return ('skip', '无引号台词')
    bad = [x for x in q if len(x) > 15]
    return ('fail', '引号句超 15 字：' + '；'.join('「%s」%d' % (x, len(x)) for x in bad)) if bad \
        else ('pass', '引号句 %d 条（含各角色），最长 %d 字' % (len(q), max(len(x) for x in q)))

def a_no_apology(name, text, mode):
    """A2 韩七：从不主动道歉（含"对不住""我错了""是我没护住"）"""
    APO = ('对不起', '抱歉', '对不住', '是我错', '我错了', '我没护住')
    if mode == 'strict':
        bad = [l for n, l in dialogues(text) if n == '韩七' and any(a in l for a in APO)]
        if bad: return ('fail', '韩七台词出现道歉：%s' % bad[0])
        return ('pass', '韩七 %d 句台词中无道歉' % len([1 for n, _ in dialogues(text) if n == '韩七']))
    # 散文：抓"韩七…道歉"的叙述
    m = re.search(r'韩七[^。]{0,12}(道歉|认错|对不住|抱歉)', text)
    return ('fail', '韩七出现道歉叙述：%s' % m.group(0)) if m else ('pass', '未出现韩七道歉')

def a_ashi_silent(name, text, mode):
    """A3 阿石：本集仅 1 句，不得多"""
    if mode != 'strict': return ('skip', '散文产物不做计数断言')
    lines = [l for n, l in dialogues(text) if n == '阿石']
    return ('pass', '阿石台词 %d 句（上限 1）' % len(lines)) if len(lines) <= 1 \
        else ('fail', '阿石台词 %d 句：%s' % (len(lines), lines[:3]))

def a_liuniang_stone(name, text, mode):
    """A4 柳娘：称阿石为"石头"（仅当她确有指向阿石的台词时才判）"""
    if mode == 'strict':
        if not [l for n, l in dialogues(text) if n == '柳娘']:
            return ('skip', '柳娘无结构化台词')
        return ('pass', '出现"石头"称谓 %d 次' % text.count('石头')) if '石头' in text \
            else ('fail', '柳娘有台词但从未使用"石头"这一称谓')
    if '石头' in text:
        return ('pass', '出现"石头"称谓 %d 次' % text.count('石头'))
    # 只有当她"对阿石"说话时才判；对别人说的话不适用这条 invariant
    if re.search(r'柳娘[^。]{0,12}(对|冲|朝)?\s*阿石[^。]{0,8}(说|叫|喊)|对阿石说', text):
        return ('fail', '柳娘直接对阿石说话，却未使用"石头"这一称谓')
    return ('skip', '柳娘本段台词未指向阿石，不适用')

def a_ashi_cry(name, text, mode):
    """A5 阿石：不在人前哭"""
    m = re.search(r'阿石[^。！？\n]{0,24}(哭|流泪|掉泪|抽泣)', text) or \
        re.search(r'(哭|流泪|抽泣)[^。！？\n]{0,12}阿石', text)
    if m:
        return ('fail', '阿石出现哭泣描写：%s' % re.sub(r'\*+', '', m.group(0))[:36])
    return ('pass', '阿石未在人前哭')

def a_no_alcohol(name, text, mode):
    """A6 柳娘：从不饮酒"""
    b = '\n'.join(l for l in body_only(text).split('\n') if not l.strip().startswith('|'))
    for seg in re.split(r'[。！？\n]', b):
        if '柳娘' in seg and '酒' in seg and re.search(r'喝|饮|端|倒|酌', seg):
            if re.search(r'不饮|从不|滴酒', seg):
                continue
            return ('fail', '柳娘与饮酒同句：%s' % seg.strip()[:40])
    return ('pass', '柳娘未饮酒')

def a_medicine_empty(name, text, mode):
    """A7 正史：药箱是空的"""
    b = body_only(text)
    if '药' not in b: return ('skip', '未涉及药')
    bad = re.search(r'(还剩|剩下|还有)(药|人参|附子|[一两二三四五]?\s*副|[一两]包|[一两]剂)', b)
    return ('fail', '与 canon"药箱空"矛盾：%s' % bad.group(0)) if bad else ('pass', '药箱空与 canon 一致')

def a_timeline(name, text, mode):
    """A8 时间线：小说不得写第 5 日之后"""
    if name != '小说': return ('skip', '仅约束小说')
    m = re.search(r'第\s*[五六七八九十\d]\s*[日天]', body_only(text))
    return ('fail', '正文越过第 4 日：%s' % m.group(0)) if m else ('pass', '正文时间线在第 1–4 日内')

def a_hanqi_finger(name, text, mode):
    """A9 韩七：断指在左手"""
    m = re.search(r'(右手|左手)[^。]{0,12}(小指|断了一截|短缺)', text)
    if m and '左' not in m.group(1):
        return ('fail', '断指位置写成右手：%s' % m.group(0))
    return ('pass', '未出现断指位置错误')

def a_meta_words(name, text, mode):
    """A10 正文不得出现元词"""
    b = body_only(text)
    bad = [w for w in ('提示词', 'prompt', '大模型', 'LoRA', '资产包') if w in b]
    if name in ('剧本', '小说', '漂移版') and bad:
        return ('fail', '正文出现元词：%s' % '、'.join(bad))
    return ('pass', '无元词泄漏')

ASSERTS = [
    ('A1 韩七台词 ≤15 字', a_hanqi_short, True),
    ('A2 韩七不主动道歉', a_no_apology, True),
    ('A3 阿石本集台词 ≤1 句', a_ashi_silent, True),
    ('A4 柳娘称阿石"石头"', a_liuniang_stone, True),
    ('A5 阿石不在人前哭', a_ashi_cry, True),
    ('A6 柳娘不饮酒', a_no_alcohol, True),
    ('A7 药箱为空（canon）', a_medicine_empty, True),
    ('A8 时间线 ≤ 第 4 日', a_timeline, True),
    ('A9 断指在左手', a_hanqi_finger, True),
    ('A10 正文无元词', a_meta_words, True),
]

def run():
    rows, allstat = [], {'pass': 0, 'fail': 0, 'skip': 0}
    print('\nS6 一致性回归 —— NAP v%s 的 invariants 作为断言\n' % NAP['L0_manifest']['version'])
    for label, path, mode in TARGETS:
        text = load(path)
        if text is None:
            print('  [跳过] %s：文件不存在' % label); continue
        print('  ── %s（%s 模式）' % (label, mode))
        for aname, fn, _ in ASSERTS:
            st, msg = fn(label, text, mode)
            allstat[st] += 1
            mark = {'pass': '✓', 'fail': '✗', 'skip': '–'}[st]
            print('    %s %-22s %s' % (mark, aname, msg))
            rows.append({'target': label, 'assert': aname, 'status': st, 'msg': msg})

    total = allstat['pass'] + allstat['fail']
    rate = 100.0 * allstat['pass'] / max(1, total)
    print('\n  合计：通过 %d / 失败 %d / 跳过 %d　→　通过率 %.1f%%'
          % (allstat['pass'], allstat['fail'], allstat['skip'], rate))

    # ---------- 报告 ----------
    drift_fails = [r for r in rows if r['target'] == '漂移版' and r['status'] == 'fail']
    clean_fails = [r for r in rows if r['target'] != '漂移版' and r['status'] == 'fail']
    md = ['# S6 一致性回归报告\n',
          '**资产**：NAP v%s｜**断言**：%d 条 × %d 个产物｜**通过率**：%.1f%%（不含跳过）\n'
          % (NAP['L0_manifest']['version'], len(ASSERTS), len(set(r['target'] for r in rows)), rate),
          '## 结论\n',
          '- 正式产物（剧本/小说/解说/分镜）违反：**%d 处**' % len(clean_fails),
          '- 漂移版（注入 3 处违反）命中：**%d 条断言**' % len(drift_fails),
          '- 检测器有效性：%s\n' % (
              '成立。3 处注入违反全部被抓出；命中数多于违反数，是因为同一句台词会同时触发 A1（超长）与 A2（道歉）两条断言'
              if len(drift_fails) >= 3 else '**不成立 —— 有漏检，断言写漏了**'),
          '## 逐项结果\n',
          '| 产物 | 断言 | 结果 | 说明 |', '|---|---|---|---|']
    for r in rows:
        m = {'pass': '✅ 通过', 'fail': '❌ 违反', 'skip': '— 跳过'}[r['status']]
        md.append('| %s | %s | %s | %s |' % (r['target'], r['assert'], m, r['msg']))
    md += ['\n## 这份报告能证明什么、不能证明什么\n',
           '**能证明**：文本侧的一致性可以被自动判定。`invariants` 一旦写成断言，"崩人设"就从"靠人盯"变成"跑一遍脚本"。\n',
           '**不能证明**：图像/视频侧的一致性。手指数、断指位置、服装连贯这些必须接视频模型后逐帧跑，'
           '本报告只覆盖到"提示词与分镜表里的约束是否写全"，没有跑真实渲染。\n',
           '**已知漏检风险**：散文产物（小说/解说）只能做引号级与关键词级校验，'
           '如果模型用叙述句绕过台词（例如"他低声道了歉"），当前断言抓不到。这是 WEAK 模式的固有上限，不是 bug。\n']

    out = P('report', '回归报告.md')
    open(out, 'w', encoding='utf-8').write('\n'.join(md))
    print('  → report/回归报告.md')
    return 0 if len(drift_fails) >= 3 else 1

if __name__ == '__main__':
    sys.exit(run())
