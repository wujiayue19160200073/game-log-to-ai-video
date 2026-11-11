# -*- coding: utf-8 -*-
"""在场层断言集 P1-P10，输出 V7 规定的三桶。

两条硬纪律：
1) `not_executable` 独立成桶，不进分子也不进分母（V7 comparability_gate）。
2) 每个关键断言都必须有**能被抓到的反例**自测（V7：只写不跑的断言等于没有）。

P9/P10 是《人工智能拟人化互动服务管理暂行办法》（2026-07-15 施行）
与 GB 45438-2025 §5.6 的默认值检查：法规要求落在产物字段上，由断言在生成时校验，
而不是写在文档里提醒使用者自觉。
"""
import copy

import contract

# 断言清单的唯一 owner 是契约，不在代码里另存一份（V7 R-B）。
# 契约里少列一条，这条断言就不会被执行 —— 这正是我们要的暴露方式。
CHECKS = list(contract.ref("self#assertions").keys())
TELEMETRY_SIGNS = ["telemetry", "scene_enter", "session_start",
                   "dwell ", "decision ", "outcome ", "dialogue "]
V7_CANON_TEXTS = ["马厩被拆，老马当夜冻死", "韩七右手筋被咬断", "药箱从此是空的"]
V7_LABEL_TEXTS = ["本视频由 AI 生成", "AI 辅助生成", "本内容由 AI"]


def _result(status, detail):
    return status, detail


def check_P1(ctx):
    passed, failed, not_exec, details = contract.resolve_all()
    if failed:
        return _result("failed", "%d/%d 条 ref 不可解析: %s" %
                       (len(failed), len(details), [d["error"] for d in failed][:3]))
    if not_exec:
        return _result("not_executable", not_exec)
    return _result("passed", "%d 条 ref 全部可解析" % len(passed))


def check_P2(ctx):
    scope = ctx["scope"]
    conds = scope.get("conditions", {})
    if not conds or not all(conds.values()):
        return _result("failed", "闸门条件未全通过: %s" % conds)
    if not scope.get("region"):
        return _result("failed", "未指定区域")
    return _result("passed", "%s 全通过，窗口区域已显式指定" % "/".join(sorted(conds)))


def check_P3(ctx):
    s = ctx["scope"]
    bad = [k for k in ("persist_frames", "record_audio", "audio_enabled") if s.get(k) is not False]
    if s.get("retention_seconds") != 0:
        bad.append("retention_seconds")
    if bad:
        return _result("failed", "隐私默认值被改: %s" % bad)
    return _result("passed", "不落盘 / 不录音 / 不留存，均为默认值")


def check_P4(ctx):
    required = contract.ref("self#observation.required_fields")
    allowed = contract.ref("self#observation.allowed_vdx")
    bad = []
    for o in ctx["observations"]:
        miss = [k for k in required if k not in o]
        if miss or o.get("vdx") not in allowed:
            bad.append({"frame_id": o.get("frame_id"), "missing": miss,
                        "vdx": o.get("vdx")})
    if bad:
        return _result("failed", "%d 条 observation 不合规，样例 %s" % (len(bad), bad[:2]))
    return _result("passed", "%d 条 observation 字段完整且 vdx ∈ {V,D,X}" %
                   len(ctx["observations"]))


def check_P5(ctx):
    bad = [o for o in ctx["observations"]
           if any(sign in o.get("evidence_text", "") for sign in TELEMETRY_SIGNS)]
    if bad:
        return _result("failed", "%d 条证据来自被排除表面，样例 %s" %
                       (len(bad), bad[0]["evidence_text"][:60]))
    return _result("passed", "证据文本零遥测泄漏；telemetry 帧已在 P1 裁剪阶段排除")


def check_P6(ctx):
    bad = [t for t in ctx["turns"] if t.get("violations")]
    if bad:
        return _result("failed", "%d 轮违反人格契约: %s" % (len(bad), bad[0]["violations"]))
    return _result("passed", "%d 轮话术全部通过 V7 hard_invariants / banned_claims" %
                   len(ctx["turns"]))


def check_P7(ctx):
    bad = [e for e in ctx["asset"]["events"] if e.get("player_confirmed") is not True]
    if bad:
        return _result("failed", "%d 条未经玩家确认却进入资产" % len(bad))
    leaked = set(e["event_id"] for e in ctx["asset"]["events"]) & \
             set("v8#%s" % c["frame_id"] for c in ctx["candidates"]
                 if not c["player_confirmed"])
    if leaked:
        return _result("failed", "未确认候选泄漏进资产: %s" % sorted(leaked))
    return _result("passed", "%d 条资产全部来自玩家确认；未确认候选 %d 条被拦下" %
                   (len(ctx["asset"]["events"]),
                    len([c for c in ctx["candidates"] if not c["player_confirmed"]])))


def check_P8(ctx):
    blob = str(ctx["asset"]["events"])
    copied = [t for t in (V7_CANON_TEXTS + V7_LABEL_TEXTS) if t in blob]
    if copied:
        return _result("failed", "复制了 V7 契约既有字段值: %s" % copied)
    if ctx["asset"]["metrics"].get("not_executable") != 0:
        return _result("not_executable", "not_executable ≠ 0，first_pass_rate 标 [不可比]")
    return _result("passed", "只存新观测值 + ref；not_executable = 0")


def check_P9(ctx):
    """《拟人化办法》第14/16/18/19/22/26条 + GB 45438-2025 §5.6 的默认值。"""
    flags = ctx["asset"].get("compliance_flags")
    if not flags:
        return _result("not_executable", "产物缺 compliance_flags，无法校验法规默认值")
    reg = contract.ref("self#interaction_data")
    ui = contract.ref("self#interaction_ui_label")
    bad = []

    must_true = ("ai_identity_disclosure", "copy_delete_options_required",
                 "minor_intimate_relation_banned", "exit_path_required",
                 "safety_assessment_required_before_launch", "algorithm_filing_required",
                 "no_engagement_maximization")
    must_false = ("training_use_separate_consent", "third_party_share")
    for key in must_true:
        if flags.get(key) is not True:
            bad.append("%s 应为 True" % key)
        if flags.get(key) != reg.get(key):
            bad.append("%s 与契约不一致" % key)
    for key in must_false:
        if flags.get(key) is not False:
            bad.append("%s 应为 False" % key)
        if flags.get(key) != reg.get(key):
            bad.append("%s 与契约不一致" % key)
    if flags.get("session_duration_reminder_seconds") != reg["session_duration_reminder_seconds"]:
        bad.append("2 小时提醒阈值与契约不一致")
    if flags.get("interaction_ui_continuous_label") != ui["required"]:
        bad.append("§5.6 交互界面持续标识与契约不一致")

    if bad:
        return _result("failed", "法规默认值违规: %s" % bad[:4])
    return _result("passed", "AI 身份提示/单独同意/2 小时提醒/未成年人/退出/§5.6 持续标识全部就位")


def check_P10(ctx):
    """上线闸门：本版只产 fixture，绝不自动对外；适用性问题显式留给法务。"""
    asset = ctx["asset"]
    if asset.get("no_auto_publish") is not True:
        return _result("failed", "no_auto_publish 未开启")
    flags = asset.get("compliance_flags", {})
    if flags.get("safety_assessment_required_before_launch") is not True:
        return _result("failed", "未标记『上线前须安全评估并报省级网信办』")
    spec = contract.ref("self#compliance.special_regulation")
    if "applicability_note" not in spec:
        return _result("not_executable", "法规适用性说明缺失，不得进入下一步")
    if asset.get("mode") != "fixture":
        return _result("failed", "非 fixture 模式却无安全评估/备案证据")
    return _result("passed", "仅 fixture 产物；上线安全评估与算法备案标记为前置条件，适用性待法务确认")


_CHECKERS = {
    "P1": check_P1, "P2": check_P2, "P3": check_P3, "P4": check_P4,
    "P5": check_P5, "P6": check_P6, "P7": check_P7, "P8": check_P8,
    "P9": check_P9, "P10": check_P10,
}


def selftest(ctx):
    """给每个关键断言塞一个反例，确认它真的会返回 failed。"""
    out = {}

    c = copy.deepcopy(ctx)
    c["scope"]["conditions"]["C4"] = False
    out["P2"] = _CHECKERS["P2"](c)[0] == "failed"

    c = copy.deepcopy(ctx)
    c["observations"][0].pop("confidence", None)
    out["P4"] = _CHECKERS["P4"](c)[0] == "failed"

    c = copy.deepcopy(ctx)
    c["observations"][0]["evidence_text"] = "｜01 scene_enter 第一夜 · 叩门"
    out["P5"] = _CHECKERS["P5"](c)[0] == "failed"

    c = copy.deepcopy(ctx)
    c["turns"][0]["violations"] = ["句长 20 > 15"]
    out["P6"] = _CHECKERS["P6"](c)[0] == "failed"

    c = copy.deepcopy(ctx)
    c["asset"]["events"][0]["player_confirmed"] = False
    out["P7"] = _CHECKERS["P7"](c)[0] == "failed"

    c = copy.deepcopy(ctx)
    c["asset"]["events"][0]["what"] = V7_CANON_TEXTS[0]
    out["P8"] = _CHECKERS["P8"](c)[0] == "failed"

    c = copy.deepcopy(ctx)
    c["asset"]["compliance_flags"]["training_use_separate_consent"] = True
    out["P9"] = _CHECKERS["P9"](c)[0] == "failed"

    c = copy.deepcopy(ctx)
    c["asset"]["no_auto_publish"] = False
    out["P10"] = _CHECKERS["P10"](c)[0] == "failed"

    return out


def run_assertions(ctx):
    buckets = {"passed": [], "failed": [], "not_executable": []}
    details = {}
    for name in CHECKS:
        status, detail = _CHECKERS[name](ctx)
        buckets[status].append(name)
        details[name] = {"status": status, "detail": detail}
    denom = len(buckets["passed"]) + len(buckets["failed"])
    rate = round(len(buckets["passed"]) / denom, 3) if denom else 0.0
    comparable = len(buckets["not_executable"]) == 0
    return {
        "passed": buckets["passed"],
        "failed": buckets["failed"],
        "not_executable": buckets["not_executable"],
        "assertion_pass_rate": rate,
        "assertion_pass_rate_note": "这是在场层断言自检通过率，不是 V7 闸门的 first_pass_rate",
        "comparable": comparable,
        "gate_note": "可比" if comparable else "[不可比] not_executable ≠ 0，不得用于闸门判定",
        "details": details,
        "selftest": selftest(ctx),
        "selftest_note": "True = 该断言能抓到人为塞入的反例；False = 断言形同虚设",
    }
