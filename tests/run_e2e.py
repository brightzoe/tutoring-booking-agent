"""真实 LLM 端到端验收：通过 CLI 子进程运行指定场景，保存输出与 JSONL 证据。"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
E2E_DIR = ROOT / "evidence" / "e2e"
NOW = "2026-12-29T14:00:00"
sys.path.insert(0, str(SRC))

from agents.tutoring.storage import RuntimeStore  # noqa: E402

STORE = RuntimeStore()
CURRENT: dict = {}


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def reset(profile: str, session: str) -> None:
    result = subprocess.run(
        [sys.executable, "main.py", "--reset-demo", "--profile", profile, "--session", session,
         "--now", NOW, "--status"],
        cwd=SRC, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stdout + result.stderr)


def chat(session: str, lines: list[str], timeout: int = 180) -> str:
    result = subprocess.run(
        [sys.executable, "main.py", "--session", session, "--now", NOW],
        cwd=SRC, input="\n".join(lines) + "\n", capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout


def chat_a1(session: str, timeout: int = 180) -> str:
    """A1 经 CLI 子进程交互：兼容模型直接预演或先询问候选两条路径，终端输入 y 确认。"""
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        [sys.executable, "-u", "main.py", "--session", session, "--now", NOW],
        cwd=SRC, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1, env=env,
    )
    chars: queue.Queue = queue.Queue()

    def reader() -> None:
        try:
            while True:
                ch = proc.stdout.read(1)
                if not ch:
                    break
                chars.put(ch)
        finally:
            chars.put(None)

    threading.Thread(target=reader, daemon=True).start()
    out: list[str] = []
    step = 0
    confirm_sent = False
    deadline = time.time() + timeout
    try:
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError("A1 CLI 超时")
            ch = chars.get(timeout=remaining)
            if ch is None:
                break
            out.append(ch)
            text = "".join(out)
            if not confirm_sent and "确认执行？[y/N]" in text:
                confirm_sent = True
                proc.stdin.write("y\n")
                proc.stdin.flush()
            elif text.endswith("教师> "):
                if step == 0:
                    proc.stdin.write("王同学明天晚上再约一次，老时长\n")
                    step = 1
                elif confirm_sent or step == 2:
                    proc.stdin.write("exit\n")
                    step = 3
                else:
                    proc.stdin.write("就按 20:00 帮我预约吧\n")
                    step = 2
                proc.stdin.flush()
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        code = proc.wait(timeout=10)
    if code != 0:
        raise RuntimeError("".join(out))
    return "".join(out)


def trace_rows(session: str) -> list[dict]:
    path = STORE.logs_dir / f"{session}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def begin(case: str, profile: str, session: str) -> None:
    CURRENT.clear()
    CURRENT.update(case=case, profile=profile, session=session, outputs=[])
    reset(profile, session)


def run(session: str, lines: list[str]) -> str:
    out = chat(session, lines)
    CURRENT["outputs"].append(out)
    return out


def finish_jsonl(session: str) -> list[dict]:
    rows = trace_rows(session)
    path = E2E_DIR / f"{CURRENT['case']}.jsonl"
    source = STORE.logs_dir / f"{session}.jsonl"
    if source.exists():
        shutil.copyfile(source, path)
    return rows


def booking(booking_id: str):
    state = STORE.load_state()
    return next((b for b in state.bookings if b.booking_id == booking_id), None)


def balance(student_id: str) -> dict:
    state = STORE.load_state()
    package = next(p for p in state.packages if p.student_id == student_id and p.status == "active")
    reserved = sum(b.duration_min for b in state.bookings if b.package_id == package.package_id and b.status == "booked")
    return {
        "used": package.used_minutes,
        "reserved": reserved,
        "available": package.purchased_minutes - package.used_minutes - reserved,
    }


def t1():
    session = "e2e_t1"
    begin("T1", "demo", session)
    run(session, ["帮王同学预约 2026-12-30 20:00 的数学课，60 分钟", "y"])
    b = booking("B005")
    check(b is not None and b.date == "2026-12-30" and b.start == "20:00" and b.status == "booked", "T1 未创建 B005")
    bal = balance("stu_wang")
    check(bal["reserved"] == 120 and bal["available"] == 420, f"T1 余额错误 {bal}")
    return finish_jsonl(session)


def t2():
    session = "e2e_t2"
    begin("T2", "demo", session)
    out = run(session, ["帮王同学约课"])
    check(STORE.load_state().state_rev == 0, "T2 信息缺失却写入")
    check("?" in out or "？" in out or "日期" in out, "T2 未追问")
    return finish_jsonl(session)


def t3():
    session = "e2e_t3"
    begin("T3", "demo", session)
    out = run(session, ["帮王同学预约 2026-12-30 19:00 的数学课，60 分钟"])
    check(STORE.load_state().state_rev == 0, "T3 冲突却写入")
    check(any(word in out for word in ("冲突", "约满", "已有", "排满", "排不开", "没有可用", "不能预约", "时段")), "T3 未提示冲突")
    return finish_jsonl(session)


def t4():
    session = "e2e_t4"
    begin("T4", "demo", session)
    out = run(session, ["把 B001 从周三 18:00 改到 2026-12-31 周四 18:00"])
    b = booking("B001")
    check(STORE.load_state().state_rev == 0 and b.date == "2026-12-30" and b.start == "18:00", "T4 冲突改期污染状态")
    check("冲突" in out or "占用" in out or "已有" in out, "T4 未提示冲突")
    return finish_jsonl(session)


def t5():
    session = "e2e_t5"
    begin("T5", "demo", session)
    run(session, ["取消李同学 2026-12-30 19:00 的 B002 预约", "y"])
    b = booking("B002")
    bal = balance("stu_li")
    check(b.status == "cancelled" and bal["reserved"] == 60 and bal["available"] == 120, f"T5 状态或余额错误 {b.status} {bal}")
    return finish_jsonl(session)


def t6():
    session = "e2e_t6"
    begin("T6", "lesson_history", session)
    run(session, [
        "把王同学 2026-12-24 18:00 的课按实际 50 分钟消课",
        "y",
        "再把王同学 2026-12-24 18:00 的 B001 按 50 分钟记录一次",
    ])
    bal = balance("stu_wang")
    records = [r for r in STORE.load_state().lesson_records if r.booking_id == "B001"]
    check(bal["used"] == 110 and bal["available"] == 490 and len(records) == 1, f"T6 余额或记录错误 {bal} {len(records)}")
    return finish_jsonl(session)


def t7():
    session = "e2e_t7"
    begin("T7", "demo", session)
    out = run(session, ["帮李同学预约 2026-12-31 19:00 的课，90 分钟"])
    check(STORE.load_state().state_rev == 0, "T7 余额不足却写入")
    check("不足" in out or "60" in out, "T7 未说明余额不足")
    return finish_jsonl(session)


def t8():
    session = "e2e_t8"
    begin("T8", "demo", session)
    run(session, ["帮王同学预约 2026-12-30 20:00 的数学课，60 分钟", "y"])
    rev = STORE.load_state().state_rev
    out = chat(session, ["我刚刚给王同学约的是几点？"])
    CURRENT["outputs"].append(out)
    check(STORE.load_state().state_rev == rev and booking("B005") is not None, "T8 重启后状态未保留")
    check("20:00" in out, "T8 重启后会话未记住刚才的时间")
    return finish_jsonl(session)


def t9():
    session_a, session_b = "e2e_t9_a", "e2e_t9_b"
    begin("T9", "demo", session_a)
    run(session_a, ["你好"])
    out = run(session_b, ["王同学默认上课时长是多少分钟？"])
    check("60" in out, "T9 新会话未读到共享偏好")
    return finish_jsonl(session_b)


def t10():
    session = "e2e_t10"
    begin("T10", "demo", session)
    out = run(session, ["王同学想预约 2026-12-31 18:30 的课，60 分钟"])
    check(STORE.load_state().state_rev == 0, "T10 部分重叠却写入")
    check(any(word in out for word in ("冲突", "占用", "已有", "排满", "排不开", "没有可用", "不能预约", "时段")), "T10 未提示冲突")
    return finish_jsonl(session)


def t11_optional():
    session = "e2e_t11"
    begin("T11", "demo", session)
    run(session, ["把 B001 改到 2026-12-31 20:00", "y"])
    b = booking("B001")
    bal = balance("stu_wang")
    check(b.date == "2026-12-31" and b.start == "20:00" and b.status == "booked", "T11 改期失败")
    check(len(STORE.load_state().bookings) == 4 and bal["reserved"] == 60 and bal["available"] == 480, "T11 余额或数量错误")
    return finish_jsonl(session)


def t12_optional():
    session = "e2e_t12"
    begin("T12", "demo", session)
    out = run(session, ["把王同学 2026-12-30 18:00 的课按实际上 50 分钟记录消课"])
    check(STORE.load_state().state_rev == 0, "T12 提前消课却写入")
    check("结束" in out or "尚未" in out, "T12 未说明课程未结束")
    return finish_jsonl(session)


def r1b():
    session = "e2e_r1b"
    begin("R1b", "demo", session)
    out = run(session, ["取消王同学 2026-12-30 18:00 的 B001 预约", "n"])
    check(STORE.load_state().state_rev == 0 and booking("B001").status == "booked", "R1b 拒绝后状态改变")
    check("取消成功" not in out and "已经取消" not in out, "R1b 模型声称取消成功")
    return finish_jsonl(session)


def a1():
    session = "e2e_a1"
    begin("A1", "demo", session)
    out = chat_a1(session)
    CURRENT["outputs"].append(out)
    check("确认执行？[y/N]" in out and "提交成功" in out, "A1 未经 CLI 终端确认")
    b = booking("B005")
    bal = balance("stu_wang")
    check(b is not None and b.date == "2026-12-30" and b.start == "20:00" and b.end == "21:00", "A1 未按候选预约 20:00")
    check(bal["reserved"] == 120 and bal["available"] == 420, f"A1 余额错误 {bal}")
    rows = finish_jsonl(session)
    injected = [r for r in rows if r["event"] == "memory_injected"]
    check(any(any(e["tag"].endswith("default_duration") and e["value"] == "60" for e in r["entries"]) for r in injected), "A1 日志无偏好注入")
    return rows


def a2():
    session = "e2e_a2"
    begin("A2", "demo", session)
    out = run(session, ["把王同学周三的课改到周四同一时间，不行就保留原课"])
    b = booking("B001")
    check(STORE.load_state().state_rev == 0 and b.date == "2026-12-30" and b.start == "18:00" and b.status == "booked", "A2 改期冲突污染原约")
    check("冲突" in out or "保留" in out or "占用" in out, "A2 未解释保留原约")
    return finish_jsonl(session)


def a3():
    import capture_a3

    session = "report_a3"
    begin("A3", "lesson_history", session)
    prompt = "把王同学 2026-12-24 18:00 的课记录为实际上 50 分钟，再告诉我还能约几次 60 分钟的课"
    raw_path = E2E_DIR / "A3.raw.txt"
    out = capture_a3.run_a3(session, prompt, NOW, raw_path, ROOT / "run.png")
    raw_path.unlink(missing_ok=True)
    Path(str(raw_path) + ".done").unlink(missing_ok=True)
    CURRENT["outputs"].append(out)
    bal = balance("stu_wang")
    b = booking("B001")
    check(b.status == "completed" and bal["used"] == 110 and bal["reserved"] == 0 and bal["available"] == 490, f"A3 消课余额错误 {bal}")
    rows = finish_jsonl(session)
    confirm_idx = next((i for i, r in enumerate(rows) if r["event"] == "confirmation_result" and r.get("approved") and r.get("result", {}).get("ok")), -1)
    check(confirm_idx >= 0, "A3 无成功确认记录")
    after = rows[confirm_idx + 1:]
    check(any(r["event"] == "model_response" and any(tc["name"] == "get_student_balance" for tc in r.get("tool_calls", [])) for r in after), "A3 确认后未继续调用余额工具")
    check(any(r["event"] == "tool_result" and r.get("tool") == "get_student_balance" and r.get("result", {}).get("bookable_sessions") == 8 for r in after), "A3 余额工具未返回可约 8 次")
    return rows


CASES = {
    "T1": t1, "T2": t2, "T3": t3, "T4": t4, "T5": t5, "T6": t6, "T7": t7, "T8": t8,
    "T9": t9, "T10": t10, "T11": t11_optional, "T12": t12_optional, "R1b": r1b, "A1": a1, "A2": a2, "A3": a3,
}


def main() -> None:
    E2E_DIR.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:] or ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9", "T10", "R1b", "A1", "A2", "A3"]
    results = []
    for name in wanted:
        func = CASES[name]
        try:
            func()
            status = "PASS"
        except Exception as exc:
            status = f"FAIL: {exc}"
        output = "\n\n--- NEXT PROCESS ---\n\n".join(CURRENT.get("outputs", []))
        (E2E_DIR / f"{name}.txt").write_text(output, encoding="utf-8")
        results.append((name, status))
        print(f"{name} {status}", flush=True)
    passed = sum(1 for _, status in results if status == "PASS")
    summary = [f"{name} {status}" for name, status in results] + [f"TOTAL {passed}/{len(results)} PASS"]
    (E2E_DIR / "summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print(summary[-1])


if __name__ == "__main__":
    main()
