"""Codex 1.0.0 (2026-12-17). Read-only inventory and active data lookup.
Usage: from data_loader import resolve; path = resolve("cohort_1").
Reads registry/config and source files. Registration is performed by guard.py.
"""
import csv
import os
import re
from pathlib import Path

import guard


def checked_path(name):
    """Accept one unambiguous, in-repository relative path."""
    raw = Path(name.replace("\\", "/"))
    if raw.is_absolute() or ".." in raw.parts or re.search(r"[*?\[\]:]", name):
        raise ValueError(f"请使用仓库内无通配符的相对路径 {name}")
    p = guard.ROOT / raw
    if p.resolve() != p or not p.is_file():
        raise ValueError(f"文件不存在或包含符号链接，请核实 {name}")
    return p


def rows(path):
    if path.suffix.lower() not in (".csv", ".tsv"):
        return None
    sep = "\t" if path.suffix.lower() == ".tsv" else ","
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, delimiter=sep, strict=True)
            next(reader, None)  # assume header
            return sum(bool(row) for row in reader)
    except (UnicodeError, csv.Error):
        return None


def inventory(cfg):
    """Enumerate even Git-ignored files. Never follow directory symlinks."""
    skipped = {guard.ROOT / p for p in cfg["exclude_dirs"]}
    found = set()

    def failed(error):
        raise error

    for root in cfg["scan_roots"]:
        base = guard.ROOT / root
        if not base.is_dir() or not base.resolve().is_relative_to(guard.ROOT):
            raise ValueError(f"请核实扫描根目录 {root}")
        for folder, dirs, files in os.walk(base, onerror=failed):
            parent = Path(folder)
            dirs[:] = [d for d in dirs if parent / d not in skipped]
            for name in files:
                path = parent / name
                if path.suffix.lower() in cfg["extensions"]:
                    found.add(path.relative_to(guard.ROOT).as_posix())
    return found


def records():
    return guard.read(guard.A / "registry.json")["datasets"]


def describe(name):
    path = checked_path(name)
    return dict(path=path.relative_to(guard.ROOT).as_posix(), size=path.stat().st_size,
                n_rows=rows(path), sha256=guard.sha(path))


def audit(cfg):
    registered = {r["path"]: r for r in records()}
    result = []
    for name in sorted(inventory(cfg) | registered.keys()):
        item = registered.get(name, {})
        try:
            info = describe(name)
        except (ValueError, OSError) as exc:
            info = {"path": name, "error": str(exc)}
        info.update(status=item.get("status", "unregistered"), origin=item.get("origin", "待用户核实"),
                    logical_table_id=item.get("logical_table_id"), registered_sha256=item.get("sha256"))
        result.append(info)
    return result


def validate(cfg):
    active, tables, seen, paths, conflicts = {}, {}, set(), set(), []
    for r in records():
        key, table, path = r["dataset_id"], r["logical_table_id"], r["path"]
        if (not re.fullmatch("[A-Za-z][A-Za-z0-9_]*", key) or key.lower() in seen
                or not table or path in paths or r["status"] not in ("active", "deprecated", "forbidden")
                or not re.fullmatch("[0-9a-f]{64}", r["sha256"]) or not r["origin"]
                or "created_at" not in r or "n_rows" not in r):
            conflicts.append(f"无效或重复登记 {key} {path}")
        seen.add(key.lower())
        paths.add(path)
        if r["status"] != "active":
            continue
        if table in tables:
            conflicts.append(f"{table} 有多个 active 版本 {tables[table]} 和 {path}")
        tables[table] = path
        active[key] = r
        p = checked_path(path)
        if guard.sha(p) != r["sha256"]:
            conflicts.append(f"SHA-256 已变化 {key} {path}，请重新审计并登记新版本")
    for name in sorted(inventory(cfg) - paths):
        conflicts.append(f"未登记 {describe(name)}，来源和逻辑表关系待裁决")
    if conflicts:
        raise ValueError("数据冲突，请执行 guard.py audit 并由用户裁决：" + "\n".join(conflicts))
    if not active:
        raise ValueError("尚未选择 active 数据，请先审计并由用户选择版本")
    return active


def resolve(dataset_id):
    cfg = guard.config()
    active = validate(cfg)
    if dataset_id not in active:
        raise ValueError("仅允许使用登记的 active 数据，请核实数据集 ID")
    p = checked_path(active[dataset_id]["path"])
    if os.environ.get("ANALYSIS_RUN_ID") and os.environ.get("ANALYSIS_DATA_" + dataset_id) != str(p):
        raise ValueError("数据超出当前计划，请重新申请审批")
    return p
