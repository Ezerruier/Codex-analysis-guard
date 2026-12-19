"""Codex user hook. Never import a module from the project receiving the event."""
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guard
import analysis_guard as hook

INIT = f'"{sys.executable}" -I -B -X utf8 "{HERE / "init_project.py"}"'
MISSING = "请先读取 $analysis-guard 技能。在目标项目根目录初始化独立分析记录后再申请审批：" + INIT


def initialized(root):
    base = root / "analysis"
    return any((base / path).is_file() for path in
               ("guard_config.json", "run_logged.py", "runs/pending.json"))


def project(cwd):
    for folder in (cwd, *cwd.parents):
        if (folder / ".git").exists() or initialized(folder):
            return folder
    return cwd


def deny(reason):
    hook.emit({"hookSpecificOutput": {"hookEventName": "PreToolUse",
               "permissionDecision": "deny", "permissionDecisionReason": reason}})


def uninitialized(event, cwd):
    kind = event["hook_event_name"]
    if kind == "SessionStart":
        hook.emit_session("[Analysis Guard] 涉及研究分析时先读 $analysis-guard，在项目根目录初始化。未批准不写、不跑模型。")
    if kind != "PreToolUse":
        return
    tool = str(event.get("tool_name", "")).casefold()
    data = event.get("tool_input")
    if not isinstance(data, dict):
        data = {"command": data}
    command = str(data.get("command") or data.get("cmd") or data.get("patch") or "")
    if tool in hook.SHELL:
        words, _ = hook.split(command)
        if hook.analysis_command(command, cwd, words, hook.DEFAULT.pattern):
            deny(MISSING)
    elif tool in hook.PATCH:
        paths = re.findall(r"(?m)^\*\*\* (?:Add File|Update File|Move to): (.+)$", command)
        if data.get("file_path"):
            paths.append(data["file_path"])
        for name in paths:
            path = (cwd / name.strip()).resolve()
            if path.is_relative_to(hook.A) and path.suffix.lower() in hook.SCRIPTS:
                deny(MISSING)
                return


def dispatch(event):
    kind = event["hook_event_name"]
    cwd = Path(event.get("cwd") or Path.cwd()).resolve()
    root = project(cwd)
    base = root / "analysis"
    data = event.get("tool_input")
    if isinstance(data, dict) and data.get("workdir"):
        cwd = (cwd / data["workdir"]).resolve()
    event["cwd"] = str(cwd)
    # Bind project state before analysis_log imports guard.A and guard.ROOT.
    hook.ROOT = guard.ROOT = root
    hook.A = guard.A = base
    if not initialized(root):
        if kind == "PreToolUse" and cwd != root and initialized(project(cwd)):
            deny("请从目标分析项目启动会话，避免跨项目读取审批或写入日记。")
        else:
            uninitialized(event, cwd)
        return
    for path in (base, base / "runs", base / "decisions", base / "log.jsonl", base / "registry.json",
                 base / "guard_config.json", base / "runs/pending.json"):
        if path.resolve() != path:
            raise ValueError("分析目录或记录指向其他位置，请核实项目路径。")
    if kind in ("PreToolUse", "PostToolUse") and project(cwd) != root:
        if kind == "PreToolUse" and hook.current():
            deny("当前项目有待记账的分析，先完成日记。")
        elif kind == "PreToolUse" and initialized(project(cwd)):
            deny("请从目标分析项目启动会话，避免跨项目读取审批或写入日记。")
        elif kind == "PreToolUse":
            uninitialized(event, cwd)
        return
    hook.main(event)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    payload = json.load(sys.stdin.buffer)
    try:
        dispatch(payload)
    except Exception as exc:
        message = f"Analysis Guard 无法确认项目状态，请检查目录和配置。{exc}"
        if payload.get("hook_event_name") == "PreToolUse":
            deny(message)
        else:
            hook.emit({"systemMessage": message})
