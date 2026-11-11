# audio_probe —— 声音层实测产物（2026-11-09）

**这些是工程验证样本，不是成片。** 背景视频是 `color` 纯色占位，BGM/音效是 ffmpeg
`anoisesrc`/`sine` 合成的占位信号，**不是真实音乐或音效素材**。

## ✅ `FINAL_LABELED.mp4` —— **已合规成片，可作参照物**

`FINAL.mp4` 是**无标识**的工程验证样本（无 `AIGC_*` 元数据、无音轨提示、无画面角标），
**因为它是音频工程验证样本，不是成片。**（合规官 §4.1 检查表以"成片含标识"为基准，
若有人拿无标识样本当"已合规成片"参照会得出错误结论 —— 这是协作约定第 5 条的镜像要求。）

**第⑩步「AI 标识注入」已按 compliance-officer 的三条规格真实跑通，产出 `FINAL_LABELED.mp4`：**

| 规格 | 要求 | 实测 |
|---|---|---|
| ① 音色 | 必须用**角色自己的 synthetic 音色**（不得用平台默认音色） | ✅ `zh-CN-YunxiNeural`（韩七），引入的是我们自己审计过的 `voice_id` |
| ② 真值源 | 提示句必须进 `L1_facts.allowed_dialogue[]`（带 eid） | ✅ 已写入契约 `demo#SYS01`（`who="system_prompt"`，独立 eid 便于与角色台词区分） |
| ③ 元数据 | 必须带 7 个 `AIGC_*` 字段 | ✅ **8 个**（多一个 `AIGC_LABEL_SOURCE` 指向权威源路径） |

**文案不是硬编码 —— 全部从契约权威源按真实路径取值**（避免第三份副本）：
```
角标 = L0_ai_label_canonical.explicit.layer1_corner_badge.text   = "本视频由 AI 生成"   (min_dwell_sec=3)
音轨 = L0_ai_label_canonical.explicit.layer2_audio_prompt.text   = "本视频配音由 AI 合成" (min_dwell_sec=1.5)
```
⚠️ **权威源顶层键是 `L0_ai_label_canonical`，不是 `L0`** —— 写 `L0.ai_label.*` 会**静默失效**
（路径取空但不报错，直到成片被判"未标注"才暴露）。契约已自带 `_meta.self_check.path_resolvability`
与 `_canonical_path.resolvable_paths`（7 条），`demo/check_wording.py` 的 Layer 1b 会逐条校验。

**成片实测**：
| 项 | 实测值 |
|---|---|
| 音轨提示 | **3.19s** 语音提示（≥ `min_dwell_sec` 1.5s），用角色 synthetic 音色，注入在音轨 0s 处 |
| 元数据 | **8 个 `AIGC_*` 字段全部写入成功**（ffprobe 可读） |
| 响度 | **I=-14.0 LUFS / LRA=3.9 / TP=-1.0**（注入后仍合规，29.52s 时长不变，视频流 `-c:v copy` 未重编码） |
| 大小 | 741,899 B |

**⚠️ 关键实现坑（pipeline-engineer 必读）**：
**MP4 容器默认丢弃自定义元数据** —— 只写 `-metadata` 而不加 `-movflags use_metadata_tags`
会得到 **0 个 AIGC_* 字段**（注入"看起来成功"但元数据全丢）。正确写法见下。

```bash
# ① 合成提示音（角色 synthetic 音色）
python -c "import asyncio,edge_tts; asyncio.run(edge_tts.Communicate('本视频配音由 AI 合成', voice='zh-CN-YunxiNeural').save('ai_prompt.mp3'))"
# ② 注入音轨起始（覆盖式，不改时间码 → 字幕不用重对）
ffmpeg -i GOLDEN_FINAL.wav -i ai_prompt.mp3 \
  -filter_complex "[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=mono,adelay=0|0[ap];[0:a][ap]amix=inputs=2:normalize=0[mx]" \
  -map "[mx]" -ar 48000 -ac 1 -c:a pcm_s16le mix_labeled.wav
# ③ 写元数据 + 封装（-movflags use_metadata_tags 不可省）
ffmpeg -i FINAL.mp4 -i mix_labeled.wav \
  -metadata "AIGC_CONTENT_TYPE=AI 生成合成内容" -metadata "AIGC_LABEL_EXPLICIT=本视频由 AI 生成" ... \
  -movflags use_metadata_tags -c:v copy -c:a aac -b:a 192k \
  -map 0:v:0 -map 1:a:0 -shortest FINAL_LABELED.mp4
```
⚠️ `amix` **必须加 `normalize=0`**，否则会重新归一、把已做好的 LRA 压平（同 §0.6 的坑）。

**⚠️ 仍缺的一层**：本样本的**画面角标未做**（视频是 `color` 纯色占位，没有角标图层）。
合规三层里的"常驻角标"属 visual-director 的渲染层，**本样本不具备**。
**⇒ 本样本覆盖合规三层里的两层**（音轨语音提示 + 元数据 7 字段 + 发布清单），第三层不在本样本内。

## 关键文件

| 文件 | 说明 |
|---|---|
| `FINAL.mp4` | 端到端闭环产物（**无标识**）：1080×1920 / **25fps** / H.264 / AAC 192kbps / 29.52s。复测 **I=-14.10 LRA=3.90 TP=-1.00** |
| **`FINAL_LABELED.mp4`** | **已合规成片**（音轨 3.19s 语音提示 + 8 个 `AIGC_*` 元数据）：I=-14.0 / LRA=3.9 / TP=-1.0，29.52s，741,899 B。**可作参照物**（画面角标层仍缺） |
| `ai_prompt.mp3` | 标识语音提示音（3.19s，角色 synthetic 音色 `zh-CN-YunxiNeural`） |
| `GOLDEN_FINAL.wav` | 黄金配方输出：**I=-14.00 LRA=4.00 TP=-1.10**（三项达标） |
| `mix_pre.wav` | 混音总线（ducking 后、归一前）：I=-22.30 LRA=6.70 TP=-2.20 |
| `voice_60s.wav` | 11 意群拼接 + 停顿排布的人声轨：29.50s，I=-22.60 LRA=6.70 TP=-2.20 |
| `vo.srt` | 11 条字幕（时间码递增无重叠，每条 ≥1.2s） |
| `golden_recipe.json` | 三段式响度配方（参数由实测反推） |
| `seg/*.mp3` | 11 个意群的原始 TTS 输出（对应 §0.3 表格） |
| `probe_*.mp3` | 单段 TTS 输出（男声/女声对照） |
| `A_整段.mp3` | 整段一次合成的对照样本（LRA=5.90） |
| `B_g*.mp3` | 5 段意群对照样本 |
| `C_nobreak.mp3` / `C_ssml_raw.mp3` | **SSML 无效的证据**（5.54s vs 9.77s，差值是"念标签"的长度） |
| `D_rate_m20/base/p20.mp3` | **rate 生效的证据**（9.34s / 7.49s / 6.24s） |
| `ambience.wav` / `bgm_A.wav` / `sfx_axe.wav` | **ffmpeg 合成的占位素材**，非真实录音 |

## 环境

- ffmpeg：`C:/Users/admin/miniconda3/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe`
- TTS：`edge-tts 7.3.1`
  - ✅ **可用源**：`C:/Users/admin/miniconda3/python.exe -m pip install edge-tts -i https://pypi.org/simple`
  - ❌ **不可用**：清华镜像 `https://pypi.tuna.tsinghua.edu.cn/simple`（实测 **HTTP 403 Forbidden**）
  - ⚠️ 装到 `C:/Users/admin/miniconda3/python.exe`（3.13.13）下，**不要用 PATH 里的 WorkBuddy 内置 python**（3.13.12，无 imageio_ffmpeg）
- 无任何 API key；`pyttsx3`/`TTS`/`kokoro` 等均未安装

