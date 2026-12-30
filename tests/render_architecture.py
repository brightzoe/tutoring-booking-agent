"""生成报告第 2.2 节系统总体架构图（非截图），内容与当前代码一致。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evidence" / "figures" / "architecture.png"
FONT = "C:/Windows/Fonts/msyh.ttc"
W, H = 1320, 790
BODY = 30
TITLE = 34
LABEL = 24


def font(size: int):
    return ImageFont.truetype(FONT, size)


def box(draw, xy, title, lines, fill, title_color="#0F172A", body_color="#1E293B"):
    x1, y1, x2, y2 = xy
    draw.rounded_rectangle(xy, radius=16, fill=fill, outline="#94A3B8", width=2)
    draw.text((x1 + 18, y1 + 10), title, font=font(TITLE), fill=title_color)
    y = y1 + 55
    for line in lines:
        draw.text((x1 + 18, y), line, font=font(BODY), fill=body_color)
        y += 32


def arrow(draw, points, color="#475569"):
    for i in range(len(points) - 1):
        draw.line((points[i], points[i + 1]), fill=color, width=4)
    x1, y1 = points[-2]
    x2, y2 = points[-1]
    if abs(x2 - x1) >= abs(y2 - y1):
        sign = 1 if x2 > x1 else -1
        draw.polygon([(x2, y2), (x2 - 14 * sign, y2 - 8), (x2 - 14 * sign, y2 + 8)], fill=color)
    else:
        sign = 1 if y2 > y1 else -1
        draw.polygon([(x2, y2), (x2 - 8, y2 - 14 * sign), (x2 + 8, y2 - 14 * sign)], fill=color)


def label(draw, xy, text, size=LABEL):
    draw.text(xy, text, font=font(size), fill="#334155")


def main() -> None:
    image = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(image)

    box(draw, (30, 20, 320, 180), "教师 / CLI", [
        "自然语言请求",
        "确认 y/N",
        "src/main.py",
    ], "#E0F2FE")
    box(draw, (370, 20, 960, 180), "TutorAgent（ReAct ≤8 轮）", [
        "模型决策 → 工具 → 观察",
        "确认提交后同轮续跑",
        "tutor_agent.py",
    ], "#EDE9FE")
    box(draw, (1020, 20, 1295, 180), "LLM", [
        "Function Calling",
        "返回调用或答复",
        "SiliconFlow API",
    ], "#FEF3C7")

    arrow(draw, [(320, 100), (370, 100)])
    label(draw, (322, 62), "输入")
    arrow(draw, [(960, 80), (1020, 80)])
    arrow(draw, [(1020, 135), (960, 135)])
    label(draw, (966, 45), "请求")
    label(draw, (966, 142), "响应")

    box(draw, (30, 212, 670, 407), "提示词与记忆", [
        "system.j2 / context.j2",
        "注入共享偏好（只读）",
        "会话窗口按 session 保存",
        "每轮记录 memory_injected",
    ], "#CCFBF1")
    arrow(draw, [(330, 212), (330, 180)])
    label(draw, (342, 186), "注入上下文")

    box(draw, (730, 212, 1295, 407), "工具层（7 个）", [
        "只读 3 个 · 写入 4 个",
        "WriteController：预演 → 确认",
        "核对 operation_id 与 state_rev",
        "拒绝后锁写；待办仅内存",
    ], "#DBEAFE")
    arrow(draw, [(860, 180), (860, 212)])
    label(draw, (872, 186), "工具调用")

    box(draw, (30, 439, 370, 599), "TraceLogger", [
        "JSONL 轨迹",
        "决策 · 确认 · 答复",
        "evidence/e2e/",
    ], "#F1F5F9")
    arrow(draw, [(200, 439), (200, 407)])
    label(draw, (212, 412), "全流程事件")

    box(draw, (430, 439, 900, 599), "BookingService", [
        "校验冲突、余额与状态",
        "重复消课拒绝",
        "失败不覆盖原文件",
    ], "#DCFCE7")
    arrow(draw, [(860, 407), (860, 439)])
    label(draw, (872, 412), "提交 / 查询")

    box(draw, (960, 439, 1295, 599), "state.json", [
        "学生·课时包·预约",
        "消课记录",
        "state_rev 版本号",
    ], "#F1F5F9")
    arrow(draw, [(900, 519), (960, 519)])
    label(draw, (904, 527), "读写")

    box(draw, (30, 631, 1295, 761), "设计边界", [
        "LLM 负责理解与决策；Python 负责校验、落盘与确认关卡。",
        "模型不能绕过确认直接写入状态，也不能自行计算余额或判断重叠。",
    ], "#FFFFFF")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT)
    print(f"saved {OUTPUT}")


if __name__ == "__main__":
    main()
