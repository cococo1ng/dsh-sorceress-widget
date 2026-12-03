# -*- coding: utf-8 -*-
"""生成 data/tarot-domain.json：逐张的方向要点（love / career）与 Yes/Maybe/No 倾向。

数据来源
--------
- 倾向（yes/no）与领域维度口径取自 **Deckaura tarot card meanings** 数据集
  （Hugging Face `Blacik/deckaura-tarot-card-meanings`，License: MIT，
   DOI 10.5281/zenodo.19475329，RWS 传统 78 张，字段 love_meaning / career_meaning / yes_or_no）。
- 78 条 yes/no 原样内联进本脚本（不联网也能重建）；love / career 按该数据集的英文条目
  精简成中文短句 —— 一栏一句、六个字上下，直接塞进逐牌段，不改成整段说教。
- 大牌逐张写；小牌按花色给通用要点（56 张逐张写会变成复读，反而更假）。

    python tools/gen_domain.py
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "tarot-domain.json")

# 英文牌名 → deck.json 的 id（deck.json 里只有中文名，没存英文）
MAJOR_EN = [
    "The Fool", "The Magician", "The High Priestess", "The Empress", "The Emperor", "The Hierophant",
    "The Lovers", "The Chariot", "Strength", "The Hermit", "Wheel of Fortune", "Justice",
    "The Hanged Man", "Death", "Temperance", "The Devil", "The Tower", "The Star", "The Moon",
    "The Sun", "Judgement", "The World",
]
SUIT_EN = {"Wands": "wands", "Cups": "cups", "Swords": "swords", "Pentacles": "pentacles"}
RANK_EN = {
    "Ace": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5, "Six": 6, "Seven": 7, "Eight": 8,
    "Nine": 9, "Ten": 10, "Page": 11, "Knight": 12, "Queen": 13, "King": 14,
}

# Deckaura 的 yes_or_no 原样（78 条）
YES_NO = """
The Fool=Yes The Magician=Yes The High Priestess=Yes The Empress=Yes The Emperor=Yes The Hierophant=Yes
The Lovers=Yes The Chariot=Yes Strength=Yes The Hermit=Maybe Wheel of Fortune=Yes Justice=Yes
The Hanged Man=Maybe Death=Maybe Temperance=Yes The Devil=No The Tower=No The Star=Yes The Moon=Maybe
The Sun=Yes Judgement=Yes The World=Yes
Ace of Wands=Yes Two of Wands=Yes Three of Wands=Yes Four of Wands=Yes Five of Wands=No Six of Wands=Yes
Seven of Wands=Maybe Eight of Wands=Yes Nine of Wands=Maybe Ten of Wands=No
Page of Wands=Yes Knight of Wands=Yes Queen of Wands=Yes King of Wands=Yes
Ace of Cups=Yes Two of Cups=Yes Three of Cups=Yes Four of Cups=No Five of Cups=No Six of Cups=Yes
Seven of Cups=Maybe Eight of Cups=Maybe Nine of Cups=Yes Ten of Cups=Yes
Page of Cups=Yes Knight of Cups=Yes Queen of Cups=Yes King of Cups=Yes
Ace of Swords=Yes Two of Swords=Maybe Three of Swords=No Four of Swords=Maybe Five of Swords=No
Six of Swords=Yes Seven of Swords=No Eight of Swords=No Nine of Swords=No Ten of Swords=No
Page of Swords=Yes Knight of Swords=Yes Queen of Swords=Yes King of Swords=Yes
Ace of Pentacles=Yes Two of Pentacles=Maybe Three of Pentacles=Yes Four of Pentacles=Maybe
Five of Pentacles=No Six of Pentacles=Yes Seven of Pentacles=Maybe Eight of Pentacles=Yes
Nine of Pentacles=Yes Ten of Pentacles=Yes
Page of Pentacles=Yes Knight of Pentacles=Yes Queen of Pentacles=Yes King of Pentacles=Yes
"""

# 大牌：love / career 各一句（按 Deckaura 的 love_meaning / career_meaning 精简译写）
MAJOR_ZH = {
    "major-00": {"love": "新的心动，说走就走", "career": "新路子，先迈出一步"},
    "major-01": {"love": "有吸引力，敢主动开口", "career": "手上的活变成机会"},
    "major-02": {"love": "没说出口的那点感觉", "career": "凭直觉，也留一手"},
    "major-03": {"love": "被照顾、被滋养", "career": "慢慢养出来的成果"},
    "major-04": {"love": "有担当的稳定", "career": "主管位，要拍板"},
    "major-05": {"love": "承诺与名分", "career": "体系里的位置，找个带你的"},
    "major-06": {"love": "契合，但要选一边", "career": "重要的合作，得取舍"},
    "major-07": {"love": "主动推进，别拖着", "career": "有野心，冲一段"},
    "major-08": {"love": "耐心压住脾气", "career": "扛得住，慢慢磨"},
    "major-09": {"love": "先弄清自己要什么", "career": "独自钻研，先把方向想清"},
    "major-10": {"love": "时机自己在转", "career": "行情变了，机会来得突然"},
    "major-11": {"love": "公平对等，账要算清", "career": "合约与合规，讲道理"},
    "major-12": {"love": "先停一停，换个视角", "career": "暂停，换个干法"},
    "major-13": {"love": "旧的那一段要结束", "career": "收尾与转型"},
    "major-14": {"love": "磨合节奏", "career": "工作与生活要平衡"},
    "major-15": {"love": "上瘾式的依赖", "career": "被利益捆住，走不掉"},
    "major-16": {"love": "一次掀翻，藏不住了", "career": "突然的变动，推倒重建"},
    "major-17": {"love": "疗愈，有盼头", "career": "灵感来了，想做理想的活"},
    "major-18": {"love": "猜疑，看不清对方", "career": "信息不明，靠直觉走"},
    "major-19": {"love": "明朗坦荡，不藏了", "career": "成果被人看见"},
    "major-20": {"love": "旧账要算，或再来一次", "career": "重要决定，重新评估"},
    "major-21": {"love": "一段圆满，告一段落", "career": "阶段性完成"},
}

# 小牌：按花色给（逐张写 56 条会变成复读）
SUIT_ZH = {
    "wands": {"love": "热度与冲动", "career": "动力与推进"},
    "cups": {"love": "情绪与亲密", "career": "人际与感受"},
    "swords": {"love": "沟通与争执", "career": "判断与冲突"},
    "pentacles": {"love": "现实条件：钱、房子、日子", "career": "实收与资源"},
}


def en_to_id(name):
    if name in MAJOR_EN:
        return "major-%02d" % MAJOR_EN.index(name)
    parts = name.split(" of ")
    if len(parts) == 2 and parts[1] in SUIT_EN and parts[0] in RANK_EN:
        return "%s-%02d" % (SUIT_EN[parts[1]], RANK_EN[parts[0]])
    raise SystemExit("认不出的牌名：%s" % name)


def main():
    # 牌名里有空格（The Hanged Man / Ace of Wands），不能按空格切，按「= 值」匹配
    pairs = re.findall(r"([A-Za-z][A-Za-z ]*?)\s*=\s*(Yes|No|Maybe)", YES_NO)
    yes_no = {}
    for name, val in pairs:
        yes_no[en_to_id(name.strip())] = val.strip()

    # 78 张全覆盖校验
    expect = set(["major-%02d" % i for i in range(22)])
    for suit in SUIT_EN.values():
        expect |= {"%s-%02d" % (suit, i) for i in range(1, 15)}
    missing = expect - set(yes_no)
    extra = set(yes_no) - expect
    if missing or extra:
        raise SystemExit("yes/no 表不全：缺 %s / 多 %s" % (sorted(missing), sorted(extra)))
    if set(MAJOR_ZH) != set(["major-%02d" % i for i in range(22)]):
        raise SystemExit("大牌领域表不全或多了")

    out = {
        "dataVersion": "2026-12-02",
        "source": {
            "name": "Deckaura tarot card meanings",
            "url": "https://huggingface.co/datasets/Blacik/deckaura-tarot-card-meanings",
            "doi": "10.5281/zenodo.19475329",
            "license": "MIT",
            "note": "yes_or_no 逐张原样；love / career 按其 love_meaning / career_meaning 精简译写",
        },
        "yesNo": yes_no,
        "domain": dict(MAJOR_ZH, **SUIT_ZH),
        "domainScope": {
            "major": "按牌 id 精确取",
            "minor": "按花色取（wands / cups / swords / pentacles）",
        },
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps({"file": OUT, "kb": round(os.path.getsize(OUT) / 1024, 1),
                      "yes": list(yes_no.values()).count("Yes"),
                      "maybe": list(yes_no.values()).count("Maybe"),
                      "no": list(yes_no.values()).count("No")}, ensure_ascii=False))


if __name__ == "__main__":
    main()

