import os, re
D = r"D:\MakeMoney\游戏-日志-ai视频-工作流\V7_内容生产智囊团队_2026-11-09"
os.chdir(D)

# ══════════ 1) README：补"带标识样本" ══════════
rp = os.path.join(D, "demo", "audio_probe", "README.md")
t = open(rp, encoding="utf-8").read()

old = """## ⚠️ 本样本不含标识注入，因非成片

**本样本不含任何 AI 标识注入**：无 `AIGC_*` 元数据、无音轨语音提示、无画面角标。
**因为它是音频工程验证样本，不是成片。** 正式产物的标识注入由渲染层统一执行
（合规官 §4.1 三层：常驻角标贯穿所有 AI 画面段落 + 音轨起始 1.5s 语音提示 + 元数据 7 字段）。

**为什么要写这一句**：合规官的 §4.1 检查表以"成片含标识"为基准；如果有人拿这个样本当
"已合规成片"的参照，会得出错误结论。**这是协作约定第 5 条"不许把占位物伪装成 AI 生成物"
的镜像要求：也不许把未标注的占位物当成合规成片。**"""

new = """## ✅ `FINAL_LABELED.mp4` —— 含标识注入的样本（可直接作为合规参照）

`FINAL.mp4` 是**无标识**的工程验证样本（无 `AIGC_*` 元数据、无音轨提示、无画面角标），
**因为它是音频工程验证样本，不是成片。**（合规官 §4.1 检查表以"成片含标识"为基准，
若有人拿无标识样本当"已合规成片"参照会得出错误结论 —— 这是协作约定第 5 条的镜像要求。）

**但第⑩步「AI 标识注入」已单独真实跑通，产出 `FINAL_LABELED.mp4`：**

| 项 | 实测值 |
|---|---|
| 音轨提示 | **2.88s** 语音提示"本内容由 AI 生成"，用**角色自己的 synthetic 音色**（`zh-CN-YunxiNeural`）念，注入在音轨 0s 处 |
| 元数据 | **8 个 `AIGC_*` 字段全部写入成功**（见下） |
| 响度 | **I=-14.0 LUFS / LRA=3.9 / TP=-0.6 dBFS**（注入后仍合规，时长 29.52s 不变） |
| 视频流 | `-c:v copy`（未重编码，14 kb/s 保持原画质） |
| 大小 | 739,935 B |

已写入的 8 个字段（ffprobe 可读）：
```
AIGC_CONTENT_TYPE / AIGC_GENERATOR / AIGC_LABEL_EXPLICIT / AIGC_LABEL_AUDIO
AIGC_LABEL_SOURCE / AIGC_DISCLOSURE_COMPLETE / AIGC_PLATFORM_DECLARATION / AIGC_CONTENT_ID
```

**⚠️ 关键实现坑（pipeline-engineer 必读）**：
**MP4 容器默认丢弃自定义元数据** —— 只写 `-metadata` 而不加 `-movflags use_metadata_tags`
会得到 **0 个 AIGC_* 字段**（我第一次就踩了，注入"成功"但元数据全丢）。
正确写法：
```bash
ffmpeg -i FINAL.mp4 -i mix_labeled.wav \\
  -metadata "AIGC_CONTENT_TYPE=..." -metadata "AIGC_LABEL_EXPLICIT=本视频由 AI 生成" ... \\
  -movflags use_metadata_tags \\
  -c:v copy -c:a aac -b:a 192k -map 0:v:0 -map 1:a:0 -shortest FINAL_LABELED.mp4
```

**提示音注入（覆盖式，不改时间码 → 字幕不用重对）**：
```bash
ffmpeg -i GOLDEN_FINAL.wav -i ai_prompt.mp3 \\
  -filter_complex "[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=mono,adelay=0|0[ap];[0:a][ap]amix=inputs=2:normalize=0[mx]" \\
  -map "[mx]" -ar 48000 -ac 1 -c:a pcm_s16le mix_labeled.wav
```
⚠️ `amix` **必须加 `normalize=0`**，否则会重新归一、把已做好的 LRA 压平（同 §0.6 的坑）。

**仍缺的一层**：本样本的**画面角标未做**（视频是 `color` 纯色占位，没有角标图层）。
合规三层里的"常驻角标"属 visual-director 的渲染层，**本样本不具备**。"""

assert old in t
t = t.replace(old, new)

t = t.replace(
    "| `FINAL.mp4` | 端到端闭环产物：1080×1920 / **25fps** / H.264 / AAC 192kbps / 29.52s。复测 **I=-14.10 LRA=3.90 TP=-1.00** |",
    "| `FINAL.mp4` | 端到端闭环产物（**无标识**）：1080×1920 / **25fps** / H.264 / AAC 192kbps / 29.52s。复测 **I=-14.10 LRA=3.90 TP=-1.00** |\n"
    "| **`FINAL_LABELED.mp4`** | **含标识注入**（音轨 2.88s 语音提示 + 8 个 `AIGC_*` 元数据）：I=-14.0 / LRA=3.9 / TP=-0.6，29.52s，739,935 B。**可作合规参照**（画面角标层仍缺） |\n"
    "| `ai_prompt.mp3` | 标识语音提示音（2.88s，角色 synthetic 音色） |")

open(rp, "w", encoding="utf-8").write(t)
print("README 已更新")

# ══════════ 2) 主文档 §4.4 处理链第⑩步：补实测参数 ══════════
p = "04_声音与音乐层.md"
t = open(p, encoding="utf-8").read()

old2 = "⑩ AI标识注入    ffmpeg + 元数据         音轨起始1.5s语音提示\"本内容由 AI 生成\" + 写 AIGC_* 元数据 (§3.5/R7)"
new2 = """⑩ AI标识注入    ffmpeg + 元数据         音轨起始1.5s语音提示"本内容由 AI 生成" + 写 AIGC_* 元数据 (§3.5/R7)
                                          ★已跑通：ai_prompt.mp3(2.88s, 角色synthetic音色) → adelay+amix(normalize=0)
                                            → mix_labeled.wav → -movflags use_metadata_tags 写入 8 字段
                                            → FINAL_LABELED.mp4 (I=-14.0 LRA=3.9 TP=-0.6, 29.52s)
                                          ⚠️ MP4 默认丢弃自定义元数据，不加 use_metadata_tags 会得到 0 个字段"""
assert old2 in t
t = t.replace(old2, new2)

# §0.5 产物表补带标识样本
old3 = "| `FINAL.mp4` | **738,936 B** | 1080×1920 / H.264 / AAC 192kbps / **29.52s**；**复测 I=-14.10 LRA=3.90 TP=-1.00** ✅ |"
new3 = """| `FINAL.mp4` | **738,936 B** | 1080×1920 / H.264 / AAC 192kbps / **29.52s**；**复测 I=-14.10 LRA=3.90 TP=-1.00** ✅ |
| **`FINAL_LABELED.mp4`** | **739,935 B** | **含标识注入**：音轨 2.88s 语音提示（角色 synthetic 音色）+ 8 个 `AIGC_*` 元数据；**I=-14.0 LRA=3.9 TP=-0.6**，29.52s ✅ |
| `ai_prompt.mp3` | 17,280 B | 标识语音提示音，2.88s |"""
assert old3 in t
t = t.replace(old3, new3)

open(p, "w", encoding="utf-8").write(t)
print("主文档已更新")

zh = len(re.findall(r'[\u4e00-\u9fff]', t)); en = len(re.findall(r'[A-Za-z]+', t))
print("zh=", zh, "en=", en, "sum=", zh + en)
