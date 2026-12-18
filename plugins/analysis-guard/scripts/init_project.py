"""Create the per-project Analysis Guard files, preserving every existing record."""
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guard

CODE = ("guard.py", "analysis_log.py", "data_loader.py", "run_logged.py")


def initialize(root):
    base = root / "analysis"
    seeds = guard.defaults()
    files = {name: (HERE / name).read_bytes() for name in CODE}
    for name, value in seeds.items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        files[name] = text.encode("utf-8")
    missing = []
    for name, data in files.items():
        path = base / name
        if path.resolve() != path or path.is_symlink():
            raise ValueError(f"拒绝通过链接写入 {path}")
        if not path.exists():
            missing.append(path)
        elif not path.is_file() or (name in CODE and data != path.read_bytes()):
            raise ValueError(f"文件冲突，未覆盖 {path}")
    if missing and ((base / "runs").exists() or len(missing) != len(files)):
        raise ValueError("检测到不完整的旧安装或已有运行记录。请先检查备份，禁止重置。")
    for path in missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(files[path.relative_to(base).as_posix()])
    print(f"Analysis Guard  {root}  新增 {len(missing)} 个文件")


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("请在目标项目根目录直接运行本命令，不带参数。")
    try:
        initialize(Path.cwd().resolve())
    except (ValueError, OSError) as error:
        sys.exit(str(error))
