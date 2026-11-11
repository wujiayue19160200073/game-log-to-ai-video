# -*- coding: utf-8 -*-
"""
合规标识文案的**唯一读取入口**。

R-B（单一 owner）规则在代码层的实现：
  标识文案的权威源是 `04_prompt_layers.json` 的 `L0_ai_label_canonical`；
  **管线任何位置都不得硬编码标识文案**，一律经本模块读取。

为什么必须是代码层而不是文档层：
  本轮实测出现过一次真实复发 —— `products.py` 与 `video.py` 各自硬编码了
  「本片由 AI 辅助制作 …」，而这个说法不在白名单内（"AI 辅助" 单独出现即失败）。
  更糟的是：**产物被修好了，代码里的硬编码还在**，下次跑管线就会原样复现。
  这正是 "改了产物没改源头" 的典型复发，文档层的规则拦不住它。

用法：
    from compliance import badge_text, audio_prompt, product_label, publish_labels
"""
import json
import os

#: 契约权威表路径（V7 根目录，不在 demo/ 内 —— 路径错是本轮真实发生过的事故）
CONTRACT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "04_prompt_layers.json",
)

_CACHE = None


def contract():
    """加载契约权威表（带缓存）。"""
    global _CACHE
    if _CACHE is None:
        with open(CONTRACT_PATH, "r", encoding="utf-8") as f:
            _CACHE = json.load(f)
    return _CACHE


def l0():
    """L0 标识文案权威段。"""
    return contract()["L0_ai_label_canonical"]


def badge_text():
    """画面角标文案（layer1）—— 白名单词。"""
    return l0()["explicit"]["layer1_corner_badge"]["text"]


def audio_prompt():
    """音轨语音提示文案（layer2）—— 白名单词。"""
    return l0()["explicit"]["layer2_audio_prompt"]["text"]


def product_label(kind):
    """按产物类型取标识文案。

    kind: video / narrative / script
    ⚠️ 四种文案的语义不同（"本视频由 AI 生成" vs "本视频配音由 AI 合成"），
       **硬合并会写出"本视频配音由 AI 生成"这种语义错误的话**——所以按 key 取，不做拼接。
    """
    return l0()["explicit"]["by_product"][kind]


def narrative_close():
    """小说文末的完整声明。"""
    return l0()["explicit"]["by_product"]["narrative_close"]


def publish_labels():
    """平台发布页必选标签（6 类必选里本项目必选的两项）。"""
    return list(l0()["publish_labels"]["required"])


def accepted_phrases():
    """白名单（供 check_wording 复用，避免两处各存一份）。"""
    return list(l0()["accepted_phrases"])


def rejected_phrases():
    """禁止词（封闭枚举，只禁列举项）。"""
    return list(l0()["rejected_phrases"])


def this_project_choice():
    """本项目选定的表述 + 理由。"""
    return l0().get("this_project_choice"), l0().get("choice_reason")
