import re, os, json
os.chdir(r"D:\MakeMoney\游戏-日志-ai视频-工作流\V7_内容生产智囊团队_2026-11-09")
p = '04_声音与音乐层.md'
t = open(p, encoding='utf-8').read()

# ══════════ 1) 我的文档里的 L0 路径：统一为 L0_ai_label_canonical.* ══════════
# 找出所有 L0.ai_label 引用并逐个改
before = len(re.findall(r'L0\.ai_label', t))
t = re.sub(r'L0\.ai_label\.explicit\.layer2_audio_prompt\.text',
           'L0_ai_label_canonical.explicit.layer2_audio_prompt.text', t)
t = re.sub(r'L0\.ai_label\.explicit\.layer1_corner_badge\.text',
           'L0_ai_label_canonical.explicit.layer1_corner_badge.text', t)
t = re.sub(r'L0\.ai_label\.explicit\.layer1_corner_badge',
           'L0_ai_label_canonical.explicit.layer1_corner_badge', t)
t = re.sub(r'L0\.ai_label\.explicit\.layer2_audio_prompt',
           'L0_ai_label_canonical.explicit.layer2_audio_prompt', t)
t = re.sub(r'L0\.ai_label\.explicit',
           'L0_ai_label_canonical.explicit', t)
t = re.sub(r'L0\.ai_label',
           'L0_ai_label_canonical', t)
after = len(re.findall(r'L0\.ai_label', t))
print(f"1) L0 路径：改前 {before} 处 'L0.ai_label'，改后剩 {after} 处 'L0.ai_label'")

# ══════════ 2) 在 §3.4.4 加一节「引用路径的硬约束」══════════
anchor = "### F.4 三条\"不重复存储\"规则（narrative-lead 已落盘）"
i = t.index(anchor)
new = """### F.3b ★ 引用路径的硬约束（L0 路径不一致的修复，compliance-officer 实测确认）

**⚠️ 这是本轮实测发现的真实缺陷，且是最危险的一类 —— 静默失效。**

契约文件的**顶层键是 `L0_ai_label_canonical`**（没有 `L0` 这个键），但契约内部**多处引用写作 `L0.ai_label.*`**。后果：

> **pipeline 若按字面路径取值，这些引用会全部取空 —— 而它们是标识文案唯一的引用入口 → 产物层拿不到任何标识文案。**
> **而且这不会报错** —— 直到成片发布被平台判"未标注"才暴露。

**⇒ 硬约束（三条）**：

| # | 约束 | 理由 |
|---|---|---|
| 1 | **JSON 顶层键不能含点号** —— 权威源的引用路径必须用**顶层键的真实名** `L0_ai_label_canonical.*` | `L0.ai_label.*` 在 JSON 里根本不是合法路径（点号被当成对象层级，而 `L0` 不存在） |
| 2 | **所有引用路径必须能被机器解析** —— 建议在契约里加一条自检断言：遍历所有形如 `L0_ai_label_canonical.*` 的字符串，**逐条试解析，取空即失败** | 把"人工核对路径"变成"CI 自动核对"。**这类缺陷不配自动检查就一定会再犯** |
| 3 | **本层（`04`）的所有引用已统一为 `L0_ai_label_canonical.*`** | 见 F.2 的 `explicit_label_ref` |

**⇒ 权威源的真实结构（供 pipeline 取值，2026-11-09 实测）**：

```
L0_ai_label_canonical.explicit.by_product.video            = "本视频由 AI 生成"        （产物标识）
L0_ai_label_canonical.explicit.by_product.narrative        = "本文由 AI 生成，人物与情节源自……"
L0_ai_label_canonical.explicit.by_product.narrative_close  = "——本文全部内容由 AI 生成……"
L0_ai_label_canonical.explicit.by_product.script          = "本剧本由 AI 生成，人物与情节源自……"
L0_ai_label_canonical.explicit.layer1_corner_badge.text    = "本视频由 AI 生成"          （画面角标，min_dwell_sec=3）
L0_ai_label_canonical.explicit.layer2_audio_prompt.text    = "本视频配音由 AI 合成"      （音轨提示，min_dwell_sec=1.5）
L0_ai_label_canonical.publish_labels.required              = ["含有AI生成内容","含有虚构演绎内容"]
```

**⚠️ `by_product` 键名以契约为准（compliance-officer 裁决）**：契约是 `video` / `narrative` / `narrative_close` / `script`（4 个）；**长版沿用 `video`、解说沿用 `narrative`**。**这条影响 pipeline 按 `by_product.<产物>` 取文案的代码路径 —— 必须按契约的键名，不要按 `06` 的旧集合。**

"""
t = t[:i] + new + t[i:]

open(p, 'w', encoding='utf-8').write(t)
zh = len(re.findall(r'[\u4e00-\u9fff]', t)); en = len(re.findall(r'[A-Za-z]+', t))
print("2) 已插入 F.3b 引用路径硬约束")
print('zh=', zh, 'en=', en, 'sum=', zh + en)
