# -*- coding: utf-8 -*-
"""P1 帧流与变化触发。

fixture：复用 V5 那 11 帧真实 DOM 快照（引用，不复制）。
关键约束：变化判定**排除 telemetry / 调试面板**——V5 已证明右栏遥测是日志的镜像，
把它读进来就等于变相采集日志，越过 V5 划的合法边界。
"""
import hashlib
import json

import contract


EXCLUDED = ("telemetry", "debug_panel")


def _surface_text(frame):
    """只取玩家真正看得见的画面区：叙事区 + 选项 + HUD。"""
    parts = [
        frame.get("stage", ""),
        frame.get("day_label", ""),
        "\n".join(frame.get("options", []) or []),
        frame.get("hud_res", ""),
        frame.get("hud_rel", ""),
    ]
    return "\n".join(p for p in parts if p)


def frame_events(scope):
    data = contract.v5_frames()
    frames = data["frames"]
    out = []
    prev_sig = None
    for i, frame in enumerate(frames):
        text = _surface_text(frame)
        sig = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        changed = (sig != prev_sig)
        out.append({
            "frame_id": "f%02d" % (i + 1),
            "scope_id": scope["scope_id"],
            "day": frame.get("day"),
            "node": frame.get("node"),
            "phase": frame.get("phase"),
            "signature": sig,
            "changed": changed,
            "surface_chars": len(text),
            "excluded_surfaces_applied": list(EXCLUDED),
            "telemetry_chars_excluded": len("\n".join(frame.get("telemetry", []) or [])),
        })
        prev_sig = sig
    return out


def triggered(events):
    """只在画面变化时触发一次视觉理解，不逐帧调用 API。"""
    return [e for e in events if e["changed"]]
