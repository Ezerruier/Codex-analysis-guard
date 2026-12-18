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


def runtime(command, suffix):
    """Explicit path, environment, per-user settings, then executable search."""
    name = command[0]
    if os.path.dirname(name):
        return str(guard.ROOT / name)
    key = {".py": "python", ".m": "matlab", ".r": "rscript", ".do": "stata"}[suffix]
    if key == "python" and name.lower() not in ("python", "python.exe"):
        return name
    configured = os.environ.get("ANALYSIS_GUARD_" + key.upper())
    settings = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "analysis-guard.json"
    if not configured and settings.is_file():
        import json
        configured = json.loads(settings.read_text(encoding="utf-8-sig")).get(key)
    if configured:
        path = Path(configured).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise ValueError(f"请核实 {key} 的可执行文件绝对路径 {path}")
        return str(path)
    if key == "python":
        return sys.executable
    found = shutil.which(name)
    if found:
        return found
    if key == "matlab" and os.environ.get("MATLABROOT"):
        return str(Path(os.environ["MATLABROOT"]) / "bin" / ("matlab.exe" if os.name == "nt" else "matlab"))
    if key == "rscript" and os.environ.get("R_HOME"):
        return str(Path(os.environ["R_HOME"]) / "bin" / ("Rscript.exe" if os.name == "nt" else "Rscript"))
    raise ValueError(f"找不到 {name}。请设置 ANALYSIS_GUARD_{key.upper()} 或传入可执行文件绝对路径。")


def launch(run, exe):
    argv = run["command"]
    script = guard.ROOT / run["script"]
    cwd = guard.ROOT
    if script.suffix.lower() == ".do":
        # Stata 批处理写当前目录的同名日志，隔离工作目录避免覆盖旧日志。
        cwd = journal.RUNS / run["run_id"]
        cwd.mkdir()
    command = [exe, *argv[1:-1], str(script)]
    if script.suffix.lower() == ".m":
        # Pass the path as data, never as a MATLAB expression.
        wait = ["-wait"] if os.name == "nt" else []
        command = [exe, *wait, "-batch", "run(getenv('ANALYSIS_GUARD_SCRIPT'))"]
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
        exe = runtime(command, Path(checked["script"]).suffix.lower())
        run = journal.begin(command, checked)
        env.update(ANALYSIS_PLAN_ID=plan_id, ANALYSIS_RUN_ID=run["run_id"])
        argv, cwd = launch(run, exe)
        if run["script"].lower().endswith(".m"):
            env["ANALYSIS_GUARD_SCRIPT"] = str(guard.ROOT / run["script"])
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
