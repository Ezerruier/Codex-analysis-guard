"""将分析闸门部署到另一个 Git 工作树。仅读取发行代码，保留目标研究记录。
Codex | 1.0.0 | 2026-12-17 | Python 3.11+
用法：python scripts/install_analysis_guard.py 目标仓库根目录 [--apply]
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib


SOURCE = Path(__file__).resolve().parents[1]
CODE = (
    ".agents/skills/analysis-guard/SKILL.md", ".codex/hooks/analysis_guard.py",
    "analysis/data_loader.py", "analysis/guard.py",
    "analysis/analysis_log.py", "analysis/run_logged.py",
)
SEEDS = (
    "guard_config.json", "registry.json", "plan.json", "log.jsonl", "ANALYSIS_LOG.md",
    "decisions/D0_data_audit.json", "decisions/D1_model_selection.json",
    "decisions/D2_sensitivity_plan.json",
)
JSON, TOML = ".codex/hooks.json", ".codex/config.toml"
EVENTS = ("PreToolUse", "PostToolUse", "Stop", "SessionStart")


def checked(root, name):
    path = root
    for part in Path(name).parts:
        path /= part
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"不通过链接或重解析点安装：{path}")
    if path.exists() and not path.is_file():
        raise ValueError(f"不是普通文件：{path}")
    return path


def instructions(text):
    match = re.search(r"(?ms)^## Analysis Guard[ \t]*$.*?(?=^#{1,2} |\Z)", text)
    return match.group(0).strip() if match else None


def encoded(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("hooks.json 中存在重复键，请先人工核对。")
    return obj


def hooks(source, toml, existing):
    """只追加缺失的组。用 tomllib 再解析一次以验证旧配置完整保留。"""
    config = tomllib.loads(toml)
    inline = "hooks" in config
    if inline and existing is not None:
        raise ValueError("本层同时有内联 hooks 和 hooks.json，请先人工合并到一处。")
    doc = config if inline else json.loads(
        existing if existing is not None else "{}", object_pairs_hook=unique)
    groups = doc.setdefault("hooks", {})
    if not isinstance(groups, dict) or not all(isinstance(v, list) for v in groups.values()):
        raise ValueError("不支持的 hook 配置，请先人工核对。")
    additions = []
    for event in EVENTS:
        selected = [g for g in source["hooks"][event] if "analysis_guard.py" in encoded(g)]
        if len(selected) != 1 or len(selected[0]["hooks"]) != 1:
            raise ValueError(f"来源 {event} 应包含一个独立的分析闸门配置。")
        group, = selected
        current = groups.setdefault(event, [])
        old = [g for g in current if "analysis_guard.py" in encoded(g)]
        if old == [group]:
            continue
        if old:
            raise ValueError(f"目标已有不同的分析闸门配置，请先核对 {event}。")
        current.append(group)
        if inline:
            additions.append(f"[[hooks.{event}]]")
            if "matcher" in group:
                additions.append("matcher = " + json.dumps(group["matcher"]))
            additions.append(f"[[hooks.{event}.hooks]]")
            additions.extend(f"{k} = {json.dumps(v, ensure_ascii=False)}"
                             for k, v in group["hooks"][0].items())
    if not inline:
        if existing and json.loads(existing) == doc:
            return JSON, existing
        return JSON, encoded(doc)
    merged = toml
    if additions:
        merged += "\n" + "\n".join(additions) + "\n"
    if tomllib.loads(merged) != config:
        raise ValueError("无法无损合并内联 hooks，请先人工核对。")
    return TOML, merged


def prepare(root):
    if checked(root, "analysis/runs/pending.json").exists():
        raise ValueError("目标项目有 pending，请先补写分析日记。")
    changes = {}

    def stage(name, data, mode):
        path = checked(root, name)
        old = path.read_bytes() if path.exists() else None
        if old is not None:
            if mode == "seed" or old == data:
                return
            if mode == "code":
                raise ValueError(f"已有不同版本，未覆盖。请先核对差异：{path}")
        changes[name] = old, data

    for name in CODE:
        stage(name, checked(SOURCE, name).read_bytes(), "code")
    # 仅从程序常量构建空白模板，绝不复制来源项目的登记、审批、日志或输出。
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(SOURCE / "analysis"))
    from guard import defaults
    seeds = defaults()
    for name in SEEDS:
        stage("analysis/" + name, encoded(seeds[name]).encode(), "seed")

    def read(name):
        path = checked(root, name)
        return path.read_bytes().decode("utf-8") if path.exists() else None

    block = instructions(checked(SOURCE, "AGENTS.md").read_text(encoding="utf-8"))
    agents = read("AGENTS.md") or ""
    old = instructions(agents.replace("\r\n", "\n"))
    if not block or (old and old != block):
        raise ValueError("AGENTS.md 的 Analysis Guard 说明有冲突，请人工核对。")
    if not old:
        stage("AGENTS.md", (agents + ("\n\n" if agents else "") + block + "\n").encode(), "merge")
    manifest = json.loads(checked(SOURCE, JSON).read_text(encoding="utf-8"))
    name, merged = hooks(manifest, read(TOML) or "", read(JSON))
    stage(name, merged.encode(), "merge")
    return changes


def install(root, name, old, data):
    path = checked(root, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    if old is None:
        with path.open("xb") as dst:
            dst.write(data)
        return
    # 仅替换需要合并的 AGENTS.md 或 hooks 配置，保留权限并核对并发改动。
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    temp = Path(tmp.name)
    try:
        if path.read_bytes() != old:
            raise ValueError(f"安装期间文件已变化，请重新预览：{name}")
        temp.chmod(path.stat().st_mode)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--apply", action="store_true", help="写入已预览的目标仓库")
    args = parser.parse_args()
    if args.root.is_symlink():
        raise ValueError("请显式指定真实 Git 工作树路径。")
    root = args.root.resolve(strict=True)
    actual = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=root)
    if Path(actual.decode("utf-8").rstrip("\r\n")).resolve() != root:
        raise ValueError("请指定目标 Git 工作树的根目录。")
    changes = prepare(root)
    print(root, "安装" if args.apply else "仅预览，确认后追加 --apply", len(changes), "个文件")
    for name, (old, _) in changes.items():
        print("新增" if old is None else "合并", name)
        if name in (JSON, TOML):
            print("  请审核以下来源文件中的分析闸门定义：", SOURCE / JSON)
    if args.apply:
        for name, (old, data) in changes.items():
            install(root, name, old, data)
        print("请运行 /hooks 审核并信任定义，随后重开会话。定义变更后需重新信任。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError) as error:
        sys.exit(f"安装中止：{error}")
