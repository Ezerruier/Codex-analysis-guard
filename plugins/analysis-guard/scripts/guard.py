"""Analysis Guard, Codex 1.0.0, 2026-12-17. Python 3.11+.
python analysis/guard.py audit | register JSON | plan JSON | approve ID JSON
Reads source data; writes only the registry, plan and decisions under analysis/.
Protected mutations are human commands, outside the Codex tool loop.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from datetime import datetime, timezone

A = Path(__file__).resolve().parent
ROOT = A.parent
DECISIONS = {"D0": "D0_data_audit", "P0": "D1_model_selection", "D2": "D2_sensitivity_plan"}
DEFS = ("exposure", "outcome", "inclusion")
MODEL = ("model", "formula", *DEFS, "standard_errors", "estimand", "script")
SENS = ("threat", "change", "expected_direction", "challenge", "stop_condition")
LISTS = ("covariates", "fixed_effects", "random_effects", "dataset_ids")
DEFAULT_CONFIG = {'command_regex': '(?i)(?<![\\w.-])(?:(?:stata(?:-?(?:mp|se|be))?\\d*|rscript)(?:\\.exe)?["\']?\\s+|(?:python(?:w|3(?:\\.\\d+)?)?|py)(?:\\.exe)?["\']?\\s+[^\\n;&|]*?\\banalysis[/\\\\][^\\n;&|]*?\\.py\\b)',
 'extensions': ['.csv',
                '.tsv',
                '.dta',
                '.parquet',
                '.xlsx',
                '.xls',
                '.sav',
                '.sas7bdat',
                '.rds',
                '.rdata',
                '.feather', '.mat'],
 'scan_roots': ['.'],
 'exclude_dirs': ['.git'],
 'max_sensitivity': 3,
 'allow_exploratory': True,
 'gates': {'data': True, 'journal': True, 'budget': True, 'decision': True},
 'runs_dir': 'analysis/runs',
 'output_policy': 'full',
 'log_required': ['spec', 'n', 'coefficients']}


def defaults():
    """Generate a clean project without copying state from any installed project."""
    result = {
        "registry.json": {"datasets": [], "history": []},
        "plan.json": {"primary": {"id": "P0", "version": 0, **dict.fromkeys(MODEL),
                                  **{k: [] for k in LISTS}},
                      "sensitivity": [], "exploratory": [], "history": [],
                      "budget": {"max_sensitivity": 3}, "allow_exploratory": True},
        "guard_config.json": DEFAULT_CONFIG,
        "ANALYSIS_LOG.md": "# 分析日记\n\n尚无运行。由 analysis_log.py 从 log.jsonl 渲染。\n",
        "log.jsonl": "",
    }
    for name in DECISIONS.values():
        result[f"decisions/{name}.json"] = dict(
            decision_id=name[:2], status="pending", presented_at=None, user_quote=None,
            user_choice=None, rationale=None, decided_at=None, dataset_ids=[], dataset_sha256={},
            plan_id=None, plan_version=None, spec_hash=None, history=[], approvals={})
    return result


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.resolve() != path.absolute():
        raise ValueError(f"拒绝沿符号链接写入 {path}")
    content = json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(content.encode())
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def valid(s):
    return isinstance(s, str) and s.strip().lower() not in ("", "todo", "tbd", "null", "none", "n/a", "unknown", "na", "待补", "待填", "待定", "待确认")


def config():
    cfg = read(A / "guard_config.json")
    require(all(type(cfg["gates"][k]) is bool for k in DEFAULT_CONFIG["gates"])
            and type(cfg["max_sensitivity"]) is int and cfg["max_sensitivity"] >= 0
            and type(cfg["allow_exploratory"]) is bool and cfg["scan_roots"] and cfg["extensions"],
            "请核实 guard_config.json 的四门、扫描范围和预算")
    re.compile(cfg["command_regex"])
    for k in ("runs_dir", "output_policy", "log_required"):
        require(cfg[k] == DEFAULT_CONFIG[k], f"请恢复受保护的日志设置 {k}")
    if ".mat" not in cfg["extensions"]:
        cfg["extensions"].append(".mat")
    return cfg


def scan_script(text):
    ext = "|".join(map(re.escape, config()["extensions"]))
    path = rf"(?:{ext})(?![\w]|\s*\()"
    glob = r"""(?i)\b(?:glob|rglob|list\.files|Sys\.glob|fnmatch)\s*\(|\b(?:import|use|read\w*|dir|infile)\b[^\n;]*[?*]|["'][^"'\n]*[/\\][*?]"""
    if re.search(path, text, re.I) or re.search(glob, text):
        raise ValueError("禁止硬编码数据路径或通配符，请使用 data_loader.resolve 或 ANALYSIS_DATA_<ID>")


def register(item):
    import data_loader as data
    reg = read(A / "registry.json")
    entries = reg["datasets"]
    key, table, status = item["dataset_id"], item["logical_table_id"], item["status"]
    require(re.fullmatch("[A-Za-z][A-Za-z0-9_]*", key) and valid(table) and valid(item["origin"])
            and status in ("active", "deprecated", "forbidden"), "请核实数据 ID、逻辑表、来源及状态")
    desc = data.describe(item["path"])
    require(item.get("sha256", desc["sha256"]) == desc["sha256"], "文件哈希与确认值不符，请重新审计")
    n = item.get("n_rows", desc["n_rows"])
    require((n is None or type(n) is int and n >= 0) and desc["n_rows"] in (None, n),
            "请核实 n_rows，CSV/TSV 默认首行为列名")
    new = dict(dataset_id=key, logical_table_id=table, path=desc["path"], sha256=desc["sha256"],
               n_rows=n, origin=item["origin"], created_at=item.get("created_at"), status=status)
    old = [r for r in entries if r["dataset_id"].lower() == key.lower() or r["path"] == new["path"]
           or (status == r["status"] == "active" and table == r["logical_table_id"])]
    if old:
        require(sorted(item.get("replace_ids", [])) == sorted(r["dataset_id"] for r in old),
                f"需用户明确授权替换，请核对 replace_ids {[r['dataset_id'] for r in old]}")
        for r in old:
            require(r["dataset_id"].lower() != key.lower() or
                    (r["path"], r["sha256"], r["logical_table_id"]) == (new["path"], new["sha256"], table),
                    "不同版本请使用新 dataset_id")
            reg.setdefault("history", []).append(dict(r, archived_at=now()))
            if r["path"] == new["path"]:
                entries.remove(r)
            else:
                r["status"] = "deprecated"
    entries.append(new)
    write(A / "registry.json", reg)
    return new


def section(pid):
    require(re.fullmatch(r"P0|[SE][1-9]\d*", pid), "计划 ID 必须为 P0、S1… 或 E1…")
    return {"P": "primary", "S": "sensitivity", "E": "exploratory"}[pid[0]]


def specification(entry):
    pid = entry["id"]
    group = section(pid)
    fields = MODEL + {"primary": (), "sensitivity": SENS, "exploratory": ("purpose",)}[group]
    for field in fields:
        require(valid(entry.get(field)), f"请补全计划 {pid} 的 {field}")
    for field in LISTS:
        values = entry[field]
        require(isinstance(values, list) and all(map(valid, values)) and len(set(values)) == len(values),
                f"请核实计划 {pid} 的列表 {field}")
    require(entry["dataset_ids"] and type(entry["version"]) is int and entry["version"] > 0,
            "需要数据 ID 和正整数计划版本")
    require(re.fullmatch(r"analysis/(?:[\w .-]+/)*[\w .-]+\.(?:py|do|r|m)", entry["script"], re.I)
            and ".." not in Path(entry["script"]).parts, "请指定 analysis 下的单个模型脚本")
    require(Path(entry["script"]).name.casefold() not in
            {"guard.py", "run_logged.py", "analysis_log.py", "data_loader.py"},
            "计划不得使用门禁管理脚本作为模型入口")
    return {k: v for k, v in entry.items() if k not in ("status", "comment", "display_order", "approval")}


def lookup(plan, pid):
    group = section(pid)
    items = [plan[group]] if group == "primary" else plan[group]
    matches = [s for s in items if s.get("id") == pid]
    require(len(matches) == 1, f"{pid} 不在计划中或重复，请先提交决策单")
    return matches[0]


def set_plan(entry):
    pid = entry["id"]
    group = section(pid)
    spec = specification(entry)
    plan = read(A / "plan.json")
    old = plan[group] if group == "primary" else next((v for v in plan[group] if v["id"] == pid), None)
    if old:
        require(spec["version"] > old.get("version", 0), "修改计划须提高版本并重新审批")
        plan.setdefault("history", []).append(old)
    if group == "sensitivity":
        check_budget(pid, config(), plan, dict(status="approved", plan_id=pid, spec_hash="new"))
    if group == "exploratory":
        check_budget(pid, config(), plan)
    new = dict(spec, status="pending")
    if group == "primary":
        plan[group] = new
    else:
        if old:
            plan[group].remove(old)
        plan[group].append(new)
    write(A / "plan.json", plan)
    return new


def decision_path(pid):
    return A / "decisions" / (DECISIONS.get(pid, DECISIONS["D2"]) + ".json")


def decision(pid):
    doc = read(decision_path(pid))
    if pid in ("P0", "D0"):
        return doc
    return doc.get("approvals", {}).get(pid, {})


def validate_answer(answer):
    for field in ("user_choice", "user_quote", "rationale", "presented_at"):
        require(valid(answer.get(field)), f"先提交决策单、等待用户回答并记录 {field}")
    date = datetime.fromisoformat(answer["presented_at"])
    require(date.tzinfo and date <= datetime.now(timezone.utc), "请核实决策单的呈现时间及其时区")


def context(pid, active, plan, definitions=None):
    versions = {k: active[k]["sha256"] for k in sorted(active)}
    if pid == "D0":
        defs = definitions or decision("D0").get("definitions", {})
        require(all(valid(defs.get(k)) for k in DEFS), "请提交 D0 数据决策单并确认暴露、结局和样本定义")
        details = {"definitions": defs, "datasets": [active[k] for k in versions]}
        version = 1
    else:
        d0 = verified("D0", active, plan)
        spec = specification(lookup(plan, pid))
        require(set(spec["dataset_ids"]) <= active.keys(), "计划使用了非 active 数据，请重做数据审计")
        definitions = d0["definitions"]
        scope = definitions.get("variants", {}).get(pid, definitions) if pid != "P0" else definitions
        require(all(spec[k] == scope[k] for k in DEFS), "定义已变化，请重新申请 D0 审批")
        details = {"spec": spec, "D0": d0["spec_hash"]}
        if pid != "P0":
            details["P0"] = verified("P0", active, plan)["spec_hash"]
        version = spec["version"]
    return dict(plan_id=pid, plan_version=version, spec_hash=digest(details),
                dataset_ids=list(versions), dataset_sha256=versions)


def verified(pid, active, plan):
    record = decision(pid)
    msg = f"{pid} 未审批或审批已失效，请先提交决策单并等待用户批准"
    require(record.get("status") == "approved" and valid(record.get("decided_at")), msg)
    validate_answer(record)
    require(datetime.fromisoformat(record["presented_at"]) <= datetime.fromisoformat(record["decided_at"]),
            "请核实审批时间")
    require(all(record.get(k) == v for k, v in context(pid, active, plan).items()), msg)
    return record


def check_budget(pid, cfg, plan, proposed=None):
    if not cfg["gates"]["budget"]:
        return
    if pid.startswith("E"):
        require(plan.get("allow_exploratory", cfg["allow_exploratory"]) == cfg["allow_exploratory"],
                "探索开关与配置不一致，请用户核实并同步计划")
        require(cfg["allow_exploratory"], "探索性分析已禁用，请提交决策单")
    if not pid.startswith("S"):
        return
    cap = cfg["max_sensitivity"]
    require(plan.get("budget", {}).get("max_sensitivity", cap) == cap,
            "计划与 guard_config.json 的预算不符，请由用户核实")
    d2 = read(decision_path("D2"))
    records = list(d2.get("approvals", {}).values()) + d2.get("history", [])
    if proposed:
        records.append(proposed)
    used = {(r["plan_id"], r["spec_hash"]) for r in records
            if r.get("status") == "approved" and r["plan_id"].startswith("S")}
    for path in (A / "runs").glob("*.json"):
        r = read(path)
        if r.get("plan_id", "").startswith("S"):
            used.add((r["plan_id"], r["spec_hash"]))
    require(len(used) <= cap, f"敏感性预算 {len(used)}/{cap} 超限，请先向用户申请调整，禁止自行扩容")


def set_budget(answer):
    """Record a separate human decision, keeping config authoritative."""
    validate_answer(answer)
    cfg, plan = config(), read(A / "plan.json")
    cap = answer["max_sensitivity"]
    require(type(cap) is int and cap >= 0, "预算必须为非负整数")
    plan.setdefault("budget_history", []).append(dict(answer, previous=cfg["max_sensitivity"], decided_at=now()))
    cfg["max_sensitivity"] = cap
    plan["budget"] = {"max_sensitivity": cap}
    write(A / "guard_config.json", cfg)
    write(A / "plan.json", plan)
    return plan["budget"]


def approve(pid, answer):
    import data_loader as data
    cfg = config()
    validate_answer(answer)
    active = data.validate(cfg)
    plan = read(A / "plan.json")
    if pid != "D0":
        section(pid)
    new = context(pid, active, plan, answer.get("definitions"))
    new.update({k: answer[k] for k in ("user_quote", "user_choice", "presented_at", "rationale")})
    new.update(decision_id=DECISIONS.get(pid, DECISIONS["D2"])[:2], status="approved", decided_at=now())
    if pid == "D0":
        new["definitions"] = answer["definitions"]
    else:
        check_budget(pid, cfg, plan, new)
    doc = read(decision_path(pid))
    if pid in ("D0", "P0"):
        previous = {k: v for k, v in doc.items() if k not in ("history", "approvals")}
    else:
        previous = doc.setdefault("approvals", {}).get(pid, {})
        doc["approvals"][pid] = new
    if previous.get("status") == "approved":
        doc.setdefault("history", []).append(previous)
    doc.update(new)
    write(decision_path(pid), doc)
    if pid != "D0":
        lookup(plan, pid).update(status="approved", approval=new["spec_hash"])
        write(A / "plan.json", plan)
    return new


def check_approval(plan_id="P0"):
    import data_loader as data
    cfg = config()
    plan = read(A / "plan.json")
    spec = specification(lookup(plan, plan_id))
    active = data.validate(cfg) if cfg["gates"]["data"] else {
        r["dataset_id"]: r for r in data.records() if r["status"] == "active"}
    check_budget(plan_id, cfg, plan)
    approvals = {}
    if cfg["gates"]["decision"]:
        for pid in dict.fromkeys(("D0", "P0", plan_id)):
            record = verified(pid, active, plan)
            approvals[pid] = {k: record[k] for k in ("decision_id", "spec_hash", "decided_at")}
            if pid != "D0":
                entry = lookup(plan, pid)
                require(entry["status"] == "approved" and entry["approval"] == record["spec_hash"],
                        "计划未绑定当前审批，请重新申请")
    return dict(plan_id=plan_id, plan_version=spec["version"], spec=spec, decisions=approvals,
                datasets=[active[k] for k in spec["dataset_ids"]],
                spec_hash=approvals[plan_id]["spec_hash"] if approvals else digest(spec))


def check(plan_id, exploratory, command):
    """Reject command substitution by accepting only interpreter + one planned script."""
    import data_loader as data
    info = check_approval(plan_id)
    require(exploratory == plan_id.startswith("E"), "仅 E* 必须携带 --exploratory")
    script = info["spec"]["script"]
    path = data.checked_path(script)
    exe = Path(command[0].replace("\\", "/")).name.lower().removesuffix(".exe")
    suffix = path.suffix.lower()
    options = [s.lower() for s in command[1:-1]]
    allowed = (
        (suffix == ".py" and ((re.fullmatch(r"python(?:3(?:\.\d+)?)?", exe) and not options)
                              or exe == "py" and options == ["-3"]))
        or (suffix == ".r" and exe == "rscript" and options in ([], ["--vanilla"]))
        or (suffix == ".m" and exe == "matlab" and command[1:-1] == ["-batch"])
        or (suffix == ".do" and re.fullmatch(r"stata(?:-?(?:se|mp|be))?(?:-?\d+)?", exe)
            and options in (["-b", "do"], ["/e", "do"])))
    require(allowed and len(command) >= 2 and (ROOT / command[-1].replace("\\", "/")).resolve() == path,
            f"只允许以获批解释器执行单个计划脚本 {script}，请核实命令")
    if suffix == ".m":
        require(not path.with_suffix(".p").exists(), "MATLAB 会优先运行同名 P 文件，请先核对。")
    content = path.read_bytes()
    scan_script(content.decode("utf-8-sig"))
    return dict(info, exploratory=exploratory, script=script, script_sha256=hashlib.sha256(content).hexdigest())


def main():
    import data_loader
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("audit")
    for name in ("register", "plan", "approve", "budget"):
        cmd = commands.add_parser(name)
        if name == "approve":
            cmd.add_argument("id")
        cmd.add_argument("payload", nargs="?", help="JSON 对象，省略时从标准输入读取")
    args = parser.parse_args()
    if args.action == "audit":
        return data_loader.audit(config())
    import analysis_log
    with analysis_log.lock():
        analysis_log.ensure_ready()
        payload = json.loads(args.payload) if args.payload else json.load(sys.stdin)
        if args.action == "approve":
            return approve(args.id, payload)
        return {"register": register, "plan": set_plan, "budget": set_budget}[args.action](payload)


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except Exception as exc:
        print(f"分析闸门拦截：{exc}。请核对登记、审批和计划。", file=sys.stderr)
        sys.exit(2)
