"""Upgrade only unmodified 1.0.0 runtime code. No change to gates, instructions or state."""
from pathlib import Path
import hashlib
import os
import sys
import tempfile

source = Path(__file__).resolve().parent / 'plugins/analysis-guard/scripts'
versions = {
    'guard.py': ('4dc2b316c896b27a41e25e63066956b7d4fa08d2ee7f214158a5554773d0e4c7',
                 'b0a0b04e4e22ff8f198c5b22c853201537cc89ca52f2d35a75f71de09eb988e1'),
    'run_logged.py': ('c30895998b180b8e07372994697bacd5f5b0356f36875fa9f0d4678962f4a4c9',
                      '94440faaefb87ef684b8be0e6a4735b618e711602a2d19ba770e87c83166e094')
}
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def upgrade(base):
    if base.resolve() != base or (base / 'runs').exists():
        sys.exit("只支持尚无运行目录且没有链接的初始安装。请检查历史运行。")
    changes = []
    for name, (old, new) in versions.items():
        path = base / name
        if path.resolve() != path or digest(source/name) != new or digest(path) not in (old,new):
            sys.exit(f"未知版本或文件已修改，取消升级 {name}")
        if digest(path)==old:
            changes.append(path)
    if not changes or '--apply' not in sys.argv:
        print('待更新', [p.name for p in changes])
        return
    with tempfile.TemporaryDirectory(dir=base) as td:
        for path in changes:
            staged=Path(td)/path.name
            staged.write_bytes((source/path.name).read_bytes())
            staged.chmod(path.stat().st_mode)
        for path in changes:
            if digest(path)!=versions[path.name][0] or (base/'runs').exists():
                sys.exit(f"升级期间项目发生改变，停止 {path}")
            os.replace(Path(td)/path.name,path)
            print('已安装',path.name)

if __name__=='__main__':
    upgrade(Path.cwd().resolve()/'analysis')
