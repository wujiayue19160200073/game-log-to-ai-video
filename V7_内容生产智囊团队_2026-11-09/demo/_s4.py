import re, os
os.chdir(r"D:\MakeMoney\游戏-日志-ai视频-工作流\V7_内容生产智囊团队_2026-11-09")
p = '04_声音与音乐层.md'
t = open(p, encoding='utf-8').read()

# 更新 §6 接口表：把已完成的项标注清楚，加入长版 P0 待办
old = """| **BGM 三段切点** | visual-director | ✅ **已按 §2.4 定稿表重算**（A 0–14s / B 14–38s / C 38–58s，镜 12 复合镜 52–56 echo + 56–58 cliff 抽空） |
| **音频相关工时估算** | strategy-analyst | ✅ **已给**（§5.2b：60 秒 25–40→13–20 分钟；长版 70–110→35–55 分钟，`[推断]` 需 A/B 计时验证） |
| **长版（45 镜/180s）完整方案** | team-lead | ⏳ **待启动** —— §4.4b 已给形态分层规则，但长版的 3 个 2 分钟单元的 BGM 主题分配与音效 cue 表尚未逐镜展开 |"""

new = """| **BGM 三段切点** | visual-director | ✅ **已按 §2.4 定稿表重算**（A 0–14s / B 14–38s / C 38–58s）；镜 12 按 `03` §6.1 拆为 echo 前半 + cliff 后半（§1.2 已校准，并补入"镜内时间切分须绑定视觉运动节点"规则） |
| **音频相关工时估算** | strategy-analyst | ✅ **已给**（§5.2b：60 秒 25–40→13–20 分钟；长版 70–110→35–55 分钟，`[推断]` 需 A/B 计时验证）；**已补"让机器替人盯"归类**（两个可量化减法出口）与"分项 vs 总量不可相加"的口径警告 |
| **N\\* 与多平台授权费的公式位置** | strategy-analyst | ✅ **已按第三版口径重写**（§5.2d）：音乐授权费在两条路径抵消、**不改变 N\\***；只有"音轨重配工时"收窄分母。给出两个式子（① N\\*_摊薄 ② 每平台版本盈亏）与对外/内部两套报价口径 |
| **长版音轨方案** | visual-director + team-lead | ⏳ **P0 待启动** —— §5.2e 已定三步计划（P0 单集完整方案 / P1 章节→BGM 主题映射规则 / P2 15 集系列复用）。**P0 依赖他先出长版第 1 章分镜表（2 分钟/15 镜）**，我再出该章 cue 表与主题分配 → 跑通后复制其余 14 章 |
| **`visual_evidence[]` 归属** | visual-director + narrative-lead | ⏳ **待他确认** —— 我的意见：入 `L5_scene[]`（镜的属性，不进叙事侧），并由 pipeline 做"canon → 镜"的**反向汇总**以发现漏覆盖（§1.4 已备 `visual_evidence_ref` 位） |"""
assert old in t
t = t.replace(old, new)

open(p, 'w', encoding='utf-8').write(t)
zh = len(re.findall(r'[\u4e00-\u9fff]', t)); en = len(re.findall(r'[A-Za-z]+', t))
print('§6 接口表已更新')
print('zh=', zh, 'en=', en, 'sum=', zh + en)
