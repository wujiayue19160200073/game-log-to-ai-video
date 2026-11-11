# -*- coding: utf-8 -*-
"""V8 在场层 fixture 自检入口。

跑法：
    C:/Users/admin/miniconda3/python.exe run_all.py

它证明的是『骨架能跑、断言能抓反例、契约引用不静默失效』，
不证明真屏幕理解、真语音互动或真模型能力。见 demo/README.md。
"""
import json
import os
import sys

import contract
import p0_scope
import p1_frames
import p2_observe
import p3_persona
import p4_highlight
import p5_assetize
import assertions

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "outputs")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def write(name, obj):
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return path


def main():
    os.makedirs(OUT, exist_ok=True)
    fixture = contract.session_fixture()

    # P0 授权与范围闸门
    try:
        scope = p0_scope.build_scope(fixture["scope"]["conditions"],
                                     fixture["scope"]["region"])
    except p0_scope.ScopeRejected as exc:
        print("P0 闸门拒绝启动：%s" % exc)
        return 2

    # P1 帧流与变化触发
    events = p1_frames.frame_events(scope)
    triggered = p1_frames.triggered(events)

    # P2 视觉理解（fixture，不调 API）
    observations = p2_observe.observe(scope)
    upgrade = p2_observe.low_confidence_route(observations)

    # P4 高光候选 + 玩家确认（先于 P3，因为话术要绑定确认结果）
    candidates = p4_highlight.candidates(observations)
    p4_highlight.apply_confirmations(candidates, fixture)
    confirmed = p4_highlight.confirmed_only(candidates)

    # P3 人格互动
    turns = p3_persona.companion_turns(confirmed, observations,
                                       n_turns=fixture["chat_turn_count"])

    # P5 资产化
    asset = p5_assetize.build_asset(scope, confirmed, turns, candidates, observations)

    ctx = {
        "scope": scope, "events": events, "triggered": triggered,
        "observations": observations, "candidates": candidates,
        "confirmed": confirmed, "turns": turns, "asset": asset,
        "fixture": fixture,
    }
    report = assertions.run_assertions(ctx)

    vdx_count = {k: sum(1 for o in observations if o["vdx"] == k)
                 for k in ("V", "D", "X")}

    summary = {
        "version": "V8.1 fixture 自检",
        "date": "2026-11-09",
        "mode": "fixture",
        "scope": scope,
        "p1": {"frames_total": len(events), "triggered": len(triggered),
               "trigger_note": "fixture 里每帧叙事文本都变，故 11 帧全触发；真实静止画面会远少"},
        "p2": {"observations": len(observations), "vdx_count": vdx_count,
               "low_confidence_upgrade": upgrade},
        "p3": {"turns": len(turns), "texts": [t["text"] for t in turns]},
        "p4": {"candidates": len(candidates), "confirmed": len(confirmed),
               "confirmed_ids": [c["candidate_id"] for c in confirmed]},
        "p5": {"events_written": len(asset["events"]), "metrics": asset["metrics"]},
        "assertions": report,
        "honest_boundary": contract.ref("self#_meta.honest_boundary"),
    }

    p_asset = write("session_asset.json", asset)
    p_report = write("run_report.json", summary)

    print("=" * 62)
    print("V8 在场层 fixture 自检（非真实系统）")
    print("=" * 62)
    print("P0 闸门     : OK  %s 全通过，窗口区域已显式指定" %
          "/".join(sorted(scope["conditions"])))
    print("P1 帧流     : %d 帧，变化触发 %d 次" % (len(events), len(triggered)))
    print("P2 观测     : %d 条  V=%d D=%d X=%d" %
          (len(observations), vdx_count["V"], vdx_count["D"], vdx_count["X"]))
    print("            低置信升级帧 %d 个（未真调用）" % len(upgrade["upgrade_frames"]))
    print("P3 人格     : %d 轮  话术 %s" % (len(turns), " / ".join(t["text"] for t in turns)))
    print("P4 高光     : %d 候选，玩家确认 %d" % (len(candidates), len(confirmed)))
    print("P5 资产化   : %d 条 events，fact_yield=%s" %
          (len(asset["events"]), asset["metrics"]["fact_yield"]))
    print("-" * 62)
    print("断言        : passed=%d failed=%d not_executable=%d  assertion_pass_rate=%s" %
          (len(report["passed"]), len(report["failed"]),
           len(report["not_executable"]), report["assertion_pass_rate"]))
    print("闸门可比性  : %s" % report["gate_note"])
    print("反例自测    : %s" % report["selftest"])
    print("-" * 62)
    print("边界：未接真 API / 未碰真屏幕 / 未开语音 / 未对外发布")
    print("      上线前须安全评估 + 算法备案 + 备案号公示（本版未做，产物为 fixture）")
    print("产物：%s" % p_asset)
    print("      %s" % p_report)

    ok = (not report["failed"] and not report["not_executable"]
          and all(report["selftest"].values()))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
