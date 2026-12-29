"""生成报告第 2.2 节系统总体架构图（非截图），内容与当前代码一致。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evidence" / "figures" / "architecture.png"
FONT = "C:/Windows/Fonts/msyh.ttc"
W, H = 1800, 1060


def font(size: int):
    return ImageFont.truetype(FONT, size)


def box(draw, xy, title, lines, fill, title_color="#0F172A", body_color="#1E293B"):
    x1, y1, x2, y2 = xy
    draw.rounded_rectangle(xy, radius=18, fill=fill, outline="#94A3B8", width=2)
    draw.text((x1 + 26, y1 + 18), title, font=font(28), fill=title_color)
    y = y1 + 68
    for line in lines:
        draw.text((x1 + 26, y), line, font=font(21), fill=body_color)
        y += 34


def arrow(draw, points, color="#475569"):
    for i in range(len(points) - 1):
        draw.line((points[i][0], points[i][1], points[i + 1][0], points[i + 1][1]), fill=color, width=4)
    x1, y1 = points[-2]
    x2, y2 = points[-1]
    if abs(x2 - x1) >= abs(y2 - y1):
        sign = 1 if x2 > x1 else -1
        draw.polygon([(x2, y2), (x2 - 16 * sign, y2 - 10), (x2 - 16 * sign, y2 + 10)], fill=color)
    else:
        sign = 1 if y2 > y1 else -1
        draw.polygon([(x2, y2), (x2 - 10, y2 - 16 * sign), (x2 + 10, y2 - 16 * sign)], fill=color)


def label(draw, xy, text, size=19):
    draw.text(xy, text, font=font(size), fill="#334155")


def main() -> None:
    image = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(image)

    box(draw, (50, 50, 430, 210), "教师 / CLI 输入", [
        "自然语言请求与追问",
        "确认执行？[y/N]",
        "src/main.py",
    ], "#E0F2FE")
    box(draw, (560, 50, 1240, 210), "TutorAgent · ReAct 循环（最多 8 轮）", [
        "每轮：模型决策 → 执行工具 → 观察写回 messages",
        "写操作确认提交后继续当前轮次",
        "src/agents/tutoring/tutor_agent.py",
    ], "#EDE9FE")
    box(draw, (1410, 50, 1750, 210), "LLM", [
        "Function Calling",
        "返回工具调用或最终答复",
        "模型名与参数来自 config.yaml",
    ], "#FEF3C7")

    arrow(draw, [(430, 130), (560, 130)])
    label(draw, (447, 100), "输入")
    arrow(draw, [(1240, 105), (1410, 105)])
    arrow(draw, [(1410, 155), (1240, 155)])
    label(draw, (1255, 82), "请求")
    label(draw, (1255, 168), "响应")

    box(draw, (50, 300, 820, 548), "提示词与记忆", [
        "system.j2：角色、约束、当前时间与未来 7 天日期映射",
        "context.j2：注入学生偏好（default_duration / preferred_start）",
        "ConversationMemory：按 session_id 保存 conversations/<id>.json",
        "PreferenceMemory：共享 preferences.json，每轮只读",
        "日志 memory_injected 记录注入条目与文件路径",
    ], "#CCFBF1")
    arrow(draw, [(435, 300), (435, 252), (660, 252), (660, 210)])
    label(draw, (455, 224), "渲染上下文 / 注入记忆")

    box(draw, (940, 300, 1750, 548), "工具层（7 个工具）", [
        "只读 3：find_bookings / find_available_slots / get_student_balance",
        "写入 4：create_booking / reschedule_booking /",
        "cancel_booking / complete_lesson",
        "写操作经 WriteController：预演 → 终端确认 → 核对 operation_id 与 state_rev",
        "提交仅使用预演保存的规范化参数；用户拒绝后本轮锁定写工具",
    ], "#DBEAFE")
    arrow(draw, [(1050, 210), (1050, 300)])
    arrow(draw, [(1180, 300), (1180, 210)])
    label(draw, (1070, 245), "工具调用 / 观察结果")

    box(draw, (50, 620, 420, 790), "TraceLogger", [
        "evidence/e2e/*.jsonl",
        "记录决策、工具参数与结果",
        "确认、state_rev 与最终答复",
    ], "#F1F5F9")
    arrow(draw, [(240, 620), (240, 548)])
    label(draw, (260, 540), "全流程事件")

    box(draw, (520, 620, 1300, 790), "BookingService · 确定性业务规则", [
        "全局教师冲突 [start,end)；余额 = 购买 − 已用 − 冻结",
        "状态机 booked → completed / cancelled；消课须课程结束",
        "重复消课拒绝；改期失败保留原约；失败不覆盖原文件",
    ], "#DCFCE7")
    arrow(draw, [(940, 548), (940, 620)])
    label(draw, (760, 545), "调用 / 提交")

    box(draw, (1400, 620, 1750, 790), "data/runtime/state.json", [
        "学生、课时包",
        "预约与消课记录",
        "state_rev 版本号",
    ], "#F1F5F9")
    arrow(draw, [(1300, 705), (1400, 705)])
    label(draw, (1312, 645), "原子读写")

    box(draw, (50, 855, 1750, 990), "设计边界", [
        "LLM 理解自然语言并选择下一步；Python 负责时间、冲突、余额、状态迁移与确认关卡。",
        "模型不能直接读写 JSON，不能绕过确认，也不能自行计算余额或判断时间重叠。",
    ], "#FFFFFF")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT)
    print(f"saved {OUTPUT}")


if __name__ == "__main__":
    main()
