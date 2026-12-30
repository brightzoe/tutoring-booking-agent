"""生成报告第 2.2 节系统总体架构图（非截图），内容与当前代码一致。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evidence" / "figures" / "architecture.png"
FONT = "C:/Windows/Fonts/simsun.ttc"
W, H = 1080, 572
TITLE, SUB, LABEL = 30, 24, 24
LINE = "#334155"
ACCENT = "#2563EB"


def title_font():
    return ImageFont.truetype(FONT, TITLE)


def sub_font():
    return ImageFont.truetype(FONT, SUB)


def label_font():
    return ImageFont.truetype(FONT, LABEL)


def box(draw, xy, heading, sub, fill="#FFFFFF", accent=None):
    x1, y1, x2, y2 = xy
    draw.rectangle(xy, fill=fill, outline=LINE, width=2)
    if accent:
        draw.rectangle((x1, y1, x1 + 4, y2), fill=accent)
    cx = (x1 + x2) / 2
    draw.text((cx, y1 + 36), heading, font=title_font(), fill="#0F172A", anchor="mm")
    draw.text((cx, y1 + 82), sub, font=sub_font(), fill="#64748B", anchor="mm")


def arrow(draw, start, end, color=LINE):
    draw.line((start, end), fill=color, width=3)
    x1, y1 = start
    x2, y2 = end
    if abs(x2 - x1) >= abs(y2 - y1):
        sign = 1 if x2 > x1 else -1
        draw.polygon([(x2, y2), (x2 - 11 * sign, y2 - 6), (x2 - 11 * sign, y2 + 6)], fill=color)
    else:
        sign = 1 if y2 > y1 else -1
        draw.polygon([(x2, y2), (x2 - 6, y2 - 11 * sign), (x2 + 6, y2 - 11 * sign)], fill=color)


def double_arrow(draw, start, end, color=LINE):
    arrow(draw, start, end, color)
    arrow(draw, end, start, color)


def label(draw, xy, text, anchor="mm"):
    draw.text(xy, text, font=label_font(), fill="#475569", anchor=anchor)


def main() -> None:
    image = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(image)

    box(draw, (24, 24, 264, 140), "教师 / CLI", "请求 · y/N 确认")
    box(draw, (318, 24, 762, 140), "TutorAgent（ReAct ≤8 轮）",
        "模型决策 → 工具 → 观察", "#F1F5F9", accent=ACCENT)
    box(draw, (826, 24, 1056, 140), "LLM", "Function Calling")
    double_arrow(draw, (270, 82), (312, 82))
    arrow(draw, (770, 78), (820, 78))
    label(draw, (794, 56), "请求")
    arrow(draw, (820, 104), (770, 104))
    label(draw, (794, 126), "响应")

    box(draw, (24, 236, 504, 352), "提示词与记忆", "模板 · 共享偏好 · 会话记忆")
    box(draw, (548, 236, 1056, 352), "工具与确认控制", "只读 3 · 写入 4 · 预演 → 确认")
    double_arrow(draw, (380, 230), (380, 146))
    label(draw, (398, 192), "注入上下文 / 记录会话", "lm")
    double_arrow(draw, (700, 146), (700, 230))
    label(draw, (718, 192), "工具调用 / 结果", "lm")

    box(draw, (24, 432, 284, 548), "TraceLogger", "全流程事件 · JSONL")
    label(draw, (154, 392), "由 TutorAgent 写入")
    box(draw, (352, 432, 752, 548), "BookingService", "校验冲突、余额与状态")
    box(draw, (820, 432, 1056, 548), "state.json", "台账 · state_rev")
    double_arrow(draw, (680, 358), (680, 426))
    label(draw, (696, 392), "预演 / 提交 / 查询", "lm")
    double_arrow(draw, (760, 498), (814, 498))
    label(draw, (786, 474), "读写")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT)
    print(f"saved {OUTPUT}")


if __name__ == "__main__":
    main()
