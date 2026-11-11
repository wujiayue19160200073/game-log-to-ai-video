# V8 live demo：能亲手玩到的在场层

> **一句话**：左边是自有 demo 游戏，右边把这一幕读成 V/D/X、生成陪伴话术、由你点选精彩片段，
> 最后导出能直接交给 V7 六人团队的**四路提示词包**。
> 它是**本机可交互的链路演示**，不是接了真模型的上线产品。

> 📌 **定位（V9 之后）**：`V9_下一个方向_2026-11-09/` 已把在场层**修正为能力储备**
> （12 个月内不作主线投入；原因是实时捕捉、语音、每轮 LLM、备案的运营负担超出个人兼职约束），
> 但明确保留「V8 的契约与断言仍然可用」。本页是**能力储备的可运行形态**，
> 本机自用、不向公众提供、不调模型、不录音不截屏不发布，**不推翻 V9，也不代表主线投入**。

`[事实·本轮实测]` 已跑：11 帧点完、95 条 V/D/X、5 个高光候选、确认 2 条、四路提示词包齐全、两个 JSON 导出成功；`node verify_live.js` 12 项断言全过；Chrome 无头截图确认页面渲染无错位。

---

## 跑法

**最简单**：双击 `index.html`（`file://` 直开即可，不需要服务器、不需要联网）。

改过三个源契约后要重新生成数据：

```
C:/Users/admin/miniconda3/python.exe build_data.py
```

回归验证（Node 22，无需浏览器）：

```
node verify_live.js
```

它会用最小 DOM 模拟真的把 11 帧点完、确认高光、触发导出，再对产物做 12 项断言。

---

## 真 / 桩 / 未做

| 环节 | 状态 | 说明 |
|---|---|---|
| 游戏画面 | ✅ 真 | V5 那 11 帧同源快照驱动；`choice / result` 交替，结算帧给中性「继续」按钮 |
| P0 授权闸门 C1–C4 | ✅ 真 | 从契约动态渲染且锁定；**契约默认值被改坏，页面直接拒绝启动**（构造性保证，不是提示语） |
| P1 排除遥测 | ✅ 真 | `build_data.py` 白名单复制可见字段，`telemetry` 根本不进 `data.js`，并有生成时断言 |
| P2 V/D/X 观测 | ✅ 真解析 | 前端用正则从**画面文本**现读 HUD 数值，不是预计算结果；口径与 `demo/presence/p2_observe.py` 一致（实测同为 95 条 / 候选 5 个） |
| P3 人格约束 | ✅ 真校验 | `hard_invariants`（≤15 字、禁用词）与 `banned_claims` 从 V7 契约读；违规话术被拦下并降级，不进入会话资产 |
| P3 陪伴话术本身 | ⚠️ **桩** | 默认是**本机规则模板，不是模型输出**，界面上明确标注。真模型须走下面的接入点 |
| P4 高光候选 | ✅ 真（规则） | 按 D 态聚合出候选；**不自动定稿**，必须玩家点「★ 收下这一幕」 |
| P5 会话资产 | ✅ 真 | 只存新观测值 + `v7#` ref，不复制 V7 canon 文本、不含聊天原文；形状对齐 `p5_assetize.py` |
| 四路提示词包 | ✅ 真 | 小说 / 音乐 / 短视频 / 长视频各一份任务书，含 X 态禁写清单与 V7 契约引用 |
| 视觉模型 / 陪伴模型 | ❌ 未做 | 未调用任何模型 API，无 API key、无境外服务、无数据出网 |
| 真屏幕捕捉 | ❌ 未做 | 只读**本页游戏卡片内**的 DOM 文本，不截操作系统屏幕、不碰第三方游戏窗口 |
| 语音互动 | ❌ 未做 | 默认关闭；声纹属敏感个人信息 |
| 对外发布 | ❌ 绝对不做 | `no_auto_publish: true`；导出只是下载到你本机 |

**它证明不了的**：真模型理解游戏画面、真人格一致性、真降本效果、任何 `first_pass_rate` 提升。

---

## 模型接入点（想接真模型时）

`live.js` 顶部留了 `window.PresenceModel`，默认 `reply = null`，此时话术走规则模板并标注「非模型输出」。
在加载 `live.js` **之前**注入即可替换：

```html
<script>
window.PresenceModel = {
  reply: async ({ frame, observations, persona }) => {
    // 调用你自己的模型端点，返回一句话
    return "……";
  }
};
</script>
```

不管来源如何，**输出都会过 `validateTurn()`**：超 15 字、命中禁用词、复述被禁性格断言，一律拦下降级为中性句，不进入会话资产。

接入前仍须满足（这些不是代码能替你决定的）：

- 境内已备案模型、数据不出境（用户级红线：不使用未经许可的跨境服务）
- 交互数据不默认用于训练、不共享第三方（第 16 条）
- 上线或新增功能前完成安全评估报省级网信办 + 算法备案（第 22 / 26 条）
- 产品是否落入《拟人化互动服务管理暂行办法》第 2 条，**先由法务定性**，本 demo 不作结论

> 视觉层同理：V6 的选型结论是 Gemini 3.1 Flash-Lite（境外，本机 demo 不调用）或境内豆包 Seed-2.0-Mini。
> 本页 P2 是「同口径的规则占位」，换成真 VLM 时输出格式必须仍是 V/D/X + confidence + evidence_text。

---

## 单一 owner：数据从哪来

```
V5/exp/frames.json          11 帧同源画面   ┐
V7/04_prompt_layers.json    人格/证据/标识  ├─ build_data.py ─→ data.js（派生产物，勿手改）
V8/02_presence_contract.json 条件/法规默认值┘
```

`data.js` 里带 `sources`（三个源路径 + sha16）和 `meta.telemetry_excluded`。
前端**不硬编码任何阈值、条件条数、法规开关、标识文案**——全部从 `data.js` 读。
`verify_live.js` 会校验 `compliance_flags` 与契约一致，篡改即 FAIL。

---

## 法规默认值落在哪一层

| 义务 | 落在页面哪里 | 落在产物哪里 |
|---|---|---|
| 第 18 条 AI 身份提示 + GB 45438-2025 §5.6 持续标识 | 顶部深色条**常驻显示**，不是角标打 2 秒 | `compliance_flags.ai_identity_disclosure` / `interaction_ui_continuous_label` |
| 第 19 条便捷退出 | 右上角「退出会话」→ 清空内存、显示退出确认 | `exit_path_required` |
| 第 18 条 2 小时提醒 | 计时器到 7200 秒变红提示 | `session_duration_reminder_seconds: 7200` |
| 第 16 条 不默认训练 / 不共享 | 顶部声明「仅内存、关闭即丢弃」 | `training_use_separate_consent: false` / `third_party_share: false` |
| 第 8(5)/10 条 禁止诱导沉迷 | 无「再玩一局」话术、无留存/时长优化、结算帧只给中性「继续」 | `no_engagement_maximization: true` |
| 第 22/26 条 上线前置 | 页脚明示 | `safety_assessment_required_before_launch` / `algorithm_filing_required` |

**特别注意**：`fact_yield` 在这里是「玩家确认轮数 / 互动轮数」，用来衡量陪伴层有没有产出不可复制的输入，
**不能退化成互动时长或留存率**——那正是法规禁止的优化方向。

---

## 四路提示词包长什么样

每确认一个高光，生成一份 pack，含 `material`（画面素材）、`usable_observations`（V 态）、
`inferred_observations`（D 态，标 `[待验证]`）、`unobservable_fields`（X 态，**明确禁止补写**），
以及四个 route：

| route | 交给谁 | 产出 |
|---|---|---|
| `novel` | narrative-lead | 200–350 字正文 + 逐句事实出处清单 |
| `music` | audio-lead | 配乐/音效设计单（含未授权音源禁用） |
| `short_video` | visual-director | 竖屏 15–30 秒分镜，每镜须有 `visual_evidence` |
| `long_video` | visual-director | 横屏 3–5 分钟分镜大纲 |

四份任务书都写死了 V7 契约引用（`v7#L2_personas`、`L0_ai_label_canonical` 等）和「X 态字段不得编造」，
这样下游 agent 不会凭空补出画面上没有的因果——这正是 V5 用 11 帧实验证明过的坑。

---

## 两个已知的设计说明

1. **结算帧没有选项**：V5 的 11 帧是 `choice / result` 交替，偶数帧 `options` 为空。
   第一版没处理，玩家在第 2 帧就卡死——是 `verify_live.js` 抓出来的，已修。
2. **`fact_yield` 的演示值没有意义**：本页确认 2 个、11 轮，算出 0.182，
   标 `[待验证]`。它只证明这个指标可算，不代表真实玩家行为。
