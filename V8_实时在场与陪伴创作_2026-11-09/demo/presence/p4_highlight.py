# -*- coding: utf-8 -*-
"""P4 精彩片段判定。

不做自动定稿：『精彩』是主观判断，且 V5 已证明画面推不出因果。
玩家点一次确认 = 本层成本最低的 ground truth 标注，同时是别人抄不走的输入。
"""
import contract


def candidates(observations):
    """按 D 态（跨帧状态变化）聚合候选。规则判定，标 [待验证]，不是模型打分。"""
    by_frame = {}
    for o in observations:
        if o["vdx"] == "D":
            by_frame.setdefault(o["frame_id"], []).append(o)
    out = []
    for fid in sorted(by_frame):
        obs = by_frame[fid]
        idx = int(fid[1:])
        prev = "f%02d" % (idx - 1) if idx > 1 else fid
        out.append({
            "candidate_id": "hc_%s" % fid,
            "frame_id": fid,
            "evidence_frames": [prev, fid],
            "confidence": round(sum(o["confidence"] for o in obs) / len(obs), 3),
            "player_confirmed": False,
            "reason": "检测到 %d 条 D 态状态变化：%s" %
                      (len(obs), ", ".join(o["field"] for o in obs)),
            "grade": "[待验证] 规则判定，非模型判定",
        })
    return out


def apply_confirmations(cands, fixture):
    """只有 fixture 里显式列出的帧才被玩家确认；默认一律 False。"""
    wanted = set(fixture.get("confirm_frame_ids", []))
    for c in cands:
        c["player_confirmed"] = c["frame_id"] in wanted
    spec = contract.ref("self#highlight")
    assert spec["auto_finalize"] is False
    return cands


def confirmed_only(cands):
    return [c for c in cands if c["player_confirmed"] is True]
