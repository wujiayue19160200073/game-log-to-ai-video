# -*- coding: utf-8 -*-
"""P2 视觉理解（fixture 模式）。

输出格式严格复用 V5 field_matrix.py 的 V/D/X 三态，不另立口径（V6 §3.4）。
fixture 模式不调用任何视觉 API；confidence 是占位假设，标 [待验证]。
live 模式需要 API key 与用户授权，本版未实现。
"""
import re

import contract

RESOURCE_RE = re.compile(r"[｜|](\S+?)[｜|](-?\d+(?:\.\d+)?)")


def _resources(hud_text):
    return {k: float(v) for k, v in RESOURCE_RE.findall(hud_text or "")}


def observe(scope):
    """返回 observation 列表。每条含 frame_id/scope_id/field/vdx/confidence/evidence_text。"""
    frames = contract.v5_frames()["frames"]
    spec = contract.ref("self#observation")
    allowed = spec["allowed_vdx"]
    out = []
    prev_res = {}

    for i, frame in enumerate(frames):
        fid = "f%02d" % (i + 1)
        hud = frame.get("hud_res", "") or ""
        res = _resources(hud)

        # V：屏幕上直接写着的值
        for key, val in res.items():
            out.append({
                "frame_id": fid, "scope_id": scope["scope_id"],
                "field": "hud.%s" % key, "vdx": "V",
                "confidence": 0.95,
                "evidence_text": "%s=%s（HUD 直读）" % (key, val),
            })
        out.append({
            "frame_id": fid, "scope_id": scope["scope_id"],
            "field": "scene.node", "vdx": "V",
            "confidence": 0.95,
            "evidence_text": "day=%s node=%s phase=%s（叙事区可见）" %
                             (frame.get("day"), frame.get("node"), frame.get("phase")),
        })

        # D：跨帧相减才唯一确定
        for key, val in res.items():
            if key in prev_res and prev_res[key] != val:
                out.append({
                    "frame_id": fid, "scope_id": scope["scope_id"],
                    "field": "state_change.%s" % key, "vdx": "D",
                    # V5 §5.3：跨帧推断是「看起来对但错」的高发区，UI 稀疏时尤其
                    # 不可靠。给低于升级阈值的置信度，让 V6 的低置信升级路由
                    # 真的被执行到，而不是写成永不触发的死代码。
                    "confidence": 0.55,
                    "evidence_text": "%s %s -> %s（前后两帧 HUD 相减）" %
                                     (key, prev_res[key], val),
                })
        prev_res = res

        # X：V5 已证不可观测的字段，必须显式记 X，而不是不写
        for field, why in [
            ("decision.dwell_ms", "画面上没有停留时长"),
            ("decision.option.id", "屏幕只有文案，没有选项 ID"),
            ("irreversible.what", "不可逆的因果细节画面上没有"),
        ]:
            out.append({
                "frame_id": fid, "scope_id": scope["scope_id"],
                "field": field, "vdx": "X",
                "confidence": 1.0,
                "evidence_text": "X：%s" % why,
            })

    assert all(o["vdx"] in allowed for o in out)
    return out


def low_confidence_route(observations, threshold=0.6):
    """V6 §6 Step 4：只把低置信帧升级到高价模型，不整批升级。"""
    frames = sorted({o["frame_id"] for o in observations if o["confidence"] < threshold})
    return {"upgrade_frames": frames, "model": "GLM-4.6V", "executed": False,
            "note": "fixture 模式只算出该升级哪些帧，未真调用"}
