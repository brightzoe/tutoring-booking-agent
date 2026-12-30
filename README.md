# 面向独立教师的约课与课时台账智能体

基于课程实验 16 框架改造的结课项目。一位教师、多名学生、一对一数学课程；用自然语言完成约课、改期、取消、消课和余额查询。LLM 负责理解与选择工具，Python 负责时间冲突、课时余额、状态迁移与确认关卡。

## 功能与目录

- `find_bookings`、`find_available_slots`、`get_student_balance`：查询预约、教师空档与余额。
- `create_booking`、`reschedule_booking`、`cancel_booking`、`complete_lesson`：写操作先预演，用户终端确认后提交。
- ReAct：模型根据工具结果决定下一步；A3 在消课确认提交后继续调用余额工具。
- 记忆：会话窗口按 `session_id` 保存；学生偏好保存到共享 `preferences.json`，新会话可读。
- 证据：每次运行的终端输出与 JSONL 工具轨迹保存在 `evidence/`。
- 配图：`run.png`（A3 真实终端窗口截图，由 `tests/capture_a3.py` 在同一次运行中生成并与 `evidence/e2e/A3.txt`、`A3.jsonl` 对应）、`evidence/figures/architecture.png`（系统总体架构示意图，由 `tests/render_architecture.py` 生成）、`evidence/figures/a3_trace.png`（A3 工具轨迹示意图，非终端截图，由 `tests/render_evidence.py` 从 `evidence/e2e/A3.jsonl` 生成）。

```text
tutoring-booking-agent/
├── README.md
├── requirements.txt
├── config.yaml.example
├── .gitignore
├── prompts/
│   ├── agents/tutoring/{system,context}.j2
│   └── memory/conversation/
├── data/
│   ├── seed_demo.json
│   ├── seed_lesson_history.json
│   └── runtime/（状态、会话、偏好与日志，运行时生成，不提交）
├── evidence/
│   ├── automated/
│   ├── e2e/
│   ├── failures/
│   └── figures/
├── tests/
│   ├── test_core.py
│   ├── test_control.py
│   ├── run_e2e.py
│   ├── capture_a3.py / console_tee.py
│   ├── _make_seeds.py
│   └── render_architecture.py / render_evidence.py
└── src/
    ├── main.py / app.py / config.py
    ├── inherit/
    └── agents/tutoring/
```

## Python 版本与依赖

Python 3.13.14。依赖见 `requirements.txt`：`openai`、`pydantic`、`pyyaml`、`jinja2`、`json-repair`；`jsonschema` 为沿用实验 16 清单保留。Windows 下可建虚拟环境：

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

## 配置与启动

真实 API Key 只写在本机 `config.yaml`，该文件已被 `.gitignore` 排除，仓库只提供 `config.yaml.example`。复制为 `config.yaml` 后填入自己的 Key 与模型配置。

从项目根目录启动时先进入 `src`，或直接指定路径：

```bash
# 日常交互
python src/main.py --session demo

# 可复现演示：显式重置种子并固定时钟
python src/main.py --reset-demo --profile demo --session demo --now 2026-12-29T14:00:00

# 历史待消课快照（仅 T6、A3）
python src/main.py --reset-demo --profile lesson_history --session demo --now 2026-12-29T14:00:00

# 只查看台账
python src/main.py --reset-demo --profile demo --now 2026-12-29T14:00:00 --status
```

正常启动只在 `data/runtime/state.json` 或共享偏好不存在时从种子初始化；已有状态与偏好不覆盖。`--reset-demo` 才重置业务状态、会话与偏好，并清空 `data/runtime/logs/` 下的运行日志，不影响种子文件和 `evidence/`。

## 示例输入与预期输出

种子时间 `2026-12-29T14:00:00`：

- 「王同学明天晚上再约一次，老时长」：注入 60 分钟偏好，查询明天可用时段，提出 20:00–21:00 候选；用户接受并确认后新增 B005，王同学可用 480→420 分钟。
- 「把王同学周三的课改到周四同一时间，不行就保留原课」：B001 周三 18:00，目标周四 18:00 与李同学 B003 冲突，停止并保留 B001。
- 历史快照下「把王同学 2026-12-24 18:00 的课记录为实际上 50 分钟，再告诉我还能约几次 60 分钟的课」：先预演，确认后消课，再调用余额工具；王同学已用 60→110，可用 480→490，可约 8 次。

## 测试方法与运行截图

```bash
python tests/test_core.py       # T1–T12，无 LLM
python tests/test_control.py    # R1a、待办生命周期与错误分支，无 LLM，共 12 项
python tests/run_e2e.py          # 真实 LLM，经 CLI 子进程执行 14 项必需用例
python tests/run_e2e.py T1 T2 T3 T4 T5 T6 T7 T8 T9 T10 T11 T12 R1b A1 A2 A3  # 16 项全量
```
A3 由 `tests/capture_a3.py` 在独立控制台窗口运行 `src/main.py`，同一进程的完整输出写入 `evidence/e2e/A3.txt` 与 `A3.jsonl`，窗口截图保存为项目根目录 `run.png`；截图依赖 Pillow（见 `requirements.txt`）。

`run_e2e.py` 的 16 个场景全部经 `src/main.py` 子进程运行；A1 由测试脚本按终端提示逐行输入并在 `确认执行？[y/N]` 处发送 `y`，其余写操作场景同样通过标准输入确认。每个场景运行前调用 `--reset-demo` 重置 `data/runtime/` 下的业务状态、会话、偏好与日志，不影响种子文件和 `evidence/`。

`evidence/automated/` 保存内核与控制输出；`evidence/e2e/` 保存各场景终端输出与 JSONL 日志，日志中的文件路径记录为项目相对路径，`summary.txt` 每次完整运行覆盖写入。轨迹中的 `confirmation_result` 之后若再次出现 `model_response` 调用 `get_student_balance`，即为 A3 确认后续跑的证据。运行截图保存为项目根目录 `run.png`。

`evidence/failures/` 保存报告失败复盘对应的单次历史失败脱敏轨迹（`a3_round_bug.jsonl` 及说明），仅作失败原因复核，不作为本轮通过证据；详细规则见该目录 `README.md`。

## 设计要点

- 一位教师只教数学；每个学生最多一个 `active` 课时包。`create_booking` 不接收课程/包号，工具按学生取唯一有效包，LLM 不选包。
- 余额不单独存储：`reserved = 所有 booked 预约时长之和`，`available = purchased - used - reserved`。
- 教师冲突是全局校验：检查所有学生的 `booked` 预约，区间左闭右开 `[start,end)`；相邻不算冲突，部分重叠算冲突。
- `complete_lesson` 要求预约结束时间不晚于当前时间，否则返回 `LESSON_NOT_ENDED`。60 分钟预约按实际 50 分钟消课时，工具返回 `released_reserved_minutes=60`、`actual_deducted_minutes=50`、`available_change_minutes=+10`。
- 写操作预演登记 `operation_id`、动作签名与 `state_rev`。提交时按 `operation_id` 取回预演保存的规范化参数并校验 `state_rev`；动作签名记录动作名与规范化参数，用于标识与日志，当前不单独作为拒绝提交的校验条件。用户拒绝后锁定本轮写工具；确认消费编号；Turn 结束、新 Turn、进程重启均不恢复旧待办。
- 待办只在进程内存；提交使用预演保存的规范化参数，不让模型重新生成。

## 课程代码复用与自主开发

来源：课程实验 16 的 `ch06-review-agent`；本项目在独立目录开发，课程原目录未改动。

| 模块 | 使用方式 |
| --- | --- |
| `inherit/llm/client.py`、`tool_registry.py`、`prompt/prompt_manager.py`、`utils/` | 复制沿用：模型调用、工具注册、Prompt、路径与重试 |
| `inherit/llm/tool_client.py` | 复制后改一处：最终答复是自然语言，移除了对 `content` 调用 `json_repair` 的逻辑；工具参数仍按 JSON 解析 |
| `inherit/llm/token_counter.py` | 复制后改一处：`tiktoken` 改为可选导入；当前模型不使用 OpenAI encoding，按字符估算 |
| `inherit/memory/conversation_memory.py`、`prompts/memory/conversation/` | 复制沿用会话窗口与摘要 |
| `inherit/memory/preference_memory.py` | 复制；`StudentPreferenceMemory` 适配为共享 `preferences.json`，按学生标签读取 |
| `main.py`、`config.py` | 参考实验 16 入口后重写；移除 Tavily，新增时钟、重置、共享偏好与确认交互 |
| `agents/review/*` | 未复用；约课业务、7 个工具、ReAct 循环、确认控制器、提示词与种子全部新写 |

## 已知限制

单教师、单课程、本地 JSON、无并发控制；偏好由种子预置，不自动从聊天学习；不接真实日历、支付、微信；页面不做。提前课程禁止消课，历史消课使用独立种子快照。
