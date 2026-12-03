"""编造聊天数据生成器：生成"小明/小红/摸鱼群"风格的假语料。

只产出编造数据，任何真实导出都不该出现在这个流程里。
用法：python -m tools.make_fixture_data --count 100000 --out fake_export.json
"""

from __future__ import annotations

import argparse
import json
import random

SENDERS = ["小明", "小红", "阿伟", "老王", "丽丽", "阿杰", "桃子"]
CONVERSATIONS = [("c-fake-1", "摸鱼群"), ("c-fake-2", "摸鱼二群"), ("c-fake-3", "周末约饭群")]

# 话题词库：每个话题配若干句式模板，保证生成文本有真实的词汇分布
TOPICS: list[tuple[str, list[str]]] = [
    (
        "奶茶",
        ["楼下新开的奶茶店排队好长", "芋泥波波奶茶真的绝", "下午茶拼单奶茶吗", "三分糖去冰是信仰"],
    ),
    ("加班", ["老板又画饼让加班", "连续加班一周人要没了", "加班费什么时候发", "今晚又得改方案"]),
    ("游戏", ["晚上八点开黑别鸽", "排位连跪心态崩了", "新出的游戏画质不错", "周末打通宵游戏吗"]),
    ("爬山", ["周六爬山走起", "西山那条线风景好", "登山杖已经买好了", "爬山回来腿酸三天"]),
    ("猫咪", ["我家猫又拆家了", "猫把沙发抓烂了", "给猫买了新玩具", "猫咪今天吐毛球"]),
    ("外卖", ["中午吃什么外卖", "黄焖鸡又涨价了", "外卖超时半小时", "拼单满减差一个人"]),
    ("健身", ["健身房年卡打折", "卧推终于上六十公斤", "下班一起去健身", "私教课有人拼吗"]),
    ("电影", ["新上映的科幻片口碑好", "周末看电影吗", "电影票越来越贵", "悬疑片结局反转绝了"]),
    ("火锅", ["周五火锅局约起", "这家火锅毛肚很新鲜", "微辣是最后的妥协", "火锅配冰粉yyds"]),
    ("旅行", ["国庆去哪里玩", "机票提前买便宜", "海边民宿订好了", "攻略做了三天三夜"]),
    ("数码", ["新手机续航顶一天", "机械键盘手感不错", "显示器要不要上4K", "耳机降噪真香"]),
    ("工作", ["周会又开了俩小时", "需求又改了第五版", "上线前再跑一遍测试", "文档写完记得归档"]),
]

FILLERS = [
    "哈哈哈",
    "确实",
    "可以的",
    "明天见",
    "收到",
    "好的",
    "下班了",
    "在忙回头聊",
    "笑死",
    "冲",
]


def generate_messages(count: int, seed: int = 42) -> list[dict]:
    """生成 count 条编造消息，按会话分组成导出格式。"""
    rng = random.Random(seed)
    per_conv: dict[tuple[str, str], list[dict]] = {conv: [] for conv in CONVERSATIONS}
    base_ts = 1718000000
    ts = base_ts
    for i in range(count):
        conv = CONVERSATIONS[rng.randrange(len(CONVERSATIONS))]
        topic, templates = TOPICS[rng.randrange(len(TOPICS))]
        if rng.random() < 0.15:
            text = rng.choice(FILLERS)
        else:
            text = rng.choice(templates)
            if rng.random() < 0.3:
                text += "，" + rng.choice(templates)
        per_conv[conv].append(
            {
                "id": f"fake-{i:07d}",
                "sender": rng.choice(SENDERS),
                "timestamp": ts,
                "text": f"[{topic}]" + text if rng.random() < 0.1 else text,
            }
        )
        ts += rng.randint(30, 240)
    return per_conv_to_exports(per_conv)


def per_conv_to_exports(per_conv: dict) -> list[dict]:
    exports = []
    for (conv_id, conv_name), messages in per_conv.items():
        exports.append(
            {
                "conversation": {"id": conv_id, "name": conv_name},
                "messages": sorted(messages, key=lambda m: m["timestamp"]),
            }
        )
    return exports


def main() -> None:
    parser = argparse.ArgumentParser(description="生成编造聊天导出数据（不含任何真实语料）")
    parser.add_argument("--count", type=int, default=100000)
    parser.add_argument("--out", default="fake_export.json")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    exports = generate_messages(args.count, seed=args.seed)
    # 多会话写成 JSON Lines，一行一个会话，方便 CLI 逐个 --export
    with open(args.out, "w", encoding="utf-8") as f:
        for export in exports:
            f.write(json.dumps(export, ensure_ascii=False) + "\n")
    total = sum(len(e["messages"]) for e in exports)
    print(f"已生成 {total} 条编造消息 → {args.out}")


if __name__ == "__main__":
    main()
