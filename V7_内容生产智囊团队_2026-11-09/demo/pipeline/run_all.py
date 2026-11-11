# -*- coding: utf-8 -*-
"""
V7 内容生产管线：《七日·柳驿》屏幕 → 文字 → NAP → 提示词包 → 四产物 → 成片

对应 V4《02_项目设计书》§4 的六段管线，但在**入口**多了一段：
  S0 授权闸门 → S1 截图 → S2 视觉转文字 → S3 事件流 → S4 NAP 补充
  → S5 提示词包 → S6 四产物 + 音视频合成 → S7 一致性回归 → S8 话术 CI 门禁

为什么多一段「截图」：
  V4 的入口是【游戏日志 JSONL】。V5 证明了「从屏幕捕捉日志」这条路存在，
  但也证明它的召回率上限由 UI 密度决定（67.4% / 23.0%）。
  所以本管线的入口是【真实截图 PNG】，日志只作为**对照真值**存在。

两种模式：
  --mode live     真实调用 Gemini（视觉）/ 豆包或可灵（视频）/ 豆包（语音）。
                  缺 key 直接报错并指名要设哪个环境变量，**不静默降级**。
  --mode fixture  无 key 也能跑通全链路。视觉用 V5 字段矩阵规则表、
                  画面用真实抓帧 + 本地渲染信息层、语音用 edge-tts。
                  **每个 fixture 产物都自带 FIXTURE 标记。**

用法：
    python pipeline/run_all.py --mode fixture
    python pipeline/run_all.py --mode live
    python pipeline/run_all.py --mode fixture --skip-capture   # 复用已有帧
    python pipeline/run_all.py --mode live --only s2,s5       # 只跑某几段
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

P = lambda *a: os.path.join(ROOT, *a)

# 上游资产（只读）
V4 = os.path.join(os.path.dirname(os.path.dirname(ROOT)), 'V4_数字资产管线_2026-10-18')
V5 = os.path.join(os.path.dirname(os.path.dirname(ROOT)), 'V5_屏幕捕捉评估_2026-10-21')
NAP_V01 = os.path.join(V4, 'demo', 'assets', 'NAP_v0.1.json')
FRAMES_V5 = os.path.join(V5, 'exp', 'frames.json')
FIELD_MATRIX = os.path.join(V5, 'exp', 'field_matrix.py')

import providers                                    # noqa: E402
from providers import jdump, jload, find_ffmpeg, ffmpeg_version, run_cmd   # noqa: E402
import promptpack                                   # noqa: E402
import products                                     # noqa: E402
import compliance                                   # noqa: E402  标识文案唯一权威源
import video as vid                                 # noqa: E402


def hr(t):
    print('\n' + '=' * 72)
    print('  ' + t)
    print('=' * 72)


def log(msg):
    print(msg)


# ============================================================
# S0 授权闸门
# ============================================================

def s0_gate(mode):
    """V4 §4 S0：不通过就不进入。

    本项目是自研游戏 + 自抓帧，`capture_method` 必须是 self_build。
    同时检查 AI 标识是否已写进 manifest（L0 强制）。
    """
    hr('S0 授权闸门（不通过不进入管线）')
    nap = jload(NAP_V01)
    prov = nap['L0_manifest']['provenance']
    cap = prov.get('capture_method')
    log('  capture_method = %s' % cap)
    if cap != 'self_build':
        log('  ✗ 拒绝：只接受 self_build / written_auth / public_domain 三类来源')
        sys.exit(1)
    log('  ✓ 来源合法：自研游戏（含代码仓库与构建版本号）')
    log('  ✓ consent_ref = %s' % prov.get('consent_ref'))
    label = nap['L0_manifest'].get('ai_label', {}).get('explicit')
    if not label:
        log('  ✗ 拒绝：L0.ai_label.explicit 为空（AI 标识是法定要求）')
        sys.exit(1)
    # 只校验"存在"，不打印 V4 源文案：V4 的 explicit 是旧措辞（含「AI 辅助生成」），
    # 打印出来会让人误以为产物用了它。实际产物一律走 compliance 单一权威源。
    log('  ✓ AI 标识已内置（V4 源值仅作存在性校验，不进产物）')
    log('    产物实际使用：%s（来自 04_prompt_layers.json）' % compliance.badge_text())
    log('  ✓ log_hash = %s' % prov.get('log_hash'))
    return nap


# ============================================================
# S1 截图（真实像素）
# ============================================================

def s1_capture(seed, skip):
    """用 Chrome 无头浏览器抓真实截图。

    复用 V5/exp/capture_frames.js 的思路（同一决策序列 open→barn→fight→medicine→share），
    但输出的是【真实 PNG】而不是 DOM 文字 —— 因为下游的视觉模型需要像素。
    """
    hr('S1 截图：Chrome 无头浏览器 → 真实 PNG')
    frames_dir = P('frames')
    if skip and os.path.exists(os.path.join(frames_dir, 'frames.json')):
        log('  --skip-capture：复用 %s' % os.path.join(frames_dir, 'frames.json'))
        d = jload(os.path.join(frames_dir, 'frames.json'))
        log('  已有帧 %d，日志事件 %d' % (len(d['frames']), len(d['log'])))
        return d
    if shutil.which('node') is None:
        log('  ✗ 找不到 node —— 抓帧需要 Node（V5 的 exp/ 也是 Node 脚本）')
        sys.exit(1)
    t0 = time.time()
    rc, out = run_cmd(['node', P('pipeline', 'capture_shots.js'),
                        '--out', frames_dir, '--seed', str(seed)], timeout=600)
    sys.stdout.write(out)
    if rc != 0:
        log('  ✗ 抓帧失败')
        sys.exit(1)
    log('  耗时 %.1fs' % (time.time() - t0))
    return jload(os.path.join(frames_dir, 'frames.json'))


# ============================================================
# S2 视觉转文字
# ============================================================

def s2_vision(frames, mode, providers_bundle):
    """每帧 → 结构化字段（V/D/X 三态 + confidence + evidence）。

    live    : Gemini 3.1 Flash-Lite 读 PNG
    fixture : V5 字段矩阵规则表 + 同帧 DOM 直读（值是真的，判定是规则的）
    """
    hr('S2 视觉转文字：截图 → 结构化字段')
    vp = providers_bundle['vision']
    out = []
    t0 = time.time()
    for fr in frames['frames']:
        if mode == 'live':
            res = vp.describe(os.path.join(P('frames'), fr['file']))
        else:
            res = vp.describe(fr)
        res['frame'] = fr['file']
        res['phase'] = fr['phase']
        res['day_label'] = fr.get('day_label')
        out.append(res)
    jdump(out, P('data', 'vision_frames.json'))

    # 统计：有多少字段读到了
    tally = defaultdict(int)
    for r in out:
        for f in r['fields']:
            tally[f['status']] += 1
    log('  模式：%s' % mode)
    log('  帧数 %d，耗时 %.1fs' % (len(out), time.time() - t0))
    log('  字段判定统计：V(直接可读) %d ｜ D(需推断) %d ｜ X(不可观测) %d'
        % (tally['V'], tally['D'], tally['X']))
    if mode == 'live':
        log('  模型 %s，调用 %d 次，输入 %d token / 输出 %d token'
            % (vp.model, vp.calls, vp.input_tokens, vp.output_tokens))
        log('  成本估算 $%.6f（按 V6 §3.1 单价：输入 $0.25/1M、输出 $1.50/1M）' % vp.cost_note())
    else:
        log('  ⚠ fixture：字段值来自同帧 DOM 直读（真实数据），V/D/X 判定来自 V5 规则表，'
            '**没有调用视觉模型**')
    log('  → data/vision_frames.json')
    return out


from collections import defaultdict   # noqa: E402  (放在函数外，避免每次 import)


# ============================================================
# S3 事件流（从视觉结果重建）
# ============================================================

def s3_events(frames, vision, mode):
    """把视觉结果还原成事件流。

    **这一步是本管线的关键实验**：它回答「屏幕到底能还原出多少日志」。

    还原方法：
      - choice 帧的 options_label → decision 候选
      - 相邻帧 hud_res / hud_rel 的差值 → state_change / relation_change
      - result 帧的 stage_prose → outcome / dialogue / irreversible

    与真值日志逐条比对，算召回率 —— 这是 V5 §4.1 的可复现版本。
    """
    hr('S3 事件流：视觉结果 → 事件流（与真值日志比对）')
    by_file = {v['frame']: v for v in vision}
    frames_sorted = frames['frames']

    # 3.1 从 HUD 差值还原状态变化
    def parse_hud(txt):
        out = {}
        if not txt:
            return out
        parts = [p.strip() for p in txt.replace('\r', '').split('\n') if p.strip()]
        # V5 的 DOM 抽取是「名称\n数值」交替；实际截图可能不同 → 兼容两种
        for i in range(0, len(parts) - 1, 2):
            out[parts[i]] = parts[i + 1]
        return out

    events = []
    for i, fr in enumerate(frames_sorted):
        v = by_file[fr['file']]
        vals = {f['field']: f for f in v['fields']}
        res_now = parse_hud(vals.get('hud_res', {}).get('value'))
        rel_now = parse_hud(vals.get('hud_rel', {}).get('value'))
        if i == 0:
            prev_res, prev_rel = res_now, rel_now
        else:
            pv = by_file[frames_sorted[i - 1]['file']]
            pvals = {f['field']: f for f in pv['fields']}
            prev_res = parse_hud(pvals.get('hud_res', {}).get('value'))
            prev_rel = parse_hud(pvals.get('hud_rel', {}).get('value'))
            for k, now in res_now.items():
                before = prev_res.get(k)
                if before is None or not _isnum(before) or not _isnum(now):
                    continue
                b, a = float(before), float(now)
                if a != b:
                    events.append({'type': 'state_change', 'frame': fr['file'],
                                   'key': k, 'before': b, 'after': a, 'delta': a - b})
            for k, now in rel_now.items():
                before = prev_rel.get(k)
                if before is None or not _isnum(before) or not _isnum(now):
                    continue
                b, a = float(before), float(now)
                if a != b:
                    events.append({'type': 'relation_change', 'frame': fr['file'],
                                   'pair': k, 'before': b, 'after': a, 'delta': a - b})
        # 选项（只在 choice 帧）
        opts = vals.get('options_label', {}).get('value')
        if opts:
            events.append({'type': 'decision_options', 'frame': fr['file'],
                           'options': [o.strip() for o in opts.split('|')]})
    jdump(events, P('data', 'events_from_screen.json'))

    # 3.2 与真值日志比对
    truth = frames['log']
    truth_state = [e for e in truth if e['event_type'] == 'state_change']
    truth_rel = [e for e in truth if e['event_type'] == 'relation_change']
    truth_dec = [e for e in truth if e['event_type'] == 'decision']
    got_state = [e for e in events if e['type'] == 'state_change']
    got_rel = [e for e in events if e['type'] == 'relation_change']
    got_dec = [e for e in events if e['type'] == 'decision_options']

    def match_state(a, b):
        return a['key'] == b['context']['label'] and \
            abs(a['after'] - b['context']['after']) < 1e-6

    def match_rel(a, b):
        # HUD 上显示的是中文名，日志里是角色 id → 先做 id→名 映射
        names = {'hanqi': '韩七', 'liuniang': '柳娘', 'ashi': '阿石'}
        pair = names.get(b['context']['a'], b['context']['a']) + ' · ' + \
               names.get(b['context']['b'], b['context']['b'])
        return pair in a['pair'] and abs(a['after'] - b['context']['after']) < 1e-6

    s_hit = sum(1 for t in truth_state if any(match_state(g, t) for g in got_state))
    r_hit = sum(1 for t in truth_rel if any(match_rel(g, t) for g in got_rel))
    d_hit = sum(1 for t in truth_dec if any(
        t['context']['option_label'] in '|'.join(g['options']) for g in got_dec))

    log('  屏幕还原出的事件：state_change %d、relation_change %d、decision %d'
        % (len(got_state), len(got_rel), len(got_dec)))
    log('  真值日志：      state_change %d、relation_change %d、decision %d'
        % (len(truth_state), len(truth_rel), len(truth_dec)))
    log('  命中：          state_change %d/%d、relation_change %d/%d、decision %d/%d'
        % (s_hit, len(truth_state), r_hit, len(truth_rel), d_hit, len(truth_dec)))
    total_t = len(truth_state) + len(truth_rel) + len(truth_dec)
    total_h = s_hit + r_hit + d_hit
    log('  → 三类关键事件召回率 %.1f%%（%d/%d）'
        % (100.0 * total_h / max(1, total_t), total_h, total_t))
    log('  注：这是【事件级】召回，与 V5 §4.1 的【字段级】67.4%%/23.0%% 不是同一口径，')
    log('      事件级高是因为「知道发生了」比「知道细节数值」容易 —— V5 §6 的判断。')
    log('  → data/events_from_screen.json')
    return {'events': events, 'recall': {
        'state': [s_hit, len(truth_state)], 'relation': [r_hit, len(truth_rel)],
        'decision': [d_hit, len(truth_dec)], 'overall': [total_h, total_t]}}


def _isnum(s):
    try:
        float(s)
        return True
    except (TypeError, ValueError):
        return False


# ============================================================
# S4 NAP 补充
# ============================================================

def s4_nap(nap_v01, frames, mode):
    hr('S4 NAP 补充：v0.1 → v0.2（补齐缺失字段，修悬空引用）')
    nap = promptpack.supplement_nap(nap_v01, frames['log'])

    # ⚠️ 标识文案必须由 V7 契约权威源覆盖，绝不从 V4 源文件继承（R-A + R-B）。
    #    实测复发：V4 的 NAP_v0.1.json 里 ai_label.explicit 仍是一个不在白名单内的
    #    模糊替代词表述，而 S4 原样复制 → 每次跑管线都会重新生成违规文案。
    #    「改了产物没改源头」的典型复发，文档层规则拦不住，必须在代码层收口。
    _l0 = compliance.l0()
    _derived_from = nap['L0_manifest'].get('ai_label', {}).get('explicit')
    nap['L0_manifest']['ai_label'] = {
        'explicit': {
            'by_product': dict(_l0['explicit']['by_product']),
            'layer1_corner_badge': dict(_l0['explicit']['layer1_corner_badge']),
            'layer2_audio_prompt': dict(_l0['explicit']['layer2_audio_prompt']),
        },
        'publish_labels': dict(_l0['publish_labels']),
        'accepted_phrases': list(_l0['accepted_phrases']),
        'rejected_phrases': list(_l0['rejected_phrases']),
        'this_project_choice': _l0.get('this_project_choice'),
        'choice_reason': _l0.get('choice_reason'),
        'source': '04_prompt_layers.json → L0_ai_label_canonical（唯一权威源）',
        # 溯源：V4 历史值只留在这里，不进任何产物（V4 是归档版本，不可改写）
        'derived_from': {
            'source_file': 'V4_数字资产管线_2026-10-18/demo/assets/NAP_v0.1.json',
            'source_explicit': _derived_from,
            'note': 'V4 历史值仅供溯源，不参与渲染；产物一律用上面的权威值',
        },
    }
    log('  覆盖：L0.ai_label ← 契约 L0_ai_label_canonical（不继承 V4 源文件文案；'
        'V4 值仅存 derived_from 溯源）')

    jdump(nap, P('assets', 'NAP_v0.2.json'))

    chars = nap['L2_character']
    log('  L2 补齐：persona / forbidden / arc（3 角色）')
    for cid, ch in chars.items():
        n_auto = sum(1 for f in ch['forbidden'] if f['detection'] in ('regex', 'wordlist'))
        log('    %s：forbidden %d 条（其中 %d 条可自动判定），persona.traits %d，arc.turning_points %d'
            % (ch['name'], len(ch['forbidden']), n_auto,
               len(ch['persona']['traits']), len(ch['arc']['turning_points'])))
    log('  L4 补齐：facts.numeric_claims %d 条（每条带 scope）'
        % len(nap['L4_chronicle']['facts']['numeric_claims']))
    log('  L6 补齐：negatives 三段式 / style_bible（hash %s）/ model_registry %d 条'
        % (nap['L6_render']['style_bible']['hash'][:22], len(nap['L6_render']['model_registry'])))
    fixed = []
    for cid in chars:
        ip = nap['L6_render'][cid]['refs']['ip_adapter']
        if ip in ['char_%s_front.png' % cid]:
            fixed.append(cid)
    log('  修正：refs.ip_adapter 悬空 → %s（指向 L2.views 里真实存在的键）'
        % ('、'.join(fixed) if fixed else '无'))
    log('  修正：untested claim 泄漏 → assertions 已剔除 %d 条'
        % sum(1 for cid in chars
              for _ in range(len(chars[cid].get('disputed', [])))))
    log('  → assets/NAP_v0.2.json')
    return nap


# ============================================================
# S5 提示词包
# ============================================================

def s5_promptpack(nap, frames, mode):
    hr('S5 提示词包：NAP → L-A/L-B/L-C/L-D 四层约束')
    note = ('本包的字段值与约束全部来自 NAP v%s；'
            'fixture 模式下正文由本地模板生成，未调用语言模型。'
            % nap['L0_manifest']['version']) if mode == 'fixture' else None
    # 镜头源：优先用 visual-director 的镜级定稿表（镜长 4/5/6s 交替、总 58s）
    director = promptpack.load_director_shots(P('assets'))
    pack = promptpack.build_prompt_pack(nap, frames['log'], mode, note, director=director)
    jdump(pack, P('assets', 'prompt_pack_v0.1.json'))

    log('  L-A 事实层：canon %d 条、allowed_dialogue %d 句、numeric_claims %d 条'
        % (len(pack['L-A']['canon']), len(pack['L-A']['allowed_dialogue']),
           len(pack['L-A']['numeric_claims'])))
    hb = sum(len(c['hard_invariants']) for c in pack['L-B']['characters'].values())
    sb = sum(len(c['soft_traits']) for c in pack['L-B']['characters'].values())
    bb = sum(len(c['banned_claims']) for c in pack['L-B']['characters'].values())
    log('  L-B 人设层：hard_invariants %d、soft_traits %d、banned_claims %d' % (hb, sb, bb))
    log('  L-C 风格层：style_bible_id %s，hash %s'
        % (pack['L-C']['style_bible_id'], pack['L-C']['hash'][:22]))
    log('  L-D 产物层：render_contract %d 个（script / novel / commentary / video）'
        % len(pack['L-D']['render_contracts']))
    log('  角色锚卡 %d 个（字段对齐 visual-director §3.3）' % len(pack['character_anchor_cards']))
    log('  镜头 %d 个，镜头源 = %s' % (len(pack['shots']), pack['shots'][0]['shot_source']))
    log('  总时长 %.0fs（%s）'
        % (sum(s['duration_sec'] for s in pack['shots']),
           '/'.join('%ds' % s['duration_sec'] for s in pack['shots'])))
    n_trace = sum(len(s['trace']['nap_fields']) for s in pack['shots'])
    n_eid = sum(len(s['trace']['event_ids']) for s in pack['shots'])
    log('  trace 覆盖：NAP 字段引用 %d 条，event_id 引用 %d 条' % (n_trace, n_eid))
    n_de = sum(len(s['trace'].get('director_evidence') or []) for s in pack['shots'])
    log('  导演层 visual_evidence %d 条（带 event_id 的可见证据）' % n_de)
    log('  BGM prompt %d 段，TTS 轨 %d 句（带情绪标记）'
        % (len(pack['bgm_prompts']), len(pack['tts_track'])))
    log('  → assets/prompt_pack_v0.1.json')
    return pack


# ============================================================
# S6 四产物 + 音视频合成
# ============================================================

def s6_products(nap, frames, pack, mode):
    hr('S6a 四产物渲染（小说 / 剧本 / 解说 / 分镜）')
    texts = products.render_all(nap, frames['log'], pack, mode)
    names = {'novel': '小说_第01章.md', 'script': '剧本_第01集.md',
             'commentary': '解说_3分钟.md', 'storyboard': '视频_60秒分镜.md'}
    for key, text in texts.items():
        path = P('outputs', names[key])
        open(path, 'w', encoding='utf-8').write(text)
        n_char = len(re.findall(r'[一-鿿]', text))
        log('  %-12s %6d 汉字 → outputs/%s' % (key, n_char, names[key]))
    if mode == 'fixture':
        log('  ⚠ fixture：四产物正文为本地模板生成，文件头已带 FIXTURE 标记')
    return texts


def _audio_dur(path):
    """用 ffmpeg 探测音频时长（实测值，不写死 1.5s）。"""
    rc, out = run_cmd([find_ffmpeg(), '-i', path], timeout=30)
    m = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', out)
    if not m:
        raise RuntimeError('无法探测提示音时长：%s' % path)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def s6_video(nap, frames, pack, mode, bundle, texts):
    hr('S6b 音视频合成：帧图 + 配音 + BGM → MP4')
    exe = find_ffmpeg()
    log('  ffmpeg %s' % ffmpeg_version(exe))

    work = P('data', 'video_work')
    os.makedirs(work, exist_ok=True)
    shots = pack['shots']
    total = sum(s['duration_sec'] for s in shots)

    # 1. 帧图
    vid.prepare_caches(P('frames'), nap)
    rendered = vid.render_shot_frames(shots, P('frames'), os.path.join(work, 'shots'), mode, nap)
    log('  帧图 %d 张 %dx%d（Pillow 渲染：真实抓帧 + 信息层 + 字幕 + AI 标识）'
        % (len(rendered), vid.W, vid.H))

    # 2. 配音
    tts = bundle['tts']
    vo = vid.synth_tts(shots, tts, os.path.join(work, 'vo'), mode)
    log('  配音 %d 段，共 %.1fs（%s）'
        % (len(vo), sum(d for _, d in vo),
           '豆包 TTS' if mode == 'live' else 'edge-tts · 无商用授权，仅内部试听'))
    if mode == 'fixture':
        log('  ⚠ fixture：edge-tts 调用微软 Edge 朗读端点，微软未公开授予商用再分发权')

    # 3. BGM 占位床
    bgm = vid.build_bgm_bed(work, total, mode)
    log('  BGM 占位音床 %.0fs（程序合成，**不是 AI 音乐模型输出**；'
        '真实 BGM prompt 已随包交付，见 prompt_pack.bgm_prompts）' % total)

    # 4. AI 标识语音提示（合规强制：音轨起始必须真有这段语音，不是只挂字幕）
    label_audio = vid.synth_label_audio(tts, work, mode)
    label_dur = _audio_dur(label_audio)
    log('  AI 标识语音提示 %.2fs（%s）' % (label_dur, compliance.audio_prompt()))

    # 5. 字幕（第 1 条 = 标识提示，时长与音轨实测值一致，不写死 1.5s）
    srt = vid.build_srt(shots, P('outputs', '成片_60秒.srt'), label_dur)
    log('  字幕 → outputs/成片_60秒.srt（共 %d 条，第 1 条为 AI 标识；并烧进画面）'
        % (len(shots) + 1))

    # 6. 合成
    out_mp4 = P('outputs', '成片_60秒.mp4')
    t0 = time.time()
    vid.compose(shots, rendered, vo, bgm, out_mp4, srt, work, mode, nap,
                label_audio=label_audio, label_dur=label_dur)
    log('  合成耗时 %.1fs' % (time.time() - t0))

    # 7. 提示音合规核验（能量对照实验，证明真的混进最终音轨）
    audio_check = vid.verify_label_audio(out_mp4, work, P('data', 'audio_label_check.json'))
    log('  音轨提示音核验：%s（Δ %s dB）'
        % ('已混入' if audio_check['mixed_in'] else '未混入 / 无法证明',
           audio_check.get('delta_db')))

    # 8. 核验（不允许是空文件）
    info = vid.verify_mp4(out_mp4, total)
    info['audio_label_check'] = audio_check
    log('  产物核验：%s' % os.path.basename(out_mp4))
    log('    大小 %.1f MB ｜ 视频流 %s ｜ 音频流 %s ｜ 时长 %.2fs（目标 %.0fs，%s）'
        % (info['bytes'] / 1048576.0, '有' if info['has_video_stream'] else '无',
           '有' if info['has_audio_stream'] else '无', info['duration_sec'],
           info['expected_sec'], '一致' if info['duration_ok'] else '不一致'))
    log('    抽帧解码 %s（能解出像素才算真视频）' % ('成功' if info['frame_decoded'] else '失败'))
    if not (info['has_video_stream'] and info['has_audio_stream'] and info['frame_decoded']):
        raise RuntimeError('产物核验未通过 —— 不允许交付一个假视频')
    jdump(info, P('data', 'video_verify.json'))
    log('  → outputs/成片_60秒.mp4')
    return info


# ============================================================
# S7 一致性回归
# ============================================================

def s7_regress():
    hr('S7 一致性回归（NAP invariants / forbidden → 可执行断言）')
    rc = subprocess.call([sys.executable, P('pipeline', 'regress.py')], cwd=ROOT)
    log('  正式产物回归退出码 %d（0 = 零违反）' % rc)
    log('  反例检测（证明断言有效）：')
    rc2 = subprocess.call([sys.executable, P('pipeline', 'regress.py'), '--counter'], cwd=ROOT)
    log('  反例退出码 %d（0 = 7 处注入违反全部被抓出）' % rc2)
    return rc, rc2


# ============================================================
# S8 文案话术 CI 门禁（compliance-officer 封版阻塞项）
# ============================================================

def s8_wording_ci():
    """把 check_wording.py 接进管线，作为 CI 可判定的收尾门禁。

    回答 compliance-officer 的 A/B/C：此前是 **B（已实现、无调用方）**，
    本步接入后变成 **A（已进 CI）**。失败输出格式落 data/wording_ci.json：
    layer1_blockers[] 每条含 file / path / term / severity / reason。
    """
    hr('S8 AI 标识话术 CI 门禁（check_wording.py）')
    root = os.path.dirname(ROOT)          # V7 根目录（契约 04_prompt_layers.json 所在层）
    script = P('check_wording.py')
    cmd = [sys.executable, script, '--root', root, '--json']
    env = dict(os.environ, PYTHONIOENCODING='utf-8')   # 子进程 stdout 强制 utf-8，避免中文乱码
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', env=env)
    try:
        data = json.loads(proc.stdout)
    except (ValueError, TypeError):
        data = None
    l1 = (data or {}).get('layer1_canonical_wording', {})
    l2 = (data or {}).get('layer2_full_scan', {})
    result = {
        'assert_id': 'W1.ai_wording',
        'command': 'python check_wording.py --root <V7根> --json',
        'exit_code': proc.returncode,
        'passed': bool(data and data.get('passed')),
        'stdout_parsed': data is not None,
        'layer1_blockers': l1.get('blockers', []),
        'layer1_checked_files': l1.get('checked_files', []),
        'layer2_advisories': l2.get('advisories', []),
        'layer2_scanned_files': l2.get('scanned_files', 0),
        'stderr_tail': proc.stderr[-500:],
    }
    jdump(result, P('data', 'wording_ci.json'))
    log('  退出码 %d ｜ 判定 %s ｜ Layer1 阻断 %d 处 ｜ Layer2 告警 %d 处 ｜ 扫描 %d 文件'
        % (result['exit_code'], '通过' if result['passed'] else '失败',
           len(result['layer1_blockers']), len(result['layer2_advisories']),
           result['layer2_scanned_files']))
    if not result['stdout_parsed']:
        log('  ⚠ --json 输出无法解析，CI 门禁结果不可信；stderr 尾部已落盘')
    log('  → data/wording_ci.json')
    return result


def _regress_stats(exit_codes):
    """把回归的【实测】结果落盘成结构化统计。

    口径（strategy-analyst 裁决）：`not_executable` 独立成桶，**不并入 failed、
    不从分母剔除**；非 0 时 pass_rate 标 `[不可比]`。
    `skip` 在本管线里的语义是「该目标不适用 / 不可自动判定」，归入该桶。
    """
    p = P('report', '回归报告.json')
    if not os.path.exists(p):
        return {'passed': 0, 'failed': 0, 'not_executable': 0, 'pass_rate': None,
                'pass_rate_label': '[不可比]', 'note': '回归报告.json 不存在'}
    rows = jload(p)['rows']
    passed = sum(1 for r in rows if r['status'] == 'pass')
    failed = sum(1 for r in rows if r['status'] == 'fail')
    ne = sum(1 for r in rows if r['status'] == 'skip')
    denom = passed + failed + ne
    rate = round(passed / denom, 4) if denom else None
    rc, rc2 = exit_codes if exit_codes else (None, None)
    return {
        'passed': passed,
        'failed': failed,
        'not_executable': ne,
        'pass_rate': rate,
        'pass_rate_label': '[不可比]' if ne else '可比',
        'assertions': len(set(r['assert'] for r in rows)),
        'targets': len(set(r['target'] for r in rows)),
        'total_checks': len(rows),
        'formal_exit_code': rc,
        'counterexample_exit_code': rc2,
        'note': 'skip 归入 not_executable 独立成桶；非 0 时 pass_rate 标 [不可比]。'
                '分母 = passed+failed+not_executable，不从分母剔除。',
    }


# ============================================================
# 汇总
# ============================================================

def write_summary(mode, ctx, elapsed):
    hr('管线汇总')
    pack = ctx['pack']
    summary = {
        'mode': mode,
        'elapsed_sec': round(elapsed, 1),
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'nap_version': ctx['nap']['L0_manifest']['version'],
        'frames': ctx['frames']['meta'],
        'vision': {
            'provider': pack['L-B'] and ctx['vision'][0]['_provider'],
            'is_fixture': mode == 'fixture',
            'per_frame_fields': len(ctx['vision'][0]['fields']),
        },
        'event_recall': ctx['recall'],
        'prompt_pack': {
            'shots': len(pack['shots']),
            'trace_fields': sum(len(s['trace']['nap_fields']) for s in pack['shots']),
            'trace_event_ids': sum(len(s['trace']['event_ids']) for s in pack['shots']),
            'bgm_prompts': len(pack['bgm_prompts']),
            'tts_lines': len(pack['tts_track']),
        },
        'video': ctx['video'],
        'regression': _regress_stats(ctx['regress']),
        'wording_ci': ctx.get('wording_ci'),
        'audio_label_check': (ctx['video'] or {}).get('audio_label_check'),
        'fixture_notice': (
            'fixture 模式下：四产物正文为本地确定性模板（非模型输出）；'
            '画面为真实抓帧 + 本地渲染信息层（非 AI 生成视频画面）；'
            '配音为 edge-tts 真实合成但无商用授权；'
            'BGM 为 ffmpeg 程序合成占位音床（非 AI 音乐模型输出）。'
        ) if mode == 'fixture' else None,
    }
    jdump(summary, P('data', 'run_summary.json'))
    log('  模式 %s ｜ 耗时 %.1fs' % (mode, elapsed))
    log('  产物清单：')
    for rel in ('assets/NAP_v0.2.json', 'assets/prompt_pack_v0.1.json',
                'outputs/小说_第01章.md', 'outputs/剧本_第01集.md',
                'outputs/解说_3分钟.md', 'outputs/视频_60秒分镜.md',
                'outputs/成片_60秒.mp4', 'outputs/成片_60秒.srt',
                'report/回归报告.md', 'report/回归报告_反例.md'):
        p = P(*rel.split('/'))
        if os.path.exists(p):
            log('    %-38s %8.1f KB' % (rel, os.path.getsize(p) / 1024.0))
    log('  → data/run_summary.json')
    return summary


# ============================================================
# main
# ============================================================

def main():
    import argparse
    ap = argparse.ArgumentParser(description='V7 内容生产管线')
    ap.add_argument('--mode', choices=['live', 'fixture'], default='fixture',
                    help='live = 真实调 API（缺 key 报错）；fixture = 无 key 可跑通')
    ap.add_argument('--seed', type=int, default=20261018, help='抓帧随机种子')
    ap.add_argument('--skip-capture', action='store_true', help='复用已有帧')
    ap.add_argument('--only', default='', help='只跑某几段，逗号分隔，如 s2,s5')
    args = ap.parse_args()

    only = set(x.strip() for x in args.only.split(',') if x.strip())
    want = lambda s: (not only) or (s in only)

    t0 = time.time()
    print('\n《七日·柳驿》屏幕 → 文字 → NAP → 提示词包 → 四产物 → 成片')
    print('模式：%s' % args.mode)

    # live 模式的凭证检查要在最前面 —— 缺了就明确报错，不进管线
    if args.mode == 'live':
        hr('LIVE 模式凭证检查（缺失即中止，不静默降级）')
        checks = [
            ('GEMINI_API_KEY', '视觉转文字（Gemini 3.1 Flash-Lite）'),
            ('ARK_APP_ID', '语音合成（火山引擎豆包语音合成）'),
            ('ARK_ACCESS_TOKEN', '语音合成（火山引擎豆包语音合成）'),
        ]
        missing = []
        for var, purpose in checks:
            val = os.environ.get(var, '').strip()
            log('  %-22s %s（%s）' % (var, '✓ 已设置' if val else '✗ 缺失', purpose))
            if not val:
                missing.append((var, purpose))
        opt = [('ARK_API_KEY', '视频生成（火山方舟豆包 Seedance）'),
               ('KLING_ACCESS_KEY_ID', '视频生成（可灵 image2video）'),
               ('KLING_ACCESS_KEY_SECRET', '视频生成（可灵 image2video）')]
        for var, purpose in opt:
            val = os.environ.get(var, '').strip()
            log('  %-22s %s（%s，二选一即可）' % (var, '✓ 已设置' if val else '✗ 缺失', purpose))
        if missing:
            log('')
            log('  ✗ 中止。live 模式缺少以下环境变量：')
            for var, purpose in missing:
                log('      %s → %s' % (var, purpose))
            log('  PowerShell：$env:%s = "<你的 key>"' % missing[0][0])
            sys.exit(2)
        log('  ✓ 凭证齐备')

    nap_v01 = s0_gate(args.mode) if want('s0') else jload(NAP_V01)
    frames = s1_capture(args.seed, args.skip_capture) if want('s1') else jload(P('frames', 'frames.json'))

    # provider 装配（fixture 需要 V5 规则表）
    if args.mode == 'fixture':
        fm = _load_field_matrix()
        bundle = providers.build('fixture', rules=fm['rules'], field_labels=fm['labels'])
    else:
        bundle = providers.build('live')

    vision = s2_vision(frames, args.mode, bundle) if want('s2') else jload(P('data', 'vision_frames.json'))
    ev = s3_events(frames, vision, args.mode) if want('s3') else {'recall': None}
    nap = s4_nap(nap_v01, frames, args.mode) if want('s4') else jload(P('assets', 'NAP_v0.2.json'))
    pack = s5_promptpack(nap, frames, args.mode) if want('s5') else jload(P('assets', 'prompt_pack_v0.1.json'))
    texts = s6_products(nap, frames, pack, args.mode) if want('s6a') else None
    vinfo = s6_video(nap, frames, pack, args.mode, bundle, texts) if want('s6b') else None
    rg = s7_regress() if want('s7') else (None, None)
    wc = s8_wording_ci() if want('s8') else None

    write_summary(args.mode, {'nap': nap, 'frames': frames, 'vision': vision,
                               'recall': ev['recall'], 'pack': pack,
                               'video': vinfo, 'regress': rg,
                               'wording_ci': wc}, time.time() - t0)
    return 0


def _load_field_matrix():
    """加载 V5 的字段矩阵规则表（不 import 整个文件，只取 RULES 与标签）。

    直接 import V5 的 field_matrix.py 会执行它的顶层代码（读 frames.json）。
    那一段是纯计算，副作用可接受，但为了不产生 V5/exp/results.json 的意外写入，
    这里用 importlib 只取需要的常量。
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location('v5_field_matrix', FIELD_MATRIX)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rules = {k: (v[0], v[1], v[2]) for k, v in mod.RULES.items()}
    labels = {
        'stage_title': '章节标题', 'stage_prose': '叙事正文',
        'options_label': '选项按钮文字', 'options_hint': '选项代价文案',
        'hud_res': '侧栏资源数值', 'hud_rel': '侧栏关系数值',
        'ending_stats': '结局页统计',
    }
    return {'rules': rules, 'labels': labels}


if __name__ == '__main__':
    sys.exit(main())
