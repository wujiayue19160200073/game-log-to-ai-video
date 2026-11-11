import re, os
os.chdir(r"D:\MakeMoney\游戏-日志-ai视频-工作流\V7_内容生产智囊团队_2026-11-09")
p = '04_声音与音乐层.md'
t = open(p, encoding='utf-8').read()

R = [
# ===== ① 音轨提示 3 秒 → 1.5 秒（两处：§3.5 表 + §4.4 处理链）=====
("| **显式·音频** | 音轨**前 3 秒**插入语音提示\"本内容由 AI 生成\" | **不能塞在开头音乐底下，必须听得见**（R7 原文） |",
 "| **显式·音频** | 音轨**起始 1.5 秒**插入语音提示\"本内容由 AI 生成\" | **不能塞在开头音乐底下，必须听得见**（R7 原文）。**法条对语音提示无时长下限**（§4.6） |"),

("⑩ AI标识注入    ffmpeg + 元数据         音轨前3秒语音提示\"本内容由 AI 生成\" + 写 AIGC_* 元数据 (§3.5/R7)",
 "⑩ AI标识注入    ffmpeg + 元数据         音轨起始1.5s语音提示\"本内容由 AI 生成\" + 写 AIGC_* 元数据 (§3.5/R7)"),

# ===== ② explicit_label → explicit_label_ref（引用不复制）=====
('    "explicit_label": "$ref:L0.ai_label.explicit",   // ★ 引用不复制（见 F.4）',
 '    "explicit_label_ref": "L0.ai_label.explicit.layer2_audio_prompt.text",   // ★ 引用不复制（见 F.4）'),

("| `voice.ai_disclosure.explicit_label` | **引用 `L0.ai_label.explicit`，不复制字符串** | 否则合规官改文案时 voice 这份不会跟着改 → 两处漂 |",
 "| `voice.ai_disclosure.explicit_label_ref` | **引用 `L0.ai_label.explicit.layer2_audio_prompt.text`，不复制字符串** | 否则合规官改文案时 voice 这份不会跟着改 → 三处漂。**且两处语义不同**：`by_product.video`=\"本视频由 AI 生成\"（说产物）vs `layer2_audio_prompt`=\"本视频配音由 AI 合成\"（说音轨）——硬合并会写出\"本视频配音由 AI 生成\"这种语义错误的话 |"),

("| `voice.disclosure_complete` | `explicit_label` 可解析 且 `implicit_label == \"injected\"` | 100% 通过；**缺任一项 = 不得发布** | 《标识办法》 |",
 "| `voice.disclosure_complete` | `explicit_label_ref` 可解析 且 `implicit_label == \"injected\"` | 100% 通过；**缺任一项 = 不得发布** | 《标识办法》 |"),

("（§3.4.4 F.1）：`timbre`/`rate` 留 voice、`persona.voice_style` 新增、`catchphrase` 移至 `L1_facts.allowed_dialogue[]`、`explicit_label` 引用 `L0.ai_label.explicit` 不复制 |",
 "（§3.4.4 F.1）：`timbre`/`rate` 留 voice、`persona.voice_style` 新增、`catchphrase` 移至 `L1_facts.allowed_dialogue[]`、`explicit_label_ref` 引用 `L0.ai_label.explicit` 不复制 |"),

# ===== ⑦ 国标措辞核实：最短边（不是宽度）+ 横屏换算 =====
("| **国标（合规底线）** | 《网络安全技术 人工智能生成合成内容标识方法》（强制性国标） | 视频显式文字提示**高度 ≥ 画面最短边 5%**、**持续 ≥2 秒**，且**开头 3 秒内**出现 | **画面角标** |",
 "| **国标（合规底线）** | 《网络安全技术 人工智能生成合成内容标识方法》**GB 45438-2025**（强制性国标，2025-09-01 施行）§5.4 | 视频显式文字提示**高度 ≥ 画面最短边长度 5%**、**持续 ≥2 秒**；**标识应位于视频起始画面**，也可在末尾和中间适当位置出现，**应位于视频画面的边或角** | **画面角标** |"),

("| **画面** | **常驻角标**（开头 3 秒内出现、全片常驻、字号 ≥ 画面宽度 5%） | 由 visual-director 做角标层；**不是独立片头段** |",
 "| **画面** | **常驻角标**（开头 3 秒内出现、全片常驻、字号 ≥ **画面最短边长度** 5%） | 由 visual-director 做角标层；**不是独立片头段** |"),
]

for a, b in R:
    if a not in t:
        print('MISS:', a[:70].replace('\n', '|')); continue
    t = t.replace(a, b)

# ===== ⑦ 补：横屏 16:9 的字号换算（长版是横屏，这个问题很实际）=====
anchor = "**⇒ 最终落地方案（不需要独立标识片段）**："
i = t.index(anchor)
new = """**⚠️ 国标措辞已核实（team-lead 点名要求）**：原文是「**画面最短边长度**的 5%」，**不是"画面宽度"** —— 我原稿写错了，已改。多方独立来源（湖州日报引 GB 45438-2025、国家科技创新中心、佛山市消委会）措辞一致。

**⇒ 这个差别对长版是实质性的**（长版是 16:9 横屏 1920×1080）：

| 画幅 | 画面最短边 | 角标字号下限 | 若误按"宽度"算 | 差 |
|---|---|---|---|---|
| 竖屏 1080×1920（短版） | 1080 | **54 px** | 54 px | 0（两值同） |
| **横屏 1920×1080（长版）** | 1080 | **54 px** | 96 px | **1.8 倍** |

**⇒ 长版横屏的角标字号下限是 54px，不是 96px** —— 按"宽度"算会做出一块过大、压画面的角标。**这条直接省了长版的画面空间。**

"""
t = t[:i] + new + t[i:]

open(p, 'w', encoding='utf-8').write(t)
zh = len(re.findall(r'[\u4e00-\u9fff]', t)); en = len(re.findall(r'[A-Za-z]+', t))
print('① ② ⑦ 已修')
print('zh=', zh, 'en=', en, 'sum=', zh + en)
