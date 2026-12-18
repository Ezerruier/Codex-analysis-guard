#!/usr/bin/env python3
"""运行经批准的模型，只读登记输入，写入 analysis/runs/ 快照和输出。
Codex | 1.0.0 | 2026-12-17
用法 python analysis/run_logged.py --plan-id P0 -- python analysis/main.py
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

import analysis_log as journal
import guard


def launch(run):
    argv = run["command"]
    script = guard.ROOT / run["script"]
    cwd = guard.ROOT
    if script.suffix.lower() == ".do":
        # Stata 批处理写当前目录的同名日志，隔离工作目录避免覆盖旧日志。
        cwd = journal.RUNS / run["run_id"]
        cwd.mkdir()
    exe = str(guard.ROOT / argv[0]) if os.path.dirname(argv[0]) else argv[0]
    command = [exe, *argv[1:-1], str(script)]
    run.update(launch_command=command, working_dir=cwd.relative_to(guard.ROOT).as_posix())
    journal.save_run(run)
    return command, cwd


def capture_batch(run, cwd, out):
    if cwd == guard.ROOT:
        return
    stem = Path(run["script"]).stem.lower()
    for batch in cwd.iterdir():
        if (batch.stem.lower() == stem and batch.suffix.lower() in (".log", ".smcl")
                and batch.resolve() == batch and batch.is_file()):
            out.write(f"\n--- Stata {batch.name} ---\n".encode())
            with batch.open("rb") as stream:
                shutil.copyfileobj(stream, out)


def execute(plan_id, exploratory, command):
    with journal.lock():
        journal.ensure_ready()
        checked = guard.check(plan_id, exploratory, command)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("ANALYSIS_DATA_")}
        for data in checked["datasets"]:
            env["ANALYSIS_DATA_" + data["dataset_id"]] = str(guard.ROOT / data["path"])
        run = journal.begin(command, checked)
        env.update(ANALYSIS_PLAN_ID=plan_id, ANALYSIS_RUN_ID=run["run_id"])
        argv, cwd = launch(run)
        path = guard.ROOT / run["output"]
        code, status = 1, "failed"
        with path.open("xb") as out:
            try:
                with subprocess.Popen(argv, cwd=cwd, env=env,
                                      stdout=out, stderr=subprocess.STDOUT) as child:
                    try:
                        run["pid"] = child.pid
                        journal.save_run(run)
                        code = child.wait()
                    except BaseException:
                        child.kill()
                        raise
                status = "success" if code == 0 else "failed"
            except KeyboardInterrupt:
                code, status = 130, "interrupted"
                out.write(b"\nKeyboardInterrupt\n")
            except OSError as exc:
                code = 127
                out.write(str(exc).encode("utf-8", errors="replace"))
            capture_batch(run, cwd, out)
            out.flush()
            os.fsync(out.fileno())
        journal.finish(run, status, code)
        print(f"run_id={run['run_id']} status={status} output={run['output']}")
        print("请先查看当前输出，使用 analysis/analysis_log.py append 补写日记。")
        return code


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--plan-id", required=True)
    parser.add_argument("--exploratory", action="store_true")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command[:1] != ["--"] or len(args.command) < 2:
        parser.error("请在 -- 后提供模型命令。")
    try:
        return execute(args.plan_id, args.exploratory, args.command[1:])
    except Exception as exc:
        print(f"分析闸门拦截：{exc}。请核对计划、审批和运行状态。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
