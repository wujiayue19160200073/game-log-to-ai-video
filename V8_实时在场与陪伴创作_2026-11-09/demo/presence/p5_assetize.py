# -*- coding: utf-8 -*-
"""P5 资产化与下游交接。

只投影到 V7 L1_facts.events[] 的字段形状：存新观测值 + ref，
不复制契约里已有的 canon 文本、不写标识文案（V7 R-B 单一 owner）。
"""
import contract


def build_asset(scope, confirmed, turns, all_candidates, observations):
    reg = contract.ref("self#interaction_data")
    ui_label = contract.ref("self#interaction_ui_label")
    events = []
    for c in confirmed:
        frame_obs = [o for o in observations if o["frame_id"] == c["frame_id"]]
        events.append({
            "event_id": "v8#%s" % c["frame_id"],
            "source": "screen_observation+player_confirm",
            "player_confirmed": True,
            "evidence_frames": list(c["evidence_frames"]),
            "new_observations": [
                {"field": o["field"], "vdx": o["vdx"],
                 "confidence": o["confidence"], "evidence_text": o["evidence_text"]}
                for o in frame_obs
            ],
            "v7_target_ref": "v7#L1_facts.events",
            "evidence_type_ref": "v7#L5_scene.visual_evidence_schema.evidence_type.enum",
            "label_ref": "v7#L0_ai_label_canonical",
        })

    contributed = sum(1 for t in turns if t["contributed_event"])
    total = len(turns) or 1
    n_cands = len(all_candidates) or 1

    return {
        "session_id": contract.session_fixture()["session_id"],
        "scope_id": scope["scope_id"],
        "mode": "fixture",
        "grade": "[待验证] 结构自检产物，非真实玩家数据",
        "events": events,
        "metrics": {
            "fact_yield": round(contributed / total, 3),
            "fact_yield_grade": "[待验证] fixture 结构值，不等于真实玩家数据",
            "player_confirm_rate": round(len(confirmed) / n_cands, 3),
            "online_api_cost_per_session": None,
            "online_api_cost_grade": "[未知·需实测] 本机无 API key，未调用任何模型",
            "not_executable": 0,
        },
        "downstream": "V7 的 S0-S7 离线管线 + 六人 agent 团队（剧本/小说/音乐/短视频/长视频）",
        "no_auto_publish": True,
        "no_auto_publish_reason": "用户级红线：对外行为必须本人先确认",
        "compliance_flags": {
            "ai_identity_disclosure": reg["ai_identity_disclosure"],
            "training_use_separate_consent": reg["training_use_separate_consent"],
            "third_party_share": reg["third_party_share"],
            "copy_delete_options_required": reg["copy_delete_options_required"],
            "session_duration_reminder_seconds": reg["session_duration_reminder_seconds"],
            "minor_intimate_relation_banned": reg["minor_intimate_relation_banned"],
            "exit_path_required": reg["exit_path_required"],
            "safety_assessment_required_before_launch": reg["safety_assessment_required_before_launch"],
            "algorithm_filing_required": reg["algorithm_filing_required"],
            "no_engagement_maximization": reg["no_engagement_maximization"],
            "interaction_ui_continuous_label": ui_label["required"],
            "source": "人工智能拟人化互动服务管理暂行办法（2026-07-15 施行） + GB 45438-2025 §5.6",
        },
    }
