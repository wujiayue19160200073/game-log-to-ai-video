# -*- coding: utf-8 -*-
"""在场层契约加载 + 引用路径解析。

这是 V7 A39（路径可解析 / 静默失效检测器）在 V8 的实例：
契约里任何 `v7#a.b.c` / `self#a.b.c` 取不到值，必须在生成产物之前就 FAIL，
而不是让下游拿到 None 继续跑。
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
V8_ROOT = os.path.dirname(os.path.dirname(HERE))  # presence -> demo -> V8
SELF_PATH = os.path.join(V8_ROOT, "02_presence_contract.json")

_CACHE = {}


def _load(path):
    path = os.path.abspath(path)
    if path not in _CACHE:
        with open(path, "r", encoding="utf-8") as fh:
            _CACHE[path] = json.load(fh)
    return _CACHE[path]


def self_contract():
    return _load(SELF_PATH)


def v7_contract():
    rel = self_contract()["_meta"]["v7_contract"]
    return _load(os.path.join(V8_ROOT, rel))


def v5_frames():
    rel = self_contract()["_meta"]["v5_frames"]
    return _load(os.path.join(V8_ROOT, rel))


def session_fixture():
    path = os.path.join(V8_ROOT, "demo", "fixtures", "player_session.json")
    return _load(path)


def resolve(ref):
    """把 'v7#L1_facts.canon_events' 解析成 (ok, value, err)。"""
    if "#" not in ref:
        return False, None, "缺少 alias# 前缀: %s" % ref
    alias, path = ref.split("#", 1)
    if alias == "v7":
        root = v7_contract()
    elif alias == "self":
        root = self_contract()
    else:
        return False, None, "未知 alias: %s" % alias
    cur = root
    for seg in path.split("."):
        if not isinstance(cur, dict) or seg not in cur:
            return False, None, "路径断裂于 %r（%s）" % (seg, path)
        cur = cur[seg]
    return True, cur, None


_UNSET = object()   # 不能用 None 当哨兵：契约里存在值为 null 的字段（如 defaults.region）


def collect_refs(node=_UNSET, prefix=""):
    """递归收集所有形如 alias#dot.path 的字符串值，返回 [(所在位置, ref)]。"""
    if node is _UNSET:
        node = self_contract()
    out = []
    if isinstance(node, dict):
        for key, val in node.items():
            out += collect_refs(val, (prefix + "." + key) if prefix else key)
    elif isinstance(node, list):
        for i, val in enumerate(node):
            out += collect_refs(val, "%s[%d]" % (prefix, i))
    elif isinstance(node, str) and "#" in node:
        head = node.split("#", 1)[0]
        if head in ("v7", "self"):
            out.append((prefix, node))
    return out


def resolve_all():
    """全量路径解析。返回 (passed, failed, not_executable, details)。"""
    refs = collect_refs()
    passed, failed, details = [], [], []
    if not refs:
        return [], [], ["契约内未收集到任何 ref，检查 _meta.ref_syntax 是否被误改"], []
    for where, ref in refs:
        ok, val, err = resolve(ref)
        item = {"where": where, "ref": ref, "ok": ok}
        if ok:
            item["value_kind"] = type(val).__name__
            passed.append(item)
        else:
            item["error"] = err
            failed.append(item)
        details.append(item)
    return passed, failed, [], details


def ref(ref_string):
    """便捷取值：解析失败直接抛异常，杜绝静默失效。"""
    ok, val, err = resolve(ref_string)
    if not ok:
        raise KeyError("ref 不可解析: %s -> %s" % (ref_string, err))
    return val
