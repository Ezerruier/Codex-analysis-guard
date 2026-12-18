#!/usr/bin/env python3
"""读写运行快照、只追加的 log.jsonl 和可再生成的 ANALYSIS_LOG.md。
Codex | 1.0.0 | 2026-12-17
用法 python analysis/analysis_log.py status|render|recover 或 append|preview|correct '<JSON>'
"""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import uuid
from contextlib import contextmanager
from html import escape

from guard import A, ROOT, now, read, sha, valid, write

RUNS = A / "runs"
MARKER = RUNS / "pending.json"
LOG = A / "log.jsonl"
MD = A / "ANALYSIS_LOG.md"
NOTES = {"software", "changes", "vs_primary", "conclusion", "next_action"}
SENS = {"threat_assessed", "expected_result", "impact", "sufficient", "stopped"}
METRICS = {"n_before", "n_after", "n", "coefficients"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def lock():
    """操作系统在进程退出时释放锁，不以锁文件存在与否判断占用。"""
    RUNS.mkdir(exist_ok=True)
    lockfile = RUNS / ".lock"
    require(lockfile.resolve() == lockfile and LOG.resolve() == LOG and MD.resolve() == MD,
            "请核实运行目录、锁和日记，拒绝沿链接写入")
    with lockfile.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("运行或记账尚未结束，请等候并查看 status") from exc
        yield


def archive(run_id):
    require(isinstance(run_id, str) and re.fullmatch(r"[A-Za-z0-9_-]+", run_id),
            "run_id 缺失或无效")
    return RUNS / (run_id + ".json")


def save_run(run):
    write(archive(run["run_id"]), run)
    write(MARKER, run)


def begin(command, checked, run_id=None):
    run_id = run_id or uuid.uuid4().hex
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT,
            stderr=subprocess.DEVNULL, timeout=5, text=True).strip()
    except (OSError, subprocess.SubprocessError):
        commit = "unknown"
    run = dict(checked, run_id=run_id, command=command, git_commit=commit,
               state="RUNNING", status="running", started_at=now(),
               output=f"analysis/runs/{run_id}.out")
    save_run(run)
    return run


def finish(run, status, code):
    run.update(status=status, exit_code=code, ended_at=now(),
               output_sha256=sha(ROOT / run["output"]), state="PENDING_LOG")
    save_run(run)


def fallback(command, output, call_id):
    """只在 PostToolUse 已确认实际执行，但未被 wrapper 记录时调用。"""
    ident = call_id or uuid.uuid4().hex
    run_id = "post-" + hashlib.sha256(ident.encode()).hexdigest()[:32]
    with lock():
        if archive(run_id).exists():
            return
        current = pending()
        if not call_id and current and current.get("command") == command:
            return
        require(not current, "尚有未记账运行，请先恢复原运行，不能覆盖")
        run = begin(command, {"source": "PostToolUse", "script": "unknown",
                              "script_sha256": "unknown", "decisions": {},
                              "exploratory": "--exploratory" in command,
                              "capture": "仅工具响应末尾，执行和规格待人工核实"}, run_id)
        with (ROOT / run["output"]).open("xb") as out:
            out.write(output[-65536:].encode("utf-8"))
        finish(run, "unverified", None)


def pending():
    """快照先于指针写入。指针缺失或落后时仍能发现未记账运行。"""
    if MARKER.exists():
        marker = read(MARKER)
        path = archive(marker["run_id"])
        return read(path) if path.exists() else marker
    for path in RUNS.glob("*.json"):
        if path != MARKER:
            run = read(path)
            if run["state"] != "LOGGED":
                return run
    return None


def _text(value):
    return (isinstance(value, str) and value.strip().casefold() not in
            {"", "?", "...", "…", "-", "todo", "tbd", "null", "none", "nan",
             "n/a", "na", "unknown", "待填", "待补", "待定", "未知", "占位"})


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _metrics(row):
    a, b, n = (row.get(k) for k in ("n_before", "n_after", "n"))
    require(all(type(v) is int for v in (a, b, n)) and a >= b >= n > 0,
            "请提供符合 n_before ≥ n_after ≥ n > 0 的整数样本量")
    coefficients = row.get("coefficients")
    require(isinstance(coefficients, list) and coefficients, "请提供系数和 SE")
    terms = set()
    for coef in coefficients:
        term, ci, p = coef.get("term"), coef.get("ci"), coef.get("p")
        require(_text(term) and term not in terms, "系数必须有不同的变量名称")
        terms.add(term)
        require(_number(coef.get("estimate")) and _number(coef.get("se"))
                and coef["se"] >= 0, "请补充有效系数及非负 SE")
        if ci is None or p is None:
            require(_text(coef.get("not_applicable")), "请说明 CI 或 p 不适用的原因")
        if ci is not None:
            require(isinstance(ci, list) and len(ci) == 2 and all(map(_number, ci))
                    and ci[0] <= ci[1], "CI 应是有序数值对")
        if p is not None:
            require(_number(p) and 0 <= p <= 1, "p 值不合法")


def _fields(meta):
    if meta["status"] in ("failed", "interrupted"):
        return {"error", "next_action", "partial_results"}
    fields = NOTES | METRICS
    if meta.get("source") == "PostToolUse":
        fields |= {"spec", "plan_id", "datasets"} | SENS
    if meta.get("plan_id", "").startswith("S"):
        fields |= SENS
    return fields


def _validate(row):
    if row["status"] in ("failed", "interrupted"):
        require(row["exit_code"] != 0 and _text(row.get("error"))
                and _text(row.get("next_action")), "请提供真实失败证据、错误和下一动作")
        return
    require(row["status"] in ("success", "unverified"), "运行状态异常，需恢复")
    spec = row.get("spec")
    require(isinstance(spec, dict) and all(valid(spec.get(k)) for k in
            ("formula", "model", "exposure", "outcome", "standard_errors", "estimand"))
            and all(isinstance(spec.get(k), list) for k in
                    ("covariates", "fixed_effects", "random_effects")), "请补全模型规格")
    data = row.get("datasets")
    require(data and all(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", d.get("dataset_id", "")) and re.fullmatch(
        r"[0-9a-f]{64}", d.get("sha256", "")) for d in data), "数据 ID 或 SHA-256 缺失")
    require(_text(row.get("plan_id")), "缺少计划 ID")
    required = NOTES | SENS if row["plan_id"].startswith("S") else NOTES
    for key in sorted(required):
        require(_text(row.get(key)), f"请补写有效的 {key}")
    _metrics(row)
    for key, value in row.get("verified_results", {}).items():
        require(row[key] == value, f"日记中的 {key} 与原始输出不一致")


def _verify_output(meta):
    path = ROOT / meta["output"]
    require(sha(path) == meta["output_sha256"], "原始输出已变化，请核对并恢复")
    # 仅解析脚本明确提供的结构化结果，绝不从任意控制台数字猜系数。
    verified = {}
    if meta["status"] in ("success", "unverified"):
        with path.open("rb") as stream:
            for line in stream:
                if line.startswith(b"ANALYSIS_RESULT="):
                    try:
                        result = json.loads(line.split(b"=", 1)[1])
                    except (ValueError, UnicodeError):
                        continue  # 未能解析的控制台文本不作为核验依据
                    require(isinstance(result, dict) and not verified,
                            "请检查输出，每次拟合应仅提供一个 ANALYSIS_RESULT 对象")
                    verified = {k: result[k] for k in METRICS if k in result}
    return verified


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":"))


def _digest(obj):
    return hashlib.sha256(encode(obj).encode("utf-8")).hexdigest()


def _anchor(row):
    return {k: v for k, v in row.items() if k not in {"state", "log_hash"}}


def _check_record(row, meta):
    require(row["run_id"] == meta["run_id"] and meta["state"] in ("PENDING_LOG", "LOGGED"),
            "请核对运行状态和 run_id")
    require(all(row[k] == v for k, v in _anchor(meta).items()), "日记与运行快照不符")
    if meta["state"] == "LOGGED":
        require(row["hash"] == meta["log_hash"], "历史日记已被改写")
    else:
        require(row["verified_results"] == _verify_output(meta), "日记未正确核对原始输出")
    _validate(row)


def _corrected(original, correction):
    updates = correction["updates"]
    require(_text(correction["reason"]) and isinstance(updates, dict) and updates and
            set(updates) <= _fields(original), "请提供更正依据及可修改的日记字段")
    updated = dict(original, **updates)
    _validate(updated)
    return updated


def history():
    records, current = [], {}
    previous = None
    with LOG.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            digest = row.pop("hash")
            require(row["previous_hash"] == previous and digest == _digest(row),
                    "历史日记哈希链异常，请恢复并另行追加更正")
            row["hash"] = previous = digest
            run_id = row["run_id"]
            if row["kind"] == "correction":
                current[run_id] = _corrected(current[run_id], row)
            else:
                require(row["kind"] == "run" and run_id not in current, "运行记录重复或无效")
                _check_record(row, read(archive(run_id)))
                current[run_id] = row
            records.append(row)
    for path in RUNS.glob("*.json"):
        if path != MARKER and read(path)["state"] == "LOGGED":
            require(path.stem in current, f"请恢复被删除的运行日记 {path.stem}")
    return records


def ensure_ready():
    run = pending()
    if run is not None:
        raise ValueError(f"上一次回归（run_id={run['run_id']}）尚未记日记，先补写再继续")
    history()


def _seal(row, records):
    row["previous_hash"] = records[-1]["hash"] if records else None
    row["hash"] = _digest(row)
    return row


def preview(payload):
    run = pending()
    require(run and run["state"] == "PENDING_LOG", "请先核对 pending 状态")
    require(payload.get("run_id") == run["run_id"], "请使用当前 pending 的 run_id")
    require(set(payload) <= _fields(run) | {"run_id"}, "请勿改写运行元数据或增加未知字段")
    records = history()
    require(not any(r["run_id"] == run["run_id"] for r in records), "请用 render 完成记账")
    row = dict(_anchor(run), **payload, kind="run", recorded_at=now(),
               verified_results=_verify_output(run))
    row["verification"] = (f"已核对 {sorted(row['verified_results'])}" if
                           row["verified_results"] else "无结构化结果，需人工核对")
    if run["exploratory"]:
        row["label"] = "exploratory，不进正文"
    _validate(row)
    return _seal(row, records)


def validate_patch(row):
    allowed = _fields(pending()) | {"run_id"}
    expected = preview({key: val for key, val in row.items() if key in allowed})
    expected.pop("hash")
    require(_text(row["recorded_at"]), "请使用 preview 输出的记录时间")
    expected["recorded_at"] = row["recorded_at"]
    expected["hash"] = _digest(expected)
    require(row == expected, "请按 preview 输出的完整记录追加日记")


def _append(row):
    require(not LOG.exists() or LOG.stat().st_nlink == 1, "日记有硬链接，请核实来源")
    with LOG.open("ab+") as file:
        if file.tell():
            file.seek(-1, os.SEEK_END)
            if file.read(1) != b"\n":
                file.write(b"\n")
        file.write((encode(row) + "\n").encode("utf-8"))
        file.flush()
        os.fsync(file.fileno())


def _cell(value):
    return escape(str(value)).replace("|", "&#124;").replace("\n", " ")


def _render(records):
    parts = ["# 分析日记", "由 analysis/log.jsonl 自动生成。更正按顺序追加。"]
    for row in records:
        correction = row["kind"] == "correction"
        title = ("更正" if correction else
                 f"{row.get('plan_id', '待核实')} · {row['status']} {row.get('label', '')}")
        parts.append(f"## {_cell(title)} · {row['run_id']} · {row['recorded_at']}")
        if correction:
            parts.append("更正依据 ｜ " + _cell(row["reason"]))
        elif "coefficients" in row:
            parts.extend([f"模型 ｜ {_cell(row['spec']['formula'])}",
                          f"样本量 ｜ {row['n_before']} → {row['n_after']} → {row['n']}",
                          "变化 ｜ " + _cell(row["changes"])])
            table = ["| 项 | 系数 | SE | CI | p |", "|---|---:|---:|---|---:|"]
            for coef in row["coefficients"]:
                fields = ("term", "estimate", "se", "ci", "p")
                table.append("| " + " | ".join(_cell(coef.get(k)) for k in fields) + " |")
            parts.extend(["\n".join(table), "结论 ｜ " + _cell(row["conclusion"])])
        else:
            parts.append("错误 ｜ " + _cell(row["error"]))
        if not correction:
            parts.append("下一动作 ｜ " + _cell(row["next_action"]))
        body = json.dumps(row, ensure_ascii=False, indent=2)
        parts.extend(["<details><summary>完整记录</summary>", textwrap.indent(body, "    "),
                      "</details>"])
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                     dir=A, delete=False) as temp:
        temp.write("\n\n".join(parts) + "\n")
    os.replace(temp.name, MD)


def _complete():
    records = history()
    _render(records)
    run = pending()
    if run:
        entry = next((r for r in records if r["run_id"] == run["run_id"]), None)
        if entry:
            run.update(state="LOGGED", log_hash=entry["hash"])
            write(archive(run["run_id"]), run)
            MARKER.unlink(missing_ok=True)


def reconcile():
    with lock():
        _complete()


def _alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        # Windows 的 os.kill(pid, 0) 会结束进程，必须使用只读进程查询。
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() != 87  # ERROR_INVALID_PARAMETER
        try:
            return kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0) != 0
        finally:
            kernel.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _recover():
    run = pending()
    require(run and run["state"] == "RUNNING", "没有遗留运行。若已记账，请使用 render。")
    require(not _alive(run.get("pid")), "子进程仍可能运行，请等待其结束并核对输出")
    path = ROOT / run["output"]
    require(path == archive(run["run_id"]).with_suffix(".out") and path.resolve() == path,
            "运行输出路径不符，请人工核对")
    if not path.exists():
        path.touch(exist_ok=False)
    run["interruption"] = "wrapper 未记录退出码，运行锁已释放。需核对进程及输出。"
    with path.open("rb") as stream:
        has_result = any(line.startswith(b"ANALYSIS_RESULT=") for line in stream)
    finish(run, "unverified" if has_result else "interrupted", None)


def _correct(data):
    ensure_ready()
    records = history()
    run_id = data["run_id"]
    require(set(data) == {"run_id", "reason", "updates"}, "请用 run_id、reason、updates 更正")
    row = next((r for r in records if r["run_id"] == run_id), None)
    require(row, "找不到原始日记")
    for record in records:
        if record["kind"] == "correction" and record["run_id"] == run_id:
            row = _corrected(row, record)
    _corrected(row, data)
    _append(_seal(dict(data, kind="correction", recorded_at=now()), records))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["append", "preview", "correct", "render", "status", "recover"])
    parser.add_argument("data", nargs="?", help="JSON 对象，缺省从标准输入读取")
    args = parser.parse_args()
    try:
        if args.action == "status":
            print(encode(pending()))
            return 0
        with lock():
            if args.action == "recover":
                _recover()
                print("已记录中断证据，先核实 status 和输出，再补写日记。")
                return 0
            if args.action != "render":
                data = json.loads(args.data or sys.stdin.buffer.read())
                if args.action == "correct":
                    _correct(data)
                else:
                    row = preview(data)
                    if args.action == "preview":
                        print(encode(row))
                        return 0
                    _append(row)
            _complete()
        return 0
    except Exception as exc:
        print(f"记账失败：{exc}。请先查看 status 并核对原始记录。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
