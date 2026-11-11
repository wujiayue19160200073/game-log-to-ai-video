# -*- coding: utf-8 -*-
"""P0 授权与范围闸门。

构造性保证：准入条件（self#capture_scope.required_conditions，当前 C1–C4）不全通过、
或没显式给出窗口区域，就直接抛异常，整个在场层不启动。不靠文档里写『请注意隐私』。
条数从契约读，不写死 —— 契约加一条，闸门自动多检一条。
"""
import contract


class ScopeRejected(Exception):
    pass


def defaults():
    return dict(contract.ref("self#capture_scope.defaults"))


def build_scope(condition_results, region):
    """condition_results: 必须覆盖 required_conditions 全部 id 的 {id: bool}，当前为 C1-C4"""
    spec = contract.ref("self#capture_scope")
    required = spec["required_conditions"]
    missing = [c["id"] for c in required if c["id"] not in condition_results]
    if missing:
        raise ScopeRejected("条件结果缺失: %s" % missing)
    rejected = [c for c in required if not condition_results[c["id"]]]
    if rejected:
        raise ScopeRejected("准入条件未满足（检查项 %s），在场层不启动: %s" %
                            ("/".join(c["id"] for c in required),
                             "; ".join("%s=%s" % (c["id"], c["text"]) for c in rejected)))
    if not region:
        raise ScopeRejected("未显式指定游戏窗口区域，拒绝出帧（默认 region 为空）")

    d = defaults()
    return {
        "scope_id": "scope_v8_fixture_01",
        "region": region,
        "conditions": {c["id"]: bool(condition_results[c["id"]]) for c in required},
        "persist_frames": d["persist_frames"],
        "record_audio": d["record_audio"],
        "audio_enabled": d["audio_enabled"],
        "retention_seconds": d["retention_seconds"],
        "excluded_surfaces": list(d["excluded_surfaces"]),
        "mode": "fixture",
        "note": "fixture 模式不接触真实屏幕；live 模式需用户逐项授权后才允许实现",
    }
