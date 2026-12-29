"""从真实 A3.jsonl 生成工具轨迹示意图（非终端截图），供报告内部预览与配图。"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "evidence" / "e2e" / "A3.jsonl"
OUTPUT = ROOT / "evidence" / "figures" / "A3_实际工具轨迹.png"

FONT = "C:/Windows/Fonts/msyh.ttc"
W, H = 1600, 1300


def font(size: int):
    return ImageFont.truetype(FONT, size)


def box(draw, xy, title, body, fill):
    x1, y1, x2, y2 = xy
    draw.rounded_rectangle(xy, radius=18, fill=fill, outline="#94A3B8", width=2)
    draw.text((x1 + 22, y1 + 16), title, font=font(27), fill="#0F172A")
    draw.multiline_text((x1 + 22, y1 + 60), body, font=font(23), fill="#1E293B", spacing=8)


def arrow(draw, x1, y1, x2, y2):
    draw.line((x1, y1, x2, y2), fill="#475569", width=4)
    if y2 > y1:
        draw.polygon([(x2, y2), (x2 - 10, y2 - 16), (x2 + 10, y2 - 16)], fill="#475569")
    else:
        draw.line((x2, y2, x2 - 10, y2 - 16), fill="#475569", width=4)
        draw.line((x2, y2, x2 + 10, y2 - 16), fill="#475569", width=4)


def main() -> None:
    rows = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line.strip()]
    calls = []
    for row in rows:
        if row["event"] == "model_response":
            calls.extend(call["name"] for call in row.get("tool_calls", []))
    if calls != ["find_bookings", "complete_lesson", "get_student_balance"]:
        raise SystemExit(f"A3 工具序列不符合预期：{calls}")
    confirm = next(r for r in rows if r["event"] == "confirmation_result")
    if not confirm.get("approved") or not confirm.get("result", {}).get("ok"):
        raise SystemExit("A3 无成功确认记录")
    balance = next(
        r for r in rows
        if r["event"] == "tool_result" and r.get("tool") == "get_student_balance"
    )["result"]
    if balance["available_minutes"] != 490 or balance["bookable_sessions"] != 8:
        raise SystemExit("A3 余额输出不符合预期")

    image = Image.new("RGB", (W, H), "#F8FAFC")
    draw = ImageDraw.Draw(image)
    draw.text((50, 35), "A3 真实运行轨迹：消课确认后继续 ReAct 调用余额工具", font=font(39), fill="#0F172A")
    draw.text((52, 94), "数据来源：evidence/e2e/A3.jsonl（真实 LLM 运行）；本图为轨迹示意，不是终端截图", font=font(21), fill="#475569")

    box(draw, (60, 150, 1540, 245), "用户输入",
        "把王同学 2026-12-24 18:00 的课记录为实际上了 50 分钟，再告诉我还能约几次 60 分钟的课",
        "#E0F2FE")
    arrow(draw, 800, 245, 800, 280)

    box(draw, (120, 285, 1480, 440), "决策 1 · find_bookings → B001",
        "只读查询：B001，2026-12-24 18:00–19:00，状态 booked，原时长 60 分钟\n上下文先注入共享偏好：王同学 default_duration=60、preferred_start=19:00",
        "#F1F5F9")
    arrow(draw, 800, 440, 800, 475)

    box(draw, (120, 480, 1480, 630), "决策 2 · complete_lesson 预演（未写状态）",
        "释放冻结 60 分钟；实际扣除 50 分钟；可用分钟 480 → 490；冻结分钟 60 → 0\n程序展示待确认摘要 operation_id=OP001，暂停当前模型循环等待用户确认",
        "#FEF3C7")
    arrow(draw, 800, 630, 800, 665)

    box(draw, (250, 670, 1350, 780), "用户确认 y → 程序原子提交并回读",
        "confirmation approved=true，result.ok=true；B001 状态 booked → completed；state_rev +1",
        "#DCFCE7")
    arrow(draw, 800, 780, 800, 815)

    box(draw, (80, 820, 1520, 970), "决策 3 · 同一 turn 继续调用 get_student_balance",
        "工具返回：purchased 600，used 110，reserved 0，available 490\n传入 lesson_minutes=60 后，由 Python 计算 bookable_sessions = floor(490 / 60) = 8",
        "#DBEAFE")
    arrow(draw, 800, 970, 800, 1005)

    box(draw, (180, 1010, 1420, 1150), "决策 4 · 最终答复",
        "消课已记录：B001 / LR002 / 实际 50 分钟\n王同学可用 490 分钟，按 60 分钟一课可约 8 次，余 10 分钟",
        "#EDE9FE")

    draw.text((52, 1185),
              "关键区别：确认结果写回 messages，模型继续下一轮，完成组合任务；不是单次工具调用聊天机器人。",
              font=font(25), fill="#0F172A")
    draw.text((52, 1240), "生成脚本：tests/render_evidence.py；终端界面截图待最终验收时另存 run.png。", font=font(20), fill="#64748B")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT)
    print(f"saved {OUTPUT}")


if __name__ == "__main__":
    main()
