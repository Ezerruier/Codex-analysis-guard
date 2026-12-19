#!/usr/bin/env python3
"""Codex 分析闸门，读取 stdin 事件和项目状态，仅在 PostToolUse 调用日记接口写入。
Codex | 1.1.2 | 2026-12-19
用法 python3 -I scripts/global_guard.py < event.json

背景：高德纳做数学问题卡了几周，第 31 次尝试才突破，中间大量测试结果都丢掉了。跑回归也要像他那样，在项目里放一个 analysis log，把每一次回归详详细细记下来：模型规格、相对上一次改了什么、样本量、系数、标准误。
硬规则一："跑完回归先记日记，记完日记再做别的内容。" 回归跑完到日记写好之间，不许做任何其他事。
硬规则二：hook 放在 PreToolUse，每次工具调用之前触发；跑新回归前先对比日志文件，确认上一次回归的结果已被正确、完整地记录（条目齐全、不是空壳），确认了才允许跑新的回归。
为什么用 hook：固定在某个时刻自动执行，不靠模型自己选择要不要做。
"""
import ast
from contextlib import redirect_stdout
from io import StringIO
import json
import os
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
A = ROOT / "analysis"
# global_guard binds state before importing analysis_log. Never load project modules here.
sys.dont_write_bytecode = True
SHELL = {"bash", "exec_command", "shell", "shell_command", "powershell"}
PATCH = {"apply_patch", "write", "edit"}
PYTHON = re.compile(r"(?:python(?:w|3(?:\.\d+)?)?|py)(?:\.exe)?", re.I)
SCRIPTS = {".py", ".r", ".m", ".do", ".ado", ".ipynb", ".rmd", ".qmd"}
CONTROL = re.compile(
    r"(?<![\w.-])(?:\.codex/(?:config\.toml|hooks\.json|hooks/analysis_guard\.py)|"
    r"\.agents/skills/analysis-guard/|analysis/(?:decisions(?:/|\b)|runs(?:/|\b)|"
    r"(?:registry|plan|guard_config)\.json|log\.jsonl|ANALYSIS_LOG\.md|"
    r"(?:guard|analysis_log|data_loader|run_logged)\.py))", re.I)
DEFAULT = re.compile(
    r"(?<![\w.-])(?:matlab(?:\.exe)?['\"]?\s+[^;&|\n]*?-(?:batch|r)\b"
    r"|R(?:\.exe)?['\"]?\s+(?:--\S+\s+)*(?:-e|-f|--file|CMD\s+BATCH)\b)|"
    r"(?<![\w.-])(?:stata(?:-?(?:mp|se|be))?(?:-?\d+)?|rscript)(?:\.exe)?['\"]?(?:\s|$)"
    r"|(?:python[\w.]*|py(?:\.exe)?)['\"]?\s+[^\n;&|]*?analysis[/\\].*?\.py\b"
    r"|(?:^|[;&|\n])\s*['\"]?(?:[\w./\\:-]+/)?analysis[/\\].*?\.py\b", re.I)
MODEL = re.compile(
    r"\b(?:statsmodels|sklearn|linearmodels|lifelines|Rscript|run_logged\.py|"
    r"stata(?:-?(?:mp|se|be))?(?:-?\d+)?)\b|(?:\b(?:lm|glm|coxph|lmer|fitlm|fitglm|fitlme|fitglme|fitcox|regress)|\.fit)\s*\(", re.I)
PROTECTED = "门禁文件受保护。先向用户说明影响并获得明确授权，由用户在独立终端完成变更。"
ENTRY = "请使用 python analysis/run_logged.py --plan-id P0 -- <模型命令>，一次只执行一个计划。"


def path(cwd, value):
    return (cwd / value).resolve()


def split(command):
    # Only inspect the syntax of single commands. Never evaluate shell input.
    if os.name == "nt":
        # Preserve literal backslashes in paths without rewriting quoted JSON.
        command = re.sub(r'(?<=\w)\\(?=[\w.])', "/", command)
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError:
        return [], False
    simple = not re.search(r"[\n\r$\x60]", command) and not any(
        re.fullmatch(r"[();<>|&]+", arg) for arg in words)
    return words, simple


def managed(words, cwd):
    """Accept only a direct call to a known local Python entry point."""
    if not words or not (PYTHON.fullmatch(words[0]) or words[0] == sys.executable):
        return None, []
    n = 2 if words[1:2] == ["-3"] else 1
    if len(words) > n:
        target = path(cwd, words[n])
        for name in ("guard.py", "run_logged.py", "analysis_log.py", "data_loader.py"):
            if target == A / name:
                return name, words[n+1:]
    return None, []


def launches(source, pattern):
    """Find obvious indirect fits without treating documentation strings as execution."""
    with source.open("r", encoding="utf-8", errors="replace") as f:
        snippet = f.read(262144)
    if source.suffix.casefold() != ".py":
        return MODEL.search(snippet) or re.search(pattern, snippet, re.I)
    try:
        tree = ast.parse(snippet)
    except (SyntaxError, RecursionError):
        return MODEL.search(snippet)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)) and MODEL.search(ast.unparse(node)):
            return True
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in {"fit", "fit_regularized", "glm", "lm"}:
                return True
            if name in {"exec", "run", "run_path", "Popen", "call", "system", "check_call", "check_output"}:
                raw = " ".join(i.value for i in ast.walk(node)
                               if isinstance(i, ast.Constant) and isinstance(i.value, str))
                if MODEL.search(raw) or re.search(pattern, raw, re.I) or re.search(r"\banalysis/.*\.py", raw):
                    return True
    return False


def analysis_command(command, cwd, words, pattern):
    """Best effort only. Neither textual matching nor shlex is a shell sandbox."""
    if words and words[0].casefold() in ("get-command", "get-content", "cat", "tail", "head", "echo", "rg", "grep", "which", "type", "git"):
        if not re.search(r"[;&|\n$\x60<>]", command):
            return False
    if re.search(pattern, command, re.I) or DEFAULT.search(command):
        return True
    normalized = command.replace("\\", "/")
    if re.search(r"(?<![\w.-])(?:python[\w.]*|py(?:\.exe)?|R|matlab|julia|bash|sh|pwsh)\b", normalized, re.I):
        if MODEL.search(command) or re.search(r"\bpython[^\n;&|]* -m\s+analysis\.", command):
            return True
        if re.search(r"\bcd\s+[^\n;&|]*\banalysis\b.*?\bpython\S*\s+.*?\.py", normalized, re.I):
            return True
        for arg in words[1:]:
            if arg.lower().endswith((".py", ".sh", ".ps1")):
                source = path(cwd, arg)
                if source.is_relative_to(A):
                    return True
                if source.is_relative_to(ROOT) and source.is_file() and launches(source, pattern):
                    return True
    return False


def check_wrapper(args):
    import guard
    import analysis_log as journal
    if "--" not in args:
        raise ValueError(ENTRY)
    cut = args.index("--")
    flags = args[:cut]
    exploratory = "--exploratory" in flags
    if exploratory:
        flags.remove("--exploratory")
    if len(flags) != 2 or flags[0] != "--plan-id" or not args[cut+1:]:
        raise ValueError(ENTRY)
    if guard.config()["gates"]["journal"]:
        journal.ensure_ready()
    guard.check(flags[1], exploratory, args[cut+1:])


def writable_script(target, text):
    import guard
    guard.scan_script(text)
    plan = guard.read(A / "plan.json")
    entries = [plan["primary"], *plan["sensitivity"], *plan["exploratory"]]
    matched = [e["id"] for e in entries if e.get("script") and path(ROOT, e["script"]) == target]
    if not matched:
        raise ValueError("请先用决策单申请该脚本对应的计划，并在批准的规格中登记脚本路径。")
    for plan_id in matched:
        guard.check_approval(plan_id)


def check_patch(patch, cwd):
    # Codex passes the literal patch, including any additional files or renames.
    sections = re.split(r"(?m)^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", patch)
    try:
        registry = json.loads((A / "registry.json").read_text(encoding="utf-8"))
        originals = {path(ROOT, row["path"]) for row in registry["datasets"]}
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        # A broken registry must not prevent edits to unrelated documents.
        originals = set()
    for name, body in zip(sections[1::2], sections[2::2]):
        target = path(cwd, name.strip())
        if CONTROL.search(target.as_posix()) or target in (A, ROOT / ".codex"):
            raise ValueError(PROTECTED)
        if target in originals:
            raise ValueError("已登记的数据只读，请保留原件，在独立路径创建衍生版本并提交审计。")
        if target.is_relative_to(A) and target.suffix.lower() in SCRIPTS:
            writable_script(target, "\n".join(s[1:] for s in body.splitlines() if s.startswith("+")))


def check_write(command, cwd):
    normalized = command.replace("\\", "/")
    if re.search(r"\bguard\.py['\"]?\s+(register|approve|plan|budget|activate)\b", normalized, re.I):
        raise ValueError(PROTECTED)
    if not re.search(r">|\b(?:rm|mv|cp|tee|sed\s+-\S*i|touch|install|truncate|perl\s+-\S*i|"
                     r"set-content|add-content|out-file|copy-item|move-item|remove-item|"
                     r"git\s+(?:restore|checkout|reset|clean)|apply_patch|write_text|write_bytes|"
                     r"writefilesync|unlink|rename|replace|open\s*\(.+?,\s*['\"][wax])\b",
                     normalized, re.I):
        return
    names = [normalized] + [(cwd / arg).as_posix() for arg in normalized.split()]
    if any(CONTROL.search(s) for s in names):
        raise ValueError(PROTECTED)
    if any(re.search(r"/?analysis/.*?\.(?:py|r|m|do|ado|ipynb|rmd|qmd)\b", s, re.I) for s in names):
        raise ValueError("请改用 apply_patch 写入获批分析脚本，以便检查数据路径与审批。")


def check_append(text):
    """The sole edit allowed during pending is a complete, validated append."""
    import analysis_log as journal
    lines = text.strip().splitlines()
    if (len(lines) < 5 or lines[:3] != ["*** Begin Patch", "*** Update File: analysis/log.jsonl", "@@"]
            or lines[-1] != "*** End Patch"):
        raise ValueError("请仅追加 analysis/log.jsonl，优先使用 analysis_log.py append。")
    body = lines[3:-1]
    if body[-1:] == ["*** End of File"]:
        body.pop()
    history = journal.LOG.read_text(encoding="utf-8").splitlines()
    context = [" " + history[-1]] if history else []
    if len(body) != len(context) + 1 or body[:-1] != context or not body[-1].startswith("+"):
        raise ValueError("请以原日记末行为上下文，仅追加 preview 生成的一条完整 JSON。")
    journal.validate_patch(json.loads(body[-1][1:]))


def journal_only(run, tool, data, command, cwd):
    rid = run["run_id"]
    allowed = {A / "runs" / name for name in ["pending.json", f"{rid}.out", f"{rid}.json"]}
    if run.get("script") and run["script"] != "unknown":
        script = path(ROOT, run["script"])
        if script.is_relative_to(A) and script.suffix.lower() in SCRIPTS:
            allowed.add(script)
    if tool == "apply_patch":
        if cwd.resolve() != ROOT:
            raise ValueError("请在仓库根目录追加 analysis/log.jsonl。")
        check_append(command)
        return True
    if tool == "read":
        return path(cwd, data.get("file_path", "")) in allowed
    if tool not in SHELL:
        return False
    words, simple = split(command)
    if not simple or not words:
        return False
    name, args = managed(words, cwd)
    if name == "analysis_log.py":
        if args in (["status"], ["render"], ["recover"]):
            return True
        if len(args) == 2 and args[0] in ("append", "preview"):
            return json.loads(args[1]).get("run_id") == rid
    if words[0].lower() in ("cat", "type", "get-content"):
        files = words[2:] if words[1:2] in (["--"], ["-LiteralPath"]) else words[1:]
        return bool(files) and all(path(cwd, f) in allowed for f in files)
    return (words[:-1] in (["tail", "-1"], ["tail", "-n", "1"])
            and path(cwd, words[-1]) == A / "log.jsonl")


def current():
    try:
        import analysis_log as journal
        return journal.pending()
    except Exception:
        # Never release a known pending marker because its parser failed.
        if (A / "runs/pending.json").exists():
            return {"run_id": "状态损坏，请在独立终端恢复快照"}
        return None


def pattern():
    try:
        import guard
        return guard.config()["command_regex"]
    except Exception:
        return DEFAULT.pattern


def before(tool, data, command, cwd):
    run = current()
    if run is not None:
        detail = ""
        try:
            if journal_only(run, tool, data, command, cwd):
                return
        except Exception as exc:
            detail = f" {exc}"
        raise ValueError(f"上一次回归（run_id={run.get('run_id', '未知')}）尚未记日记，先补写再继续。"
                         "请读取对应运行输出，并使用 analysis/analysis_log.py append 完成记录。" + detail)
    if tool in PATCH:
        check_patch(command, cwd)
    if tool not in SHELL:
        return
    words, simple = split(command)
    target, args = managed(words, cwd)
    if simple and target:
        if target == "run_logged.py":
            check_wrapper(args)
        elif target == "guard.py" and args[:1] != ["audit"]:
            raise ValueError(PROTECTED)
        return
    check_write(command, cwd)
    if target or analysis_command(command, cwd, words, pattern()):
        raise ValueError(ENTRY)


def after(event, tool, command, cwd):
    if tool in PATCH and "*** Update File: analysis/log.jsonl" in command:
        import analysis_log as journal
        journal.reconcile()
        return
    if tool not in SHELL:
        return
    words, simple = split(command)
    target, _ = managed(words, cwd)
    response = event.get("tool_response")
    output = response if isinstance(response, str) else json.dumps(response, ensure_ascii=False)
    if simple and target:
        # A rejected wrapper has no marker. A genuine run already has its own UUID.
        match = re.search(r"run_id=([a-f0-9]{32}) status=(?:success|failed|interrupted) output=", output)
        if target != "run_logged.py" or not match or (A / "runs" / (match[1] + ".json")).exists():
            return
    elif not analysis_command(command, cwd, words, pattern()):
        return
    if response is not None:
        import analysis_log as journal
        journal.fallback(command, output, event.get("tool_use_id"))


def session():
    import guard
    run = current()
    print("[Analysis Guard] 分析闸门")
    print("Pending:", run.get("run_id") if run else "无", "先补写分析日记。" if run else "")
    records = guard.read(A / "registry.json")["datasets"]
    print("Active datasets:", sum(r["status"] == "active" for r in records))
    last = (A / "log.jsonl").read_text(encoding="utf-8").strip().splitlines()
    row = json.loads(last[-1]) if last else {}
    print("Last log:", row.get("run_id", "无"), row.get("plan_id", ""),
          row.get("status", ""))
    print("以下为历史审批状态，使用前将重新核验数据与计划。")
    for name in ("D0_data_audit", "D1_model_selection", "D2_sensitivity_plan"):
        decision = guard.read(A / "decisions" / (name + ".json"))
        print(name, decision["status"], " ".join(decision.get("approvals", {})))
    cfg = guard.config()
    print("敏感性预算上限", cfg["max_sensitivity"], "允许探索", cfg["allow_exploratory"])
    print("只用获批 active 数据。跑完回归先记日记，记完日记再做别的内容。"
          "敏感性须预批并遵守预算。研究决策由用户作出，禁止自行批准。")


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False))


def emit_session(text):
    emit({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}})


def main(event):
    kind = event.get("hook_event_name")
    tool = str(event.get("tool_name", "")).casefold()
    data = event.get("tool_input")
    if not isinstance(data, dict):
        data = {"command": data}
    command = str(data.get("command") or data.get("cmd") or data.get("patch") or "")
    cwd = Path(event["cwd"]) if isinstance(event.get("cwd"), str) and event["cwd"] else ROOT
    if kind == "PreToolUse":
        try:
            before(tool, data, command, cwd)
        except Exception as exc:
            # Explicit refusals and guard failures on analysis tools fail closed.
            # Do not turn an unrelated tool error into a workspace-wide lock.
            if current() is None and not isinstance(exc, ValueError):
                if tool not in SHELL | PATCH or not (
                        DEFAULT.search(command) or MODEL.search(command) or CONTROL.search(command)
                        or re.search(r"\banalysis[/\\]", command) or cwd.is_relative_to(A)):
                    return
            emit({"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny",
                  "permissionDecisionReason": f"{exc} 请核对后再继续。"}})
    elif kind == "PostToolUse":
        try:
            after(event, tool, command, cwd)
        except Exception as exc:
            emit({"systemMessage": f"分析日记核验失败，请先检查运行状态：{exc}"})
    elif kind == "SessionStart":
        # Codex treats a leading '[' as JSON. Emit the entire summary as one object.
        summary = StringIO()
        try:
            with redirect_stdout(summary):
                session()
        except Exception as exc:
            print(f"分析闸门状态读取失败，请检查日记和配置：{exc}", file=summary)
        emit_session(summary.getvalue().rstrip())
    elif kind == "Stop" and not event.get("stop_hook_active"):
        run = current()
        if run is not None:
            emit({"decision": "block", "reason": f"先补写分析日记（run_id={run.get('run_id')}），再结束会话。"})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(json.load(sys.stdin.buffer))
