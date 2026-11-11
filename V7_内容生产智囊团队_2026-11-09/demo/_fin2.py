import re, os
os.chdir(r"D:\MakeMoney\游戏-日志-ai视频-工作流\V7_内容生产智囊团队_2026-11-09")
p = '04_声音与音乐层.md'
t = open(p, encoding='utf-8').read()

# 1) F.3b 里补：契约已自带路径自检机制 + 提示句的 eid + voice_rules 真实位置
old = """**⇒ 权威源的真实结构（供 pipeline 取值，2026-11-09 实测）**："""
new = """**⇒ 契约已自带两套机制（不用重造）**：

| 机制 | 位置 | 内容 |
|---|---|---|
| **路径可解析性自检** | `_meta.self_check.path_resolvability` | `method`："把引用按 `.` 拆成 [head, ...rest]，先取 d[head]，再逐层 get；任一段缺失即 FAIL"；`forbid_head_with_dot: true`；`assert`："CI 前置：契约加载后跑一次全量路径解析，全部可解析才允许生成产物" |
| **权威路径清单** | `L0_ai_label_canonical._canonical_path.resolvable_paths` | **7 条**应可解析的权威路径（见下）。**`demo/check_wording.py` 的 Layer 1b 直接校验这份清单** —— 单一真值源，不重复定义路径 |

**⇒ 权威源的真实结构（供 pipeline 取值，2026-11-09 实测）**："""
assert old in t
t = t.replace(old, new, 1)

# 2) §4.6 标识落点：补提示句的 eid 与来源
old2 = """**代价与配套**：它占用一个角色的发声时长，所以**必须用不属于任何角色台词的专用短句**，且该句要进 `L1_facts.allowed_dialogue[]`（带 eid）—— 保持"同一条台词只有一个真值源"。该提示音独立字段 `ai_prompt_track`，便于发布前单独剥离（若某平台要求去掉音轨提示，画面角标仍满足国标）。"""
new2 = """**代价与配套**：它占用一个角色的发声时长，所以**必须用不属于任何角色台词的专用短句**，且该句要进 `L1_facts.allowed_dialogue[]`（带 eid）—— 保持"同一条台词只有一个真值源"。

**⇒ 已落地（2026-11-09 实测）**：提示句 **"本视频配音由 AI 合成"** 已写入契约 `L1_facts.schema.allowed_dialogue[]`，条目为：

```jsonc
{ "who": "system_prompt", "line": "本视频配音由 AI 合成", "eid": "demo#SYS01",
  "note": "AI 标识语音提示音；非角色台词，独立 eid 便于与角色台词区分" }
```

**`who="system_prompt"` 是关键** —— 它把标识提示与角色台词**在数据结构上分开**，这样 §3.4.4 F.1 的 `no_real_person_clone` 断言（遍历 `voice_id` 与 `talent_id`）不会把提示音误判成"某个角色的台词用了真人声纹"。**用独立 `who` 值比用某个角色的 id 更安全。**

**⇒ 文案全部从权威源取值，不硬编码**（避免第三份副本）：`layer2_audio_prompt.text` + `min_dwell_sec: 1.5` + `render_as: "音轨起始语音提示"`。

**⇒ 音色取自契约的 `L3_style.schema.voice_rules`（不是 `L2_personas`）** —— 实测 `voice_rules` 在 `L3_style.schema` 下（`L3_style.schema.voice_rules.hanqi = {max_line_chars:15, rate:"慢", timbre:"沙", no_apology:true}`），**`L2_personas.schema` 下没有这个键**。本层用韩七的 `zh-CN-YunxiNeural` 作为提示音音色（角色自己的 synthetic 音色，符合 §4.6 的三条理由）。"""
assert old2 in t
t = t.replace(old2, new2, 1)

open(p, 'w', encoding='utf-8').write(t)
zh = len(re.findall(r'[\u4e00-\u9fff]', t)); en = len(re.findall(r'[A-Za-z]+', t))
print('已补 demo#SYS01 / voice_rules 真实位置 / 契约自带自检机制')
print('zh=', zh, 'en=', en, 'sum=', zh + en)
