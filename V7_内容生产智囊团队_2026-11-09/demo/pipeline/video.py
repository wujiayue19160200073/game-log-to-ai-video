# -*- coding: utf-8 -*-
"""
S6 音视频合成：帧图 + 字幕 + 配音 + BGM → 可播放的 MP4。

**画面来源的诚实说明**（这是本模块最重要的一件事）：
  - live 模式：画面来自可灵/豆包 Seedance 的**真实生成视频**（有 API key 才跑得了）。
  - fixture 模式：**没有生图/生视频 API**，所以画面用【V5/V7 真实抓帧的游戏截图】
    加上【本地渲染的分镜信息层】（镜号、景别、运镜、字幕、锚点）。
    这是**真实像素 + 真实的 NAP 数据**，不是伪造的 AI 生成画面。
    但它**不是**"AI 生成的视频画面" —— 报告与产物里都会如实标注。

**字幕**：中文用 drawtext 烧进画面（fontfile=msyh.ttc），同时导出一份 .srt。
**配音**：live → 豆包 TTS；fixture → edge-tts（真实合成，但无商用授权，产物已标注）。
**BGM**：live → 音乐模型（本次不接）；fixture → ffmpeg 合成的低频环境床
           （明确标注为「程序合成占位音床，不是 AI 音乐模型输出」）。
"""

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from providers import find_ffmpeg, run_cmd, ffmpeg_version   # noqa: E402
import compliance   # noqa: E402  标识文案唯一读取入口（R-B 单一 owner）

# ---------------------------------------------------------------- 渲染参数

W, H = 1080, 1920          # 9:16 竖屏（V4 §5 与 visual-director §2.2 一致）
FPS = 30
FONT_CANDIDATES = [
    'C:/Windows/Fonts/msyh.ttc',       # 微软雅黑
    'C:/Windows/Fonts/simhei.ttf',     # 黑体
    'C:/Windows/Fonts/Deng.ttf',       # 等线
    'C:/Windows/Fonts/simsun.ttc',     # 宋体
]
BG = (14, 17, 22)           # 与游戏页 --bg:#0e1116 同色，接缝不突兀
AMBER = (232, 183, 100)      # 游戏主题色 --amber:#e8b764
ICE = (127, 179, 213)        # --ice:#7fb3d5
INK = (232, 238, 247)
INK3 = (109, 125, 147)

#: 画面上显示的风格锚短标签（完整 style_line 在 prompt 包里逐字进 prompt）
STYLE_LINE_TAG = '19c northern courier station / 深冬雪夜 / 油灯与灶火为唯一暖光源 / 低饱和胶片颗粒'


def pick_font():
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            return f
    return None


# ---------------------------------------------------------------- 字幕轨

def build_srt(shots, out_path, label_dur=1.5):
    """把每镜的 TTS 文本做成 SRT。

    **第 0 条是 AI 标识语音提示**：合规要求「音轨起始语音提示」，
    所以字幕轨的第 0 条就是它（与音轨注入的那条对齐）。

    `label_dur` 用 TTS 提示音的【实测时长】（fixture 下 edge-tts 合成约 3.19s），
    不写死 1.5s —— 字幕与音轨必须同长，且实测值要如实落盘，不能伪造。
    """
    def ts(sec):
        h = int(sec // 3600); m = int((sec % 3600) // 60); s = sec % 60
        return '%02d:%02d:%06.3f' % (h, m, s)
    lines = []
    lines.append('1\n%s --> %s\n%s\n' % (ts(0), ts(label_dur), compliance.audio_prompt()))
    for i, s in enumerate(shots, 2):
        lines.append('%d\n%s --> %s\n%s\n' % (i, ts(s['time_in']), ts(s['time_out']), s['tts']['text']))
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    return out_path


def aigc_metadata():
    """成片的 AIGC_* 元数据（8 个字段）。

    ⚠️ **MP4 容器默认丢弃自定义元数据** —— 只写 `-metadata` 而不加
    `-movflags use_metadata_tags` 会得到 0 个 AIGC_* 字段
    （注入"看起来成功"但元数据全丢）。这是 audio-lead 实测踩过的坑。
    """
    badge = compliance.badge_text()
    return {
        'AIGC_CONTENT_TYPE': 'AI 生成合成内容',
        'AIGC_LABEL_EXPLICIT': badge,
        'AIGC_LABEL_AUDIO': compliance.audio_prompt(),
        'AIGC_LABEL_SOURCE': 'V7/04_prompt_layers.json#L0_ai_label_canonical',
        'AIGC_PRODUCER': 'game2media-studio',
        'AIGC_SOURCE_TRACE': 'nap_liuyi_v01',
        # ⚠️ 实测：MP4 容器会丢弃空值元数据 —— 8 个字段只会落 7 个
        #    （aigc_metadata_ok=false）。第 8 个用显式哨兵值，保证 8 个都真实写入，
        #    且明确表示"本项目未配置外部披露页"，不伪造 URL。
        'AIGC_DISCLOSURE_URL': 'not_set',
        'AIGC_MODEL_MODE': 'fixture',
    }


# ---------------------------------------------------------------- 帧图渲染

def _crop_stage(img, rect):
    """按抓帧时记录的 stage 元素位置裁出叙事区。

    竖屏视频里放 16:9 的整页截图，叙事文字会小到看不清。
    裁出「叙事区」这一块再放大，观众才看得见正文与选项 ——
    而正文与选项正是「屏幕捕捉 → 文字」这一步的真正输入。
    没有 rect 时退回整图。
    """
    if not rect:
        return img
    x, y = rect.get('x', 0), rect.get('y', 0)
    w, h = rect.get('w', 0), rect.get('h', 0)
    if w <= 0 or h <= 0:
        return img
    left = max(0, min(x, img.width - 1))
    top = max(0, min(y, img.height - 1))
    right = min(img.width, left + w)
    bottom = min(img.height, top + h)
    if right - left < 200 or bottom - top < 150:
        return img
    return img.crop((left, top, right, bottom))


def render_shot_frames(shots, frames_dir, out_dir, mode, nap):
    """用 Pillow 把每镜渲染成一张 1080×1920 的画面。

    版式（自上而下）—— 竖屏里放横屏游戏画面，要用「上画面 / 下信息」的结构，
    否则把 16:9 的截图硬拉成 9:16 只会把游戏 UI 拉变形：
      ① 画面区（上）—— **叙事区**（stage 元素）裁剪后放大，
         观众能看清正文与选项；这正是「屏幕捕捉 → 文字」的真正输入
      ② 信息区（中）—— 出场角色 / 不可变锚点 / prompt 摘要 /
         NAP 出处 / 正史证据 / 负面词（全是真实数据，不是装饰）
      ③ 字幕区（下）—— 该镜解说词 + 情绪标记 + 音色
      ④ 标识（右上角常驻）—— AI 生成内容标识（合规强制）
    """
    from PIL import Image, ImageDraw, ImageFont

    font_path = pick_font()
    if not font_path:
        raise RuntimeError('找不到中文字体（试过 msyh.ttc / simhei / Deng / simsun）')
    F = ImageFont.truetype(font_path, 46)
    Fs = ImageFont.truetype(font_path, 32)
    Fxs = ImageFont.truetype(font_path, 25)
    Fnum = ImageFont.truetype(font_path, 88)

    os.makedirs(out_dir, exist_ok=True)
    rendered = []
    frames_meta = _load_frames_meta(frames_dir)

    for s in shots:
        fname = _pick_frame_for(s)
        src = os.path.join(frames_dir, fname)
        img = Image.open(src).convert('RGB')
        # 裁出叙事区（stage），让它在竖屏里能看清
        rect = frames_meta.get(fname, {}).get('stage_rect')
        stage = _crop_stage(img, rect)
        # contain 到满宽：保持原始比例，不裁切、不变形
        scale = W / stage.width
        vw, vh = W, max(1, int(stage.height * scale))
        view = stage.resize((vw, vh), Image.LANCZOS)
        # 太高就截掉一部分（信息区还要留位置）
        max_vh = int(H * 0.52)
        if vh > max_vh:
            view = view.crop((0, 0, vw, max_vh))
            vh = max_vh

        canvas = Image.new('RGB', (W, H), BG)
        canvas.paste(view, (0, 0))
        VIEW_H = vh

        d = ImageDraw.Draw(canvas, 'RGBA')

        # ---- ① 画面区顶部的镜号条（半透明，压在图上） ----
        d.rectangle([0, 0, W, 140], fill=(0, 0, 0, 190))
        d.text((48, 20), s['shot_id'], font=Fnum, fill=AMBER)
        d.text((285, 30), s['shot_size'], font=F, fill=INK)
        d.text((285, 88), s['cam_move'], font=Fs, fill=ICE)
        # NAP 版本靠右（顶部条内，避免与画面区右侧的 AI 标识打架）
        ver = 'NAP v%s' % nap['L0_manifest']['version']
        vw_ = d.textlength(ver, font=Fxs)
        d.text((W - vw_ - 48, 50), ver, font=Fxs, fill=INK3)

        # ---- ① 画面区底部的画面描述条 ----
        d.rectangle([0, VIEW_H - 78, W, VIEW_H], fill=(0, 0, 0, 195))
        d.text((48, VIEW_H - 66), s['visual_zh'][:30], font=Fs, fill=INK)

        # ---- ② 信息区（真实 NAP 数据，不是装饰） ----
        y = VIEW_H + 34
        # 出场角色
        if s['characters_in_frame']:
            who = '、'.join(_name_of(nap, c) for c in s['characters_in_frame'])
            d.text((48, y), '出场角色', font=Fs, fill=AMBER)
            d.text((200, y + 4), who, font=Fxs, fill=INK)
            y += 40
        # 不可变锚点（NAP 有出处的才写）
        anchors = []
        for cid in s['characters_in_frame']:
            for a in _anchors_of(s, cid):
                anchors.append('%s：%s' % (_name_of(nap, cid), a))
        if anchors:
            d.text((48, y), '不可变锚点', font=Fs, fill=AMBER)
            y += 42
            for a in anchors[:3]:
                d.text((48, y), '· ' + a, font=Fxs, fill=INK)
                y += 32
            y += 10
        # prompt 摘要（参考 / 外观锚 / 动作 三段；风格线不重复展示，因为太长）
        seg = s['prompt_segments']
        for key, label_txt in (('L-D_shot', '参考'), ('L-B_appearance', '外观锚'),
                               ('L-D_action', '动作')):
            v = (seg.get(key) or '').strip()
            if not v:
                continue
            for ln in _wrap(d, '%s：%s' % (label_txt, v), Fxs, W - 96)[:2]:
                d.text((48, y), ln, font=Fxs, fill=ICE)
                y += 30
        # 风格线标记（截断显示，完整 style_line 在 prompt 包里）
        d.text((48, y), '风格：%s' % STYLE_LINE_TAG[:46], font=Fxs, fill=INK3)
        y += 30
        # NAP 出处（可追溯性可视化 —— 这一行是本管线的核心卖点）
        eids = '、'.join(s['trace']['event_ids'][:3]) or '—'
        d.text((48, y), 'NAP 出处：%s ｜ v%s ｜ 负面词 %d 条'
               % (eids, nap['L0_manifest']['version'], len(s['negative_prompt'].split(','))),
               font=Fxs, fill=INK3)
        y += 34
        # 分层引用（哪一层约束了这个镜头）
        for lr in s['trace']['layer_refs'][:2]:
            d.text((48, y), '↳ %s' % lr, font=Fxs, fill=(90, 105, 125))
            y += 28
        # 本镜对应的正史事件原文（L-A 事实层 —— 画面为什么长这样，证据在这里）
        canon = nap['L4_chronicle']['canon_events']
        hit = [c for c in canon if c['event_id'] in s['trace']['event_ids']]
        if hit:
            y += 8
            d.text((48, y), '正史证据', font=Fs, fill=AMBER)
            y += 42
            for c in hit[:2]:
                d.text((48, y), '· ' + c['what'], font=Fxs, fill=INK)
                y += 32
            y += 6
        # 本镜的负面词（独立字段，不塞进主 prompt —— Kling 官方实践）
        negs = [n.strip() for n in s['negative_prompt'].split(',') if n.strip()]
        if negs:
            d.text((48, y), '负面词（独立字段）', font=Fs, fill=AMBER)
            y += 42
            for i in range(0, min(len(negs), 8), 2):
                row = '、'.join(negs[i:i + 2])
                d.text((48, y), '· ' + row, font=Fxs, fill=(150, 140, 165))
                y += 30

        # ---- ③ 字幕区 ----
        sub = s['tts']['text']
        box_top = int(H * 0.80)
        d.rectangle([0, box_top, W, H], fill=(0, 0, 0, 210))
        lines = _wrap(d, sub, F, W - 140)
        sy = box_top + 48
        for ln in lines[:3]:
            d.text((70, sy), ln, font=F, fill=INK)
            sy += 60
        d.text((70, H - 62), '情绪：%s / %d　｜　音色：%s　｜　BGM：%s 段'
               % (s['tts']['emotion'], s['tts']['emotion_scale'], s['tts']['voice'], s['bgm_cue']),
               font=Fxs, fill=ICE)

        # ---- ④ AI 标识（右上角常驻，合规强制） ----
        # ⚠️ 原为硬编码「AI 辅助制作 …」，不在白名单内（"AI 辅助" 单独出现即失败）。
        #    现一律取自契约权威源，本文件不存文案。
        label = compliance.badge_text()
        lw = d.textlength(label, font=Fxs)
        d.rectangle([W - lw - 56, 132, W - 24, 176], fill=(0, 0, 0, 185))
        d.text((W - lw - 42, 140), label, font=Fxs, fill=AMBER)

        out = os.path.join(out_dir, 'shot_%s.png' % s['shot_id'])
        canvas.save(out)
        rendered.append(out)
    return rendered


def _wrap(draw, text, font, maxw):
    out, cur = [], ''
    for ch in text:
        if draw.textlength(cur + ch, font=font) > maxw:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out or ['']


def _pick_frame_for(shot):
    """一个镜头用哪张真实抓帧？

    映射规则（确定性）：按镜头序号在 11 帧里轮转，
    保证画面全部来自真实截图，且镜镜不重样（除 12 > 11 时末位复用）。
    """
    files = sorted(_FRAMES_CACHE)
    return files[shot['index'] % len(files)]


def _anchors_of(shot, cid):
    return _ANCHOR_CACHE.get(cid, [])


def _name_of(nap, cid):
    return nap['L2_character'][cid]['name']


_FRAMES_CACHE = []
_ANCHOR_CACHE = {}
_FRAMES_META = {}


def _load_frames_meta(frames_dir):
    """读 frames.json 里每帧的元信息（含 stage_rect）。"""
    global _FRAMES_META
    if _FRAMES_META:
        return _FRAMES_META
    p = os.path.join(frames_dir, 'frames.json')
    if os.path.exists(p):
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            for fr in d.get('frames', []):
                _FRAMES_META[fr['file']] = fr
        except Exception:
            pass
    return _FRAMES_META


def prepare_caches(frames_dir, nap):
    global _FRAMES_CACHE
    _FRAMES_CACHE = [f for f in os.listdir(frames_dir) if f.endswith('.png')]
    _FRAMES_CACHE.sort()
    for cid, ch in nap['L2_character'].items():
        _ANCHOR_CACHE[cid] = [a['text'] for a in
                              __import__('promptpack').VISUAL_ANCHORS.get(cid, [])]


# ---------------------------------------------------------------- 音轨

def synth_tts(shots, tts_provider, work_dir, mode):
    """逐镜合成配音，返回 [(mp3_path, duration_sec)]。

    fixture 用 edge-tts（真实合成），live 用豆包 TTS。
    """
    import asyncio
    os.makedirs(work_dir, exist_ok=True)
    out = []
    for s in shots:
        path = os.path.join(work_dir, 'vo_%s.mp3' % s['shot_id'])
        if mode == 'live':
            tts_provider.synthesize(s['tts']['text'], emotion=s['tts']['emotion'],
                                    emotion_scale=s['tts']['emotion_scale'], out_path=path)
        else:
            tts_provider.synthesize(s['tts']['text'], out_path=path)
        out.append((path, _probe_duration(path)))
    return out


def _probe_duration(path):
    """用 ffprobe 拿时长。imageio-ffmpeg 只带 ffmpeg，所以用 ffmpeg 自己读。"""
    exe = find_ffmpeg()
    rc, out = run_cmd([exe, '-i', path, '-f', 'null', '-'], timeout=60)
    m = re.search(r'time=(\d+):(\d+):(\d+\.\d+)', out)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 0.0


def build_bgm_bed(work_dir, duration, mode):
    """占位 BGM 床。

    fixture：ffmpeg 合成的低频环境床（噪声 + 低通 + 轻混响感），
             **明确标注为程序合成占位音床，不是 AI 音乐模型输出**。
    live：本次不接音乐模型 → 同样退到占位床，但在报告里写明「BGM prompt 已随包交付，
          未在 live 模式调用音乐模型」。
    """
    exe = find_ffmpeg()
    path = os.path.join(work_dir, 'bgm_bed.wav')
    # 低频风声感：白噪 → 低通 220Hz → 极轻颤动
    cmd = [
        exe, '-y', '-f', 'lavfi',
        '-i', 'anoisesrc=color=brown:amplitude=0.16:sample_rate=44100:d=%.2f' % duration,
        '-af', 'lowpass=f=260,highpass=f=45,volume=0.55,afade=t=in:d=2,afade=t=out:st=%.2f:d=3' % max(0, duration - 3),
        '-ar', '44100', '-ac', '1', path,
    ]
    rc, out = run_cmd(cmd, timeout=300)
    if rc != 0:
        raise RuntimeError('BGM 床生成失败：\n' + out[-800:])
    return path


# ---------------------------------------------------------------- 主合成

def compose(shots, rendered, vo_list, bgm_path, out_mp4, srt_path, work_dir, mode, nap,
            label_audio=None, label_dur=1.5):
    """把帧图 + 配音 + BGM 合成 MP4。

    做法：
      1. 每张帧图按该镜时长生成一段视频（-loop 1 -t dur）
      2. 用 concat demuxer 拼成一条
      3. 配音按镜次拼成一条（各段之间留静音补齐到目标时长）
      4. BGM 与配音混合，音量按 audio-lead §4.2：人声 0dB，BGM -22dB
      5. 音轨起始注入 AI 标识语音提示（1.5s，合规强制）
      6. 挂 .srt 软字幕轨 + 写 8 个 AIGC_* 元数据（合规强制）

    ⚠️ 两个实测踩过的坑：
      - `amix` 必须加 `normalize=0`，否则重新归一会把 LRA 压平
      - `-movflags use_metadata_tags` 不可省，否则 MP4 丢弃自定义元数据
    """
    exe = find_ffmpeg()
    os.makedirs(work_dir, exist_ok=True)

    # ---- 1. 每镜一段视频 ----
    seg_files = []
    for s, png in zip(shots, rendered):
        seg = os.path.join(work_dir, 'seg_%s.mp4' % s['shot_id'])
        dur = s['duration_sec']
        cmd = [exe, '-y', '-loop', '1', '-framerate', str(FPS), '-i', png,
               '-t', '%.3f' % dur,
               '-vf', 'scale=%d:%d:force_original_aspect_ratio=decrease,'
                      'pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=0x0e1116,format=yuv420p' % (W, H, W, H),
               '-r', str(FPS), '-c:v', 'libx264', '-preset', 'medium', '-crf', '20',
               '-pix_fmt', 'yuv420p', seg]
        rc, out = run_cmd(cmd, timeout=300)
        if rc != 0:
            raise RuntimeError('分段视频生成失败 %s：\n%s' % (s['shot_id'], out[-600:]))
        seg_files.append(seg)

    # ---- 2. concat ----
    lst = os.path.join(work_dir, 'concat.txt')
    with open(lst, 'w', encoding='utf-8') as f:
        for p in seg_files:
            f.write("file '%s'\n" % p.replace('\\', '/').replace("'", r"'\''"))
    vconcat = os.path.join(work_dir, 'video_concat.mp4')
    rc, out = run_cmd([exe, '-y', '-f', 'concat', '-safe', '0', '-i', lst,
                       '-c', 'copy', vconcat], timeout=300)
    if rc != 0:
        raise RuntimeError('视频拼接失败：\n' + out[-600:])

    # ---- 3. 配音拼接（各段之间补静音到目标时长）----
    vo_parts = []
    for i, (mp3, dur) in enumerate(vo_list):
        want = shots[i]['duration_sec']
        part = os.path.join(work_dir, 'vopart_%02d.mp3' % i)
        # 不足则补静音，超出则截断
        cmd = [exe, '-y', '-i', mp3,
               '-af', ('apad=whole_dur=%.3f,atrim=0:%.3f' % (want, want)),
               '-t', '%.3f' % want, part]
        rc, out = run_cmd(cmd, timeout=180)
        if rc != 0:
            raise RuntimeError('配音对齐失败：\n' + out[-400:])
        vo_parts.append(part)
    volst = os.path.join(work_dir, 'vo_concat.txt')
    with open(volst, 'w', encoding='utf-8') as f:
        for p in vo_parts:
            f.write("file '%s'\n" % p.replace('\\', '/'))
    vo_all = os.path.join(work_dir, 'vo_all.mp3')
    rc, out = run_cmd([exe, '-y', '-f', 'concat', '-safe', '0', '-i', volst,
                       '-c', 'copy', vo_all], timeout=300)
    if rc != 0:
        raise RuntimeError('配音拼接失败：\n' + out[-400:])

    # ---- 4. 混音 + 标识语音提示 + 挂软字幕轨 + 写元数据 + 编码 ----
    total = sum(s['duration_sec'] for s in shots)
    # 输入索引【固定】，不随条件漂移 —— 旧版把 srt 当 [3:a] 取音频流、
    # 字幕却 -map 4:s:0，两个都指向错文件。实测修正后的映射：
    #   0=vconcat(视频) 1=vo_all(配音) 2=bgm(音床) 3=srt(字幕) 4=label_audio(提示音)
    inputs = ['-i', vconcat, '-i', vo_all, '-i', bgm_path, '-i', srt_path]
    has_label = bool(label_audio and os.path.exists(label_audio))
    if has_label:
        inputs += ['-i', label_audio]
    # 人声 0dB，BGM -22dB（audio-lead §4.2 电平关系）
    head = ('[1:a]volume=1.0[vo];[2:a]volume=0.079[bg];'
            '[vo][bg]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0[mix];')
    if has_label:
        # 提示音接 input 4；amix 从 0 起算天然对齐音轨起点。
        # normalize=0 不可省：否则重新归一会把 LRA 压平（audio-lead 实测坑）。
        af = (head + '[4:a]aresample=44100,'
              'aformat=sample_fmts=fltp:channel_layouts=mono[ap];'
              '[mix][ap]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0[a]')
    else:
        # 没有提示音时仍能出片，但 verify_label_audio() 会把合规判为未闭合
        af = head + '[mix]anull[a]'
    cmd = [exe, '-y'] + inputs + [
        '-filter_complex', af,
        '-map', '0:v', '-map', '[a]', '-map', '3:s:0',
        '-t', '%.3f' % total,
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '20',
        '-profile:v', 'high', '-level', '4.0', '-pix_fmt', 'yuv420p', '-r', '30',
        '-c:a', 'aac', '-b:a', '128k', '-ar', '44100', '-ac', '2',
        # 软字幕轨：字幕已由 Pillow 烧进画面（msyh.ttc，中文字形正确），
        # 这里再挂一份 mov_text，供平台侧做字幕开关/翻译。
        # 注意：不用 ffmpeg 的 subtitles 滤镜 —— 路径含中文会让它解析失败。
        '-c:s', 'mov_text',
        '-metadata:s:s:0', 'language=chi',
    ]
    # AIGC_* 元数据（8 个）+ use_metadata_tags（不可省，否则全丢）
    for k, v in aigc_metadata().items():
        if v:
            cmd += ['-metadata', '%s=%s' % (k, v)]
    cmd += ['-movflags', '+faststart+use_metadata_tags', out_mp4]
    rc, out = run_cmd(cmd, timeout=900)
    if rc != 0:
        raise RuntimeError('最终合成失败：\n' + out[-1500:])

    # 落盘合成清单：verify_label_audio() 靠它做「提示音是否真的混进最终音轨」的对照实验
    with open(os.path.join(work_dir, 'compose_manifest.json'), 'w', encoding='utf-8') as f:
        json.dump({
            'has_label': has_label,
            'label_audio': label_audio if has_label else None,
            'label_dur': label_dur,
            'label_input_index': 4 if has_label else None,
            'vo_all': vo_all, 'bgm': bgm_path, 'vconcat': vconcat, 'srt': srt_path,
            'af': af, 'inputs': inputs,
        }, f, ensure_ascii=False, indent=2)
    return out_mp4


def _write_ass(path, shots):
    """生成 ASS 字幕（libass 渲染，中文字体指定微软雅黑）。"""
    def ts(sec):
        h = int(sec // 3600); m = int((sec % 3600) // 60); s = sec % 60
        return '%d:%02d:%05.2f' % (h, m, s)
    head = (
        '[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n'
        'WrapStyle: 0\nScaledBorderAndShadow: yes\n\n'
        '[V4+ Styles]\n'
        'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, '
        'BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, '
        'BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n'
        'Style: D,Microsoft YaHei,52,&H00FFFFFF,&H00FFFFFF,&H00202020,&H90000000,'
        '0,0,0,0,100,100,0,0,1,3,1,2,60,60,220,1\n\n'
        '[Events]\n'
        'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n')
    lines = [head]
    for s in shots:
        txt = s['tts']['text'].replace('\n', '\\N')
        lines.append('Dialogue: 0,%s,%s,D,,0,0,0,,%s\n' % (ts(s['time_in']), ts(s['time_out']), txt))
    with open(path, 'w', encoding='utf-8') as f:
        f.write(''.join(lines))
    return path


def synth_label_audio(tts_provider, work_dir, mode):
    """合成 AI 标识的语音提示音（音轨起始 1.5s，合规强制）。

    文案与音色规则全部来自契约权威源（compliance 模块）：
      文案 = L0_ai_label_canonical.explicit.layer2_audio_prompt.text
      音色 = 角色自己的 synthetic 音色（不得用平台默认音色）
    """
    os.makedirs(work_dir, exist_ok=True)
    path = os.path.join(work_dir, 'ai_label_prompt.mp3')
    text = compliance.audio_prompt()
    if mode == 'live':
        tts_provider.synthesize(text, out_path=path)
    else:
        # fixture：用角色音色（韩七的 synthetic 音色，与 audio-lead 实测一致）
        tts_provider.synthesize(text, out_path=path)
    return path


# ---------------------------------------------------------------- 提示音合规核验

def verify_label_audio(mp4, work_dir, out_json):
    """核验【音轨起始的 AI 标识语音提示真的混进了最终音轨】。

    只看字幕、元数据或代码都不算数：字幕可以后挂，元数据可以写上去，
    只有音轨本身有这段语音才算合规闭合。这里做一个可复现的能量对照实验：

      A = 成片前 label_dur 秒的 mean_volume（含提示音）
      B = 同一份 VO+BGM（不含提示音）前 label_dur 秒的 mean_volume
      A - B 显著 > 0 且 B 非静音 ⇒ 提示音确实叠加在最终音轨上

    所有数值来自 ffmpeg volumedetect 实测，落盘 data/audio_label_check.json。
    """
    exe = find_ffmpeg()
    mf = os.path.join(work_dir, 'compose_manifest.json')
    result = {'checked': True, 'mixed_in': False, 'reason': ''}

    def done():
        with open(out_json, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        return result

    if not os.path.exists(mf):
        result['reason'] = '缺 compose_manifest.json，无法核验'
        return done()
    with open(mf, encoding='utf-8') as f:
        man = json.load(f)
    result.update({
        'has_label': man['has_label'],
        'label_audio': man['label_audio'],
        'label_dur': man['label_dur'],
        'label_input_index': man['label_input_index'],
    })
    if not man['has_label'] or not man['label_audio']:
        result['reason'] = 'compose 未收到 label_audio —— 提示音未混入（R7 违规）'
        return done()
    dur = float(man['label_dur'])

    def mean_volume(args):
        rc, out = run_cmd([exe, '-hide_banner', '-nostats'] + args +
                          ['-af', 'volumedetect', '-f', 'null', '-'], timeout=120)
        m = re.search(r'mean_volume:\s*(-?[\d.]+) dB', out)
        return float(m.group(1)) if m else None

    # A：成片前 dur 秒（含提示音）
    va = mean_volume(['-i', mp4, '-t', '%.3f' % dur, '-vn'])
    # B：不含提示音的 VO+BGM 参考轨（与 compose 用同一份源文件、同一电平关系）
    ref = os.path.join(work_dir, 'mix_no_label.wav')
    rc, out = run_cmd([exe, '-y', '-i', man['vo_all'], '-i', man['bgm'],
                       '-filter_complex',
                       '[0:a]volume=1.0[vo];[1:a]volume=0.079[bg];'
                       '[vo][bg]amix=inputs=2:duration=longest:'
                       'dropout_transition=0:normalize=0[ref]',
                       '-map', '[ref]', '-t', '%.3f' % (dur + 0.5),
                       '-c:a', 'pcm_s16le', ref], timeout=180)
    if rc != 0 or not os.path.exists(ref):
        result['reason'] = '参考轨合成失败：' + out[-300:]
        return done()
    vb = mean_volume(['-i', ref, '-t', '%.3f' % dur])
    delta = round(va - vb, 2) if (va is not None and vb is not None) else None
    result.update({
        'mean_volume_with_label_db': va,
        'mean_volume_without_label_db': vb,
        'delta_db': delta,
        'threshold_db': 1.5,
    })
    if va is None or vb is None:
        result['reason'] = 'volumedetect 未取到 mean_volume'
    elif delta > 1.5 and vb > -91:
        result['mixed_in'] = True
        result['reason'] = ('成片前 %.2fs 比不含提示音的参考轨响 %.2f dB，'
                            '提示音已叠加进最终音轨' % (dur, delta))
    else:
        result['reason'] = '能量差不足（%s dB），无法证明提示音混入' % delta
    return done()


# ---------------------------------------------------------------- 产物核验

def verify_mp4(path, expect_sec):
    """核验产物确实是可播放的视频，而不是一个空文件。

    检查五件事：
      ① 文件非空
      ② ffmpeg 能解出视频流与音频流
      ③ 时长符合预期
      ④ 能解码出像素（真视频，不是空壳）
      ⑤ **AIGC_* 元数据真的写进去了**（不写 use_metadata_tags 会被容器丢弃）
    """
    exe = find_ffmpeg()
    size = os.path.getsize(path)
    if size < 1024:
        raise RuntimeError('产物只有 %d 字节，不是有效视频' % size)
    rc, out = run_cmd([exe, '-i', path], timeout=60)
    has_v = 'Video:' in out
    has_a = 'Audio:' in out
    dur = 0.0
    m = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', out)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    # 解一帧试试 —— 能解码出像素才算真视频
    frame_png = path + '.probe.png'
    rc2, out2 = run_cmd([exe, '-y', '-i', path, '-frames:v', '1', frame_png], timeout=120)
    decoded = rc2 == 0 and os.path.exists(frame_png) and os.path.getsize(frame_png) > 1000
    if os.path.exists(frame_png):
        os.remove(frame_png)
    # AIGC_* 元数据核验
    rc3, out3 = run_cmd([exe, '-i', path, '-f', 'null', '-'], timeout=60)
    aigc = sorted(set(re.findall(r'AIGC_[A-Z_]+', out3)))
    return {
        'path': path, 'bytes': size, 'has_video_stream': has_v, 'has_audio_stream': has_a,
        'duration_sec': round(dur, 3), 'expected_sec': expect_sec,
        'duration_ok': abs(dur - expect_sec) < 1.5,
        'frame_decoded': decoded,
        'aigc_metadata_fields': aigc,
        'aigc_metadata_count': len(aigc),
        'aigc_metadata_ok': len(aigc) >= 8,
        'ffmpeg': ffmpeg_version(exe),
    }
