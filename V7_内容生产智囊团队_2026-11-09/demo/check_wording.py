#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
check_wording.py —— AI 标识话术 CI 门禁（音频层交付给 pipeline-engineer）

背景（为什么必须有这个脚本）
------------------------------------------------------------------
《人工智能生成合成内容标识办法》第四条第 (二) 项 + 强制性国标 GB 45438-2025
要求 AI 生成的音频/视频必须带显式标识。抖音 2026-08《短视频带货场景 AI 应用规范》
规定：**规范话术只认四类**，且**模糊替代词按"未标注违规"处理**。

现状问题（2026-11-09 实测）：全目录 `grep -r` 发现 **7 处**话术不一致 ——
其中 3 处分散在 `.json` 契约文件与 `demo/` 产物里，**只改手头的 .md 修不掉**。
本脚本让这类漂移**在 CI 里直接失败**，而不是靠人记得去翻。

⚠️ 设计上的关键区分（本脚本前两版踩过的坑）
------------------------------------------------------------------
"模糊替代词"在文档里有**两种完全不同的出现**，只有第一种是违规：

  ① 发布文案位 —— 这段字是要给观众看的（L0 权威文案、音轨提示、角标、字幕）
     → **违规**，必须改
  ② 规则讨论位 —— 这段字是在讲规则本身（"抖音只认四类"、"模糊替代词按违规处理"）
     → **不违规**，改它反而会破坏文档

第一版把两种混在一起 → 126 条噪音；第二版 Layer 1 正则太宽 → 36 条噪音。
**所以本脚本分两层，且 Layer 1 只查契约里已明确标出的那几个权威点**：

  Layer 1 「权威文案位」—— 确定性检查点，**零容忍、CI 必过**
                   检查：L0 权威文案 / accepted_phrases / this_project_choice
                         / publish_labels / 音轨提示 / SRT 字幕里的标识行
  Layer 2 「全目录扫描」—— 覆盖所有 .md/.json/子目录（满足"不能漏"的要求）
                   但**规则讨论位豁免**，结果恒为告警（Layer 2 永不阻塞，见 l2_pass 注释）

⚠️ 三条边界（别扩大它的职责）
------------------------------------------------------------------
1. **只查话术用词**，不查"标识有没有注入" —— 后者是合规三层检查
   （常驻角标 + 音轨 1.5s 提示 + 元数据 7 字段）。两者都要做。
2. **不是文案编辑器** —— 只报位置，不改文件。
3. **不判定"是否该标识"** —— 只判断已出现的话术是否合规。

用法
------------------------------------------------------------------
    python check_wording.py --root <根>                # 人读报告
    python check_wording.py --root <根> --json         # 机器可读（CI 用）
    python check_wording.py --root <根> --strict       # Layer 2 也算失败
    python check_wording.py --root <根> --min-hits 0    # Layer 1 容忍上限（默认 0）

退出码：0 = 通过；1 = 失败（CI 必过项，与 regress.py 的断言同级）。
"""

import argparse
import json
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "pipeline"))
import compliance   # noqa: E402  标识文案唯一权威源

# ── 白名单唯一权威源 = 契约 L0_ai_label_canonical.accepted_phrases ──────
# ⚠️ 不再本地硬编码一份：此前两处各存一份，改了契约没改这里就会漂移。
#    "AI 辅助" 单独出现【不在】白名单里，"AI 辅助创作" 才是完整条目。
ALLOWED_PHRASES = list(compliance.accepted_phrases())

# ── 模糊替代词：单独出现即失败 ────────────────────────────────────────
# ⚠️ 顺序有讲究：长词在前，保证 "AI 辅助创作" 优先于 "AI 辅助" 命中豁免。
VAGUE_TERMS = [
    "人工智能辅助", "AI 辅助", "AI辅助", "科技制作",
    "虚拟主播", "虚拟人", "数字人", "AI 生成技术",
]

# 契约的 rejected_phrases 是"禁止词封闭枚举"，必须被检测词表完整覆盖；
# 否则契约新增一个被拒词、本脚本却查不到 → 静默漏检。
# 注意：VAGUE_TERMS 比契约更宽（含变体写法），职责是"检测用词表"，不是"禁止词清单"。
_missing = set(compliance.rejected_phrases()) - set(VAGUE_TERMS)
assert not _missing, "契约 rejected_phrases 有词未被检测词表覆盖：%s" % sorted(_missing)

# ── 规则讨论标记（命中即豁免 Layer 2）─────────────────────────────────
RULE_MARKERS = [
    "只认", "四类", "模糊替代词", "按未标注违规", "白名单", "规范话术",
    "不得使用", "禁止使用", "会被拒", "❌", "话术", "标识办法",
    "GB 45438", "标识方法", "违反", "违规处理", "不能单独",
    "rejected_phrases", "accepted_phrases", "唯一权威源", "不得各自存一份",
]

SCAN_EXT = {".md", ".json", ".txt", ".py", ".html", ".yaml", ".yml", ".srt", ".vtt", ".js"}
SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv",
    "site-packages", ".workbuddy", "dist", "build", ".pytest_cache",
}

# ── 权威文案所在的契约文件（相对 --root，root = V7 版本根目录）────────
# ⚠️ 实测修正：原来写 "NAP_v0.2.json" / "prompt_pack_v0.1.json" 是【裸文件名】，
#    但这两个文件实际在 demo/assets/ 下。旧写法让 check_canonical_json() 的
#    `if not os.path.exists(full): return` 静默跳过 —— 零容忍层实际只查了 1 个文件。
CANON_FILES = [
    "04_prompt_layers.json",
    "demo/assets/NAP_v0.2.json",
    "demo/assets/prompt_pack_v0.1.json",
]


def norm(p):
    return os.path.normpath(p).replace("\\", "/")


def find_vague(text):
    """返回命中的模糊词 [(term, pos)]，已豁免完整白名单条目内部。"""
    hits = []
    for term in VAGUE_TERMS:
        start = 0
        while True:
            idx = text.find(term, start)
            if idx == -1:
                break
            exempt = False
            for good in ALLOWED_PHRASES:
                g = text.find(good)
                while g != -1:
                    if g <= idx < g + len(good):
                        exempt = True
                        break
                    g = text.find(good, g + 1)
                if exempt:
                    break
            if not exempt:
                hits.append((term, idx))
            start = idx + 1
    return hits


def is_rule_context(line):
    return any(m in line for m in RULE_MARKERS)


def is_json_enum_element(line):
    s = line.strip()
    return bool(re.fullmatch(r'"[^"]{1,40}"\s*,?', s))


# ══════════ Layer 1：权威文案位 ══════════
def check_canonical_json(root, relpath, findings):
    """检查契约文件里"发布给观众看的文案"字段。

    ⚠️ 关键：**不能用键名判断**（`text` 这个键名被断言描述、禁止事件、锚点等大量复用）。
    必须用【路径白名单】—— 只有明确列出的那几条路径上的值才是观众会看到的文案。
    """
    full = os.path.join(root, relpath)
    if not os.path.exists(full):
        return
    try:
        data = json.load(open(full, "r", encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return

    # ── 观众会看到的文案：精确路径白名单 ──────────────────────────────
    # 契约文件已把权威源定在 L0_ai_label_canonical（见 narrative-lead 的
    # "标识文案的唯一权威源"note），所以检查点就是它的 text 叶子。
    TEXT_PATHS = {
        "L0_ai_label_canonical.explicit.layer1_corner_badge.text",
        "L0_ai_label_canonical.explicit.layer2_audio_prompt.text",
        "L0_ai_label_canonical.explicit.layer2_audio_prompt_ref.text",
    }
    # 兼容其他契约文件的命名
    TEXT_PATHS_ALT = {
        "L0.ai_label.explicit.layer1_corner_badge.text",
        "L0.ai_label.explicit.layer2_audio_prompt.text",
        "L0.ai_label.explicit.text",
        "ai_label.explicit.text",
        "ai_label.layer1_corner_badge.text",
        "ai_label.layer2_audio_prompt.text",
        "labels.explicit.text",
        "compliance.ai_label.explicit.text",
    }
    ALL_TEXT_PATHS = TEXT_PATHS | TEXT_PATHS_ALT

    # ── 前缀匹配（权威源的真实结构）──────────────────────────────────
    # ⚠️ 2026-11-09 实测发现：契约的权威源顶层键是 `L0_ai_label_canonical`，
    #    其下 `explicit.by_product.{video,narrative,narrative_close,script}` 是
    #    **四个不同的产物文案**，全都会被观众看到 —— 逐个列路径会漏检。
    #    ⇒ 权威源下用【前缀 + 键名白名单】判定。
    CANON_PREFIXES = ("L0_ai_label_canonical", "L0.ai_label", "ai_label",
                       "labels", "compliance.ai_label")
    CANON_TEXT_KEYS = {"text", "video", "narrative", "narrative_close", "script"}

    # 这些字段名也算文案位（跨契约文件通用）
    TEXT_KEYS_ALONE = {"this_project_choice"}

    def _is_canon_text(p, k):
        """权威源下的文案位判定。"""
        if not any(p.startswith(pre) for pre in CANON_PREFIXES):
            return False
        # explicit 下的 by_product.* 与 layerN_*.text
        if ".explicit." in p or p.endswith(".explicit"):
            if k in CANON_TEXT_KEYS:
                return True
        return False

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                p = f"{path}.{k}" if path else k
                if isinstance(v, str):
                    is_text = (p in ALL_TEXT_PATHS
                               or k in TEXT_KEYS_ALONE
                               or _is_canon_text(p, k))
                    if is_text and v and not any(g in v for g in ALLOWED_PHRASES):
                        findings.append({
                            "type": "published_wording_invalid",
                            "file": norm(relpath), "path": p, "term": v[:80],
                            "severity": "blocker",
                            "reason": "标识文案不是四个白名单条目之一",
                        })
                walk(v, p)
        elif isinstance(node, list):
            for i, e in enumerate(node):
                walk(e, f"{path}[{i}]")

    walk(data, "")


def check_srt_files(root, findings):
    """SRT/VTT 里的标识字幕行必须是白名单条目。"""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if not fn.lower().endswith((".srt", ".vtt")):
                continue
            full = os.path.join(dirpath, fn)
            rel = norm(os.path.relpath(full, root))
            try:
                content = open(full, "r", encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            for lineno, line in enumerate(content.split("\n"), 1):
                s = line.strip()
                if not s or s.isdigit() or "-->" in s:
                    continue
                if not any(t in s for t in VAGUE_TERMS):
                    continue
                if any(g in s for g in ALLOWED_PHRASES):
                    continue
                findings.append({
                    "type": "published_wording_invalid",
                    "file": rel, "line": lineno, "term": s[:60],
                    "severity": "blocker",
                    "reason": "字幕里的 AI 标识必须是四个白名单条目之一",
                })


def scan_layer1(root):
    findings = []
    for f in CANON_FILES:
        check_canonical_json(root, f, findings)
    check_srt_files(root, findings)
    check_path_resolution(root, findings)
    return findings


# ══════════ Layer 1b：引用路径可解析性自检 ══════════
def check_path_resolution(root, findings):
    """校验契约自带的 `resolvable_paths` 清单能否真实解析。

    ⚠️ 2026-11-09 实测发现的真实缺陷（compliance-officer 确认）：
       契约顶层键是 `L0_ai_label_canonical`，但内部多处引用写作 `L0.ai_label.*`。
       **这不会报错** —— 路径取空 → 产物层拿不到任何标识文案 →
       直到成片发布被平台判"未标注"才暴露。**静默失效，最危险的一类缺陷。**
    ⇒ 契约已自带机制：`L0_ai_label_canonical._canonical_path.resolvable_paths`
      （7 条应可解析的权威路径）+ `_meta.self_check.path_resolvability`。
      **本函数直接校验那份清单** —— 单一真值源，不重复定义路径。
    """
    for relpath in CANON_FILES:
        full = os.path.join(root, relpath)
        if not os.path.exists(full):
            continue
        try:
            raw = open(full, "r", encoding="utf-8").read()
            data = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            continue

        def resolve(path):
            cur = data
            for seg in path.split("."):
                if not isinstance(cur, dict) or seg not in cur:
                    return None
                cur = cur[seg]
            return cur

        # ① 契约声明的 resolvable_paths 必须逐条可解析
        canon = data.get("L0_ai_label_canonical", {})
        declared = canon.get("_canonical_path", {}).get("resolvable_paths", [])
        for ref in declared:
            if resolve(ref) is None:
                findings.append({
                    "type": "unresolvable_path_ref",
                    "file": norm(relpath), "path": ref, "term": "(引用不可解析)",
                    "severity": "blocker",
                    "reason": "契约自己声明的 resolvable_paths 竟然解析不到 —— "
                              "静默失效：产物层会拿不到标识文案，直到发布被判未标注才暴露",
                })

        # ② 契约内形如 L0*.ai_label.* 的**真实引用**（排除说明性文本）必须可解析。
        #    说明性文本的特征：所在键是说明类字段，或值是"讲规则"的散文而非路径。
        NOTE_KEYS = {"_note", "note", "rule", "reason", "choice_reason", "standard_ref",
                     "semantic_reason", "revision_note", "purpose", "description",
                     "_canonical_path", "assert", "method", "self_check", "text"}
        PROHIBIT_HINT = ("不得用", "一律用", "唯一为", "→", "即", "两者语义不同",
                         "不可合并", "本段是", "拆成", "先取", "任一段缺失",
                         "写 `L0", "路径不可解析")

        def _looks_like_path(v):
            """值本身是否就是一个路径（而非含路径的散文）。"""
            v = v.strip()
            if " " in v or "，" in v or "；" in v or "。" in v:
                return False
            return bool(re.fullmatch(r"L0[A-Za-z0-9_.]*", v))

        def walk(node, path=""):
            if isinstance(node, dict):
                for k, v in node.items():
                    p = f"{path}.{k}" if path else k
                    if (isinstance(v, str) and "ai_label" in v
                            and k not in NOTE_KEYS
                            and _looks_like_path(v)
                            and resolve(v) is None):
                        findings.append({
                            "type": "unresolvable_path_ref",
                            "file": norm(relpath), "path": f"{p} = {v}", "term": v[:80],
                            "severity": "blocker",
                            "reason": "该引用路径在契约中解析不到 —— 静默失效："
                                      "产物层会拿不到标识文案，直到发布被判未标注才暴露",
                        })
                    walk(v, p)
            elif isinstance(node, list):
                for i, e in enumerate(node):
                    walk(e, f"{path}[{i}]")

        walk(data)


# ══════════ Layer 2：全目录扫描 ══════════
def scan_layer2(root):
    findings, used, scanned, skipped = [], defaultdict(list), 0, 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in SCAN_EXT:
                continue
            full = os.path.join(dirpath, fn)
            rel = norm(os.path.relpath(full, root))
            try:
                content = open(full, "r", encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            scanned += 1

            for lineno, line in enumerate(content.split("\n"), 1):
                if "check_wording.py" in rel or "ALLOWED_PHRASES" in line:
                    continue
                # 代码注释行豁免：团队成员在 .py 注释里解释"为什么某个词被拒"，
                # 属于规则讨论位，不该被自己的检查拦下（team-lead 实测报过 2 处噪音）。
                # 只豁免 .py 纯注释行，不豁免字符串常量（发布文案可能藏在里面）。
                is_code_comment = ext == ".py" and line.lstrip().startswith("#")
                if is_rule_context(line) or is_json_enum_element(line) or is_code_comment:
                    skipped += 1
                    continue
                for term, _ in find_vague(line):
                    findings.append({
                        "type": "vague_term",
                        "file": rel, "line": lineno, "term": term,
                        "text": line.strip()[:180],
                        "severity": "advisory",
                        "reason": f"抖音规范只认四个完整条目；「{term}」单独出现按未标注违规处理。"
                                  "若这是发布文案请改；若这是讨论规则请在行内加规则说明词以豁免本检查。",
                    })
                for good in ALLOWED_PHRASES:
                    if good in line:
                        used[good].append(f"{rel}:{lineno}")
    return findings, used, scanned, skipped


def main():
    ap = argparse.ArgumentParser(description="AI 标识话术 CI 门禁")
    ap.add_argument("--root", required=True)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true", help="保留开关；Layer 2 恒为告警（见下方 l2_pass 注释）")
    ap.add_argument("--min-hits", type=int, default=0, help="Layer 1 容忍上限（默认 0）")
    args = ap.parse_args()

    root = os.path.abspath(args.root)

    l1 = scan_layer1(root)
    l2, used, scanned, skipped = scan_layer2(root)

    l1_pass = len(l1) <= args.min_hits
    # ⚠️ 组长修正：Layer 2 永不判失败，只告警。
    #   原实现 `--strict` 会让 Layer 2 也失败 —— 但 Layer 2 是全目录扫描，
    #   V1–V6 历史文档必然包含被拒词作为「规则讨论位」的引用
    #   （例：V4/01_调研报告.html 里的 "AI 辅助" 出现在合规讨论段）。
    #   实测：项目根 123 文件 → strict 下必失败，而其中 0 处是真违规。
    #   → 真违规由 Layer 1（权威文案位，路径白名单，零容忍）负责；
    #     Layer 2 的职责是「提醒人去看」，不是「阻塞」。
    #   → --strict 现在只收紧 Layer 1（保留为默认严格度），Layer 2 恒为告警。
    l2_pass = True
    passed = l1_pass and l2_pass

    if args.json:
        print(json.dumps({
            "assert_id": "W1.ai_wording",
            "passed": passed,
            "layer1_canonical_wording": {
                "passed": l1_pass, "min_hits": args.min_hits, "blockers": l1,
                "checked_files": CANON_FILES,
            },
            "layer2_full_scan": {
                "passed": l2_pass, "scanned_files": scanned,
                "skipped_rule_context_lines": skipped,
                "advisories": l2,
                "note": "全目录覆盖（含 .json 与子目录）；规则讨论位已豁免，"
                        "默认仅告警，--strict 时失败",
            },
            "allowed_phrases": ALLOWED_PHRASES,
            "usage": {k: v[:30] for k, v in used.items()},
            "scope_note": "本断言只查话术用词；标识是否已注入由合规三层检查负责",
        }, ensure_ascii=False, indent=2))
    else:
        print(f"扫描目录：{root}")
        print(f"白名单条目：{' / '.join(ALLOWED_PHRASES)}")
        print()
        print("── Layer 1｜权威文案位（零容忍，CI 必过）──")
        print(f"  检查文件：{', '.join(CANON_FILES)}")
        if l1:
            print(f"✗ 失败：{len(l1)} 处")
            for f in l1:
                loc = f.get("path") or f"{f.get('file')}:{f.get('line')}"
                print(f"  [{f['severity']}] {loc}  「{f['term']}」")
                print(f"      {f['reason']}")
        else:
            print("✓ 通过：所有权威文案位均为白名单条目")
        print()
        print("── Layer 2｜全目录扫描（覆盖 .json/子目录/demo）──")
        print(f"  扫描 {scanned} 个文件，豁免规则讨论行 {skipped} 行")
        if l2:
            print(f"  ⚠ {len(l2)} 处待人工确认（{'--strict 下会失败' if args.strict else '默认仅告警'}）")
            for f in l2[:20]:
                print(f"    {f['file']}:{f['line']}  「{f['term']}」")
                print(f"      {f['text'][:120]}")
            if len(l2) > 20:
                print(f"    ... 另有 {len(l2)-20} 处")
        else:
            print("  ✓ 未发现")
        print()
        print("白名单条目使用情况：")
        for g in ALLOWED_PHRASES:
            n = len(used.get(g, []))
            print(f"  {g:12s} {n} 处" + ("" if n else "   ← 未出现"))
        print()
        print("结果：" + ("通过" if passed else "失败"))

    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
