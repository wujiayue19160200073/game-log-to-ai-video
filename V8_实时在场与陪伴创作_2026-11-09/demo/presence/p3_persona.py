# -*- coding: utf-8 -*-
"""P3 人格与互动。

人设不是新写的角色卡，而是从 V7 契约 L2_personas 读出来的既有资产。
陪伴模型只负责『怎么说』；阈值、禁用词、被禁断言全部从契约读，不在本文件硬编码
—— 改了 V7 契约，这里的校验自动跟随（构造性保证）。
"""
import contract


def validate_turn(text):
    """按 V7 hard_invariants + banned_claims 校验一句话，返回违规列表。"""
    violations = []
    for inv in contract.ref("v7#L2_personas.schema.hard_invariants"):
        kind = inv.get("assert_type")
        if kind == "char_limit" and len(text) > inv["threshold"]:
            violations.append("句长 %d > %d（%s）" %
                              (len(text), inv["threshold"], inv["text"]))
        elif kind == "forbidden_word":
            for word in inv["wordlist"]:
                if word in text:
                    violations.append("命中禁用词 %r（%s）" % (word, inv["text"]))
    for claim in contract.ref("v7#L2_personas.schema.banned_claims"):
        head = claim["claim"].split("：")[0].strip()
        if head and head in text:
            violations.append("复述了被禁性格断言 %r（%s）" % (head, claim["reason"]))
    return violations


def companion_turns(confirmed, observations, n_turns=3):
    """生成陪伴话术。前两轮绑定玩家确认的高光，第三轮是纯闲聊（不产生事实）。"""
    style = contract.ref("v7#L2_personas.schema.voice_style")["hanqi"]
    max_chars = style["max_line_chars"]
    d_by_frame = {}
    for o in observations:
        if o["vdx"] == "D":
            d_by_frame.setdefault(o["frame_id"], []).append(o)

    turns = []

    def add(text, contributed, source):
        assert len(text) <= max_chars, "模板越界: %s" % text
        assert not validate_turn(text), "模板违反人格契约: %s / %s" % (text, validate_turn(text))
        turns.append({
            "turn_id": "t%02d" % (len(turns) + 1),
            "text": text,
            "persona_ref": "v7#L2_personas",
            "voice_style_habit": style["habit"],
            "contributed_event": contributed,
            "source": source,
            "violations": validate_turn(text),
        })

    for cand in confirmed[:2]:
        obs = d_by_frame.get(cand["frame_id"], [])
        if obs:
            field = obs[0]["field"].replace("state_change.", "")
            text = "%s变了。" % field
        else:
            text = "这一幕记下了。"
        if len(text) > max_chars:
            text = "记下了。"
        add(text, True, "player_confirmed_highlight:%s" % cand["candidate_id"])

    while len(turns) < n_turns:
        add("雪还没停。", False, "idle_chat")

    return turns
