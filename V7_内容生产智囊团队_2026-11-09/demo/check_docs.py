#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
check_docs.py —— 文档层机械校验（跨成员文档一致性门禁）

为什么需要这个脚本（背景）
------------------------------------------------------------------
本项目已连续多轮出现"**跨成员字段/口径不一致**"，且这四处的共同形态是：
**两个 owner 各自按自己的理解写，静态文档查不出来，只能靠人读或临时比对发现。**

  1. 路径前缀不一致（8 处静默失效）
  2. `by_product` 键名集合不一致（5 vs 4）
  3. 判定语义在两份文档里自相矛盾
  4. 表格列数与表头不一致（手误）

本脚本把其中**可机判**的部分固化为 CI 门禁 —— 对应合规官提的三条断言
在**文档层**的对应物（2026-11-09 team-lead 编号裁决后按 owner 分段）：
  A39  契约引用路径可解析       → check_contract_refs（Layer 2，近似）
  A40  by_product 键名集合一致  → check_by_product_keys（Layer 2）
  A41  表格列数与表头一致       → check_table_columns（Layer 1，零容忍）
编号分段：A1–A38 内容正确性归 narrative-lead；A39–A41 结构完整性归 compliance-officer。
规格见 06_合规与自媒体分发.md §2.14。

设计原则（沿用本项目已确立的纪律）
------------------------------------------------------------------
1. **只报位置，不改文件**（与 check_wording.py 同风格）
2. **"未发现"不等于"通过"** —— 退出码 0 只代表本脚本覆盖的检查项没发现问题；
   报告里显式列出**本脚本不覆盖的范围**
3. **规则要落在会执行它的那一层** —— 文档层只能记录"为什么"，
   真正的执行必须在契约/代码层（见 §不覆盖的范围）

三条硬纪律（写进本脚本，因为它就是这三条的产物）
------------------------------------------------------------------
  ① **下结论前先打开上游文档核一遍** —— 本脚本只做机械比对，
     不做语义判断；语义必须人读
  ② **修正要落在"会被重新生成的源头"上，而不是落在产物上**
  ③ **改结构而非改措辞** —— 列数错位不是措辞问题，必须机检

用法
------------------------------------------------------------------
    python check_docs.py                    # 扫描本 V7 目录的 .md
    python check_docs.py --root <目录>      # 指定根目录
    python check_docs.py --json            # 机器可读
    python check_docs.py --strict          # Layer 2（跨文档）也算失败

退出码：0 = 通过；1 = 有 fail；2 = 用法错误
"""

import argparse
import json
import os
import re
import sys
from collections import defaultdict

# ── 扫描范围：V7 目录下的所有 .md（不含子目录里的历史 HTML）──────────────
MD_EXT = (".md",)
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv",
             "site-packages", ".workbuddy", "dist", "build"}

# ── 契约与产物文件（用于 Layer 2 跨文档比对）────────────────────────────
CONTRACT = "04_prompt_layers.json"
NAP = "demo/assets/NAP_v0.2.json"
PROMPT_PACK = "demo/assets/prompt_pack_v0.1.json"

# ══════════════════════════════════════════════════════════════════════
# Layer 1：单文档内部机检（零容忍，CI 必过）
# ══════════════════════════════════════════════════════════════════════

def _pipe_count(row):
    """A41：统计列分隔竖线，排除行内反引号代码里的合法内容竖线。

    实测两类误报都来自反引号内容：
      · `source: synthetic | cloned` 这类枚举分隔符
      · 规则描述里的 `` `|` `` 本身
    不排除的话，校验器会把**自己的规则说明**判成列数错误（本轮实测命中 2 处）。
    """
    return re.sub(r"`[^`]*`", "", row).count("|")


def check_table_columns(text, filename, findings):
    """A41：Markdown 表格的列数必须与表头一致。

    为什么值得机检：列数错位在 Markdown 里**不会报错**，只会静默错列渲染，
    人读时若不逐行数 pipe 根本发现不了 —— 本项目已因此出现多次手误。
    列分隔竖线由 _pipe_count 统计，单元格反引号代码内的竖线不计入。
    """
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        if not lines[i].lstrip().startswith("|"):
            i += 1
            continue
        blk = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            blk.append((i + 1, lines[i]))
            i += 1
        if len(blk) < 2:
            continue
        # 表头与分隔行
        hdr_line, hdr = blk[0][0], blk[0][1]
        sep_line, sep = blk[1][0], blk[1][1]
        n_hdr = _pipe_count(hdr)
        n_sep = _pipe_count(sep)
        if n_hdr != n_sep:
            findings.append({
                "layer": 1, "level": "fail", "file": filename, "line": hdr_line,
                "msg": f"表头 {n_hdr-1} 列与分隔行 {n_sep-1} 列不一致",
            })
            continue
        for ln, row in blk[2:]:
            n_row = _pipe_count(row)
            if n_row != n_hdr:
                findings.append({
                    "layer": 1, "level": "fail", "file": filename, "line": ln,
                    "msg": f"数据行 {n_row-1} 列 ≠ 表头 {n_hdr-1} 列",
                })


# 标题层级跳级 + 重复标题（机判，人读容易漏）
def check_headings(text, filename, findings):
    seen = defaultdict(int)
    prev_level = 0
    for i, line in enumerate(text.split("\n"), 1):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if not m:
            continue
        level = len(m.group(1))
        title = m.group(2).strip()
        seen[title] += 1
        if prev_level and level > prev_level + 1:
            findings.append({
                "layer": 1, "level": "fail", "file": filename, "line": i,
                "msg": f"标题层级从 h{prev_level} 跳到 h{level}：{title[:40]}",
            })
        prev_level = level
    for title, n in seen.items():
        if n > 1 and len(title) > 6:
            findings.append({
                "layer": 1, "level": "warn", "file": filename, "line": 0,
                "msg": f"标题重复 {n} 次：{title[:50]}",
            })


# 常见"旧值残留"模式：修正前后的数字同时出现 → 说明有段落没跟着改
STALE_PAIRS = [
    ("分母收窄 → N\\* 变大", "分子不变"),
    ("重试率下降 < 20%", "first_pass_rate"),
    ("两个可实测量", "四个量的分层"),
    ("¥205–255", "¥500–867"),
    ("18 条 tier 1", "21 条 tier 1"),
    ("8 人时", "8–12 人时"),
    ("60 秒（重试 5 次）", "58 秒"),
]


def check_stale_values(text, filename, findings):
    """修正过的旧表述若仍与新表述并存，说明有段落没跟着改。

    这正是本项目实际发生过的错误类型（修正了正文、标题/表格/交叉引用没跟着改）。
    """
    for old, new in STALE_PAIRS:
        if old in text and new in text:
            findings.append({
                "layer": 1, "level": "warn", "file": filename, "line": 0,
                "msg": f"旧表述与新表述并存：「{old}」与「{new}」—— 可能有段落未跟着修正",
            })


# 损坏字符（编码截断的痕迹）
def check_mojibake(text, filename, findings):
    n = text.count("�")
    if n:
        findings.append({
            "layer": 1, "level": "fail", "file": filename, "line": 0,
            "msg": f"含 {n} 个损坏字符 U+FFFD（写入时编码截断）",
        })


# ══════════════════════════════════════════════════════════════════════
# Layer 2：跨文档/契约机检（默认告警，--strict 才失败）
# ══════════════════════════════════════════════════════════════════════

def check_contract_refs(root, findings):
    """A39（文档层近似，与正式 detect 有差距）：契约里出现的 L0_ai_label_canonical.* 引用路径
    是否在契约自身的其它位置可解析。

    只检查**契约内部**的引用（其它文档的路径前缀问题由各 owner 自己的断言覆盖）。

    注意：本函数把契约 dump 成整串后正则扫全文，是**文档层近似**；A39 正式 detect
    只扫「可执行引用路径」字段的值（键名以 _ref / _path 结尾，或登记在
    _canonical_path.resolvable_paths 内），**不得扫全文字段**（_note / rule 含反面示例）。
    规格见 06_合规与自媒体分发.md §2.14。本函数按 Layer 2 告警处理，
    A39 的 CI 第一道门须由契约加载后的路径解析断言承担。
    """
    cpath = os.path.join(root, CONTRACT)
    if not os.path.exists(cpath):
        return
    try:
        d = json.load(open(cpath, encoding="utf-8"))
    except Exception as e:
        findings.append({"layer": 2, "level": "fail", "file": CONTRACT, "line": 0,
                         "msg": f"契约不可解析：{e}"})
        return

    blob = json.dumps(d, ensure_ascii=False)

    # 收集契约里所有出现过的点分路径键
    known = set()

    def walk(node, prefix=""):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{prefix}.{k}" if prefix else k)
        elif isinstance(node, list):
            for v in node:
                walk(v, prefix)
        else:
            known.add(prefix)
    walk(d)

    # 找出形如 L0_ai_label_canonical.xxx.yyy 的引用并尝试解析
    ref_re = re.compile(r"L0_ai_label_canonical((?:\.[A-Za-z0-9_一-鿿]+)+)")
    for m in ref_re.finditer(blob):
        full = "L0_ai_label_canonical" + m.group(1)
        if full in known:
            continue
        # 逐级剥离，找到最长的可解析前缀
        parts = full.split(".")
        ok_prefix = None
        for cut in range(len(parts) - 1, 0, -1):
            cand = ".".join(parts[:cut])
            if cand in known:
                ok_prefix = cand
                break
        findings.append({
            "layer": 2, "level": "warn", "file": CONTRACT, "line": 0,
            "msg": (f"引用路径不可解析：{full}"
                    + (f"（最长可解析前缀：{ok_prefix}）" if ok_prefix else "")),
        })


def check_by_product_keys(root, findings):
    """跨成员键名集合一致性（合规官提的 A40，文档层近似）：
    `by_product` 的键集合在各文件间必须相同。"""
    sets = {}
    for rel in (CONTRACT, NAP, PROMPT_PACK):
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        found = []

        def collect(node, key=None):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == "by_product" and isinstance(v, dict):
                        found.append(set(v.keys()))
                    collect(v, k)
            elif isinstance(node, list):
                for v in node:
                    collect(v, key)
        collect(d)
        if found:
            sets[rel] = found[0]
    if len(sets) < 2:
        return
    keys = list(sets)
    base = sets[keys[0]]
    for rel in keys[1:]:
        if sets[rel] != base:
            findings.append({
                "layer": 2, "level": "fail", "file": rel, "line": 0,
                "msg": (f"by_product 键名集合与 {keys[0]} 不一致："
                        f"多 {sorted(sets[rel]-base)} / 少 {sorted(base-sets[rel])}"),
            })


def check_scratch_files(root, findings):
    """归档目录里不应残留 _x.py / _tmp 之类的临时脚本。"""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if re.match(r"^_[A-Za-z0-9_]+\.py$", fn) or fn.startswith("tmp"):
                rel = os.path.relpath(os.path.join(dirpath, fn), root)
                findings.append({
                    "layer": 2, "level": "warn", "file": rel, "line": 0,
                    "msg": "疑似临时脚本，归档前应清理或归入正式位置",
                })


# ══════════════════════════════════════════════════════════════════════

def iter_md(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in sorted(filenames):
            if fn.lower().endswith(MD_EXT):
                yield os.path.join(dirpath, fn)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print(f"根目录不存在：{root}", file=sys.stderr)
        return 2

    findings = []
    n_files = 0
    for path in iter_md(root):
        rel = os.path.relpath(path, root)
        try:
            text = open(path, encoding="utf-8").read()
        except Exception as e:
            findings.append({"layer": 1, "level": "fail", "file": rel, "line": 0,
                             "msg": f"读取失败：{e}"})
            continue
        n_files += 1
        check_table_columns(text, rel, findings)
        check_headings(text, rel, findings)
        check_stale_values(text, rel, findings)
        check_mojibake(text, rel, findings)

    check_contract_refs(root, findings)
    check_by_product_keys(root, findings)
    check_scratch_files(root, findings)

    fails = [f for f in findings if f["level"] == "fail"]
    warns = [f for f in findings if f["level"] == "warn"]

    if args.json:
        print(json.dumps({
            "root": root, "files_scanned": n_files,
            "fail": fails, "warn": warns,
            "exit": 1 if (fails or (args.strict and warns)) else 0,
        }, ensure_ascii=False, indent=2))
        return 1 if (fails or (args.strict and warns)) else 0

    print(f"扫描根目录：{root}")
    print(f"扫描 {n_files} 个 .md 文件")
    print("")
    print("── Layer 1｜单文档机检（零容忍，CI 必过）──")
    if fails:
        for f in fails:
            loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            print(f"  ✗ {loc}  {f['msg']}")
    else:
        print("  ✓ 通过：表格列数 / 标题层级 / 损坏字符 全部合规")
    print("")
    print("── Layer 2｜跨文档与契约机检（默认仅告警，--strict 才失败）──")
    if warns:
        for f in warns:
            loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            print(f"  ⚠ {loc}  {f['msg']}")
    else:
        print("  ✓ 无告警")
    print("")
    print("本脚本**不覆盖**的范围（重要）：")
    print("  · 语义正确性 —— 文档说错但格式没错，本脚本查不出")
    print("  · 各成员交付物之间的字段语义一致性 —— 需各 owner 自己的断言")
    print("  · 契约字段的**跨文档**路径前缀 —— 需 A39 遍历全契约（含非 .md）")
    print("  · 真实产物是否与文档一致 —— 需 demo 实跑比对")
    print("  ⚠ '未发现'不等于'通过'：本脚本只覆盖上面列出的机械检查项。")
    return 1 if (fails or (args.strict and warns)) else 0


if __name__ == "__main__":
    sys.exit(main())
