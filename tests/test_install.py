"""安装器集成测试，仅读取发行文件，在临时 Git 工作树中创建模拟数据。
Codex | 1.0.0 | 2026-12-17 | python -m unittest discover -s tests -p test_install.py
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest


INSTALLER = Path(__file__).resolve().parents[1] / "scripts" / "install_analysis_guard.py"


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="guard 安装 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "研究 仓库"
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.analysis = self.root / "analysis"
        self.codex = self.root / ".codex"
        self.codex.mkdir()
        self.toml = self.codex / "config.toml"
        self.manifest = self.codex / "hooks.json"

    def invoke(self, *args, success=True):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(INSTALLER),
                                 str(self.root), *args], capture_output=True)
        self.assertEqual(result.returncode == 0, success, result.stderr.decode(errors="replace"))
        return result.stdout.decode()

    def test_preview_and_install(self):
        agents = self.root / "AGENTS.md"
        agents.write_bytes(b"# Project\r\n")
        self.invoke()
        self.assertEqual(agents.read_bytes(), b"# Project\r\n")
        self.assertFalse(self.analysis.exists())
        self.assertFalse(self.manifest.exists())
        self.invoke("--apply")
        self.assertTrue(agents.read_bytes().startswith(b"# Project\r\n"))
        self.assertTrue((self.root / ".agents/skills/analysis-guard/SKILL.md").is_file())
        self.assertEqual((self.analysis / "log.jsonl").read_bytes(), b"")
        self.assertEqual(json.loads((self.analysis / "registry.json").read_bytes())["datasets"], [])
        approvals = list((self.analysis / "decisions").glob("*.json"))
        self.assertEqual(len(approvals), 3)
        for path in approvals:
            self.assertEqual(json.loads(path.read_bytes())["status"], "pending")
        self.assertFalse((self.analysis / "runs").exists())
        self.assertIn(" 0 个文件", self.invoke("--apply"))
        self.assertEqual(agents.read_bytes().count(b"## Analysis Guard"), 1)
        session = subprocess.run(
            [sys.executable, "-B", ".codex/hooks/analysis_guard.py"], cwd=self.root,
            input=b'{"hook_event_name":"SessionStart","source":"startup"}',
            capture_output=True, check=True)
        output = json.loads(session.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "SessionStart")
        self.assertIn("D0_data_audit pending", output["additionalContext"])

    def test_json_merge_preserves_old_hook_and_research(self):
        original = {"hooks": [{"type": "command", "command": "echo existing"}]}
        self.manifest.write_text(json.dumps({"hooks": {"Stop": [original]}}), encoding="utf-8")
        self.analysis.mkdir()
        data = self.analysis / "registry.json"
        raw = self.analysis / "existing.csv"
        data.write_bytes(b'{"datasets":[{"dataset_id":"old"}]}')
        raw.write_bytes(b"a,b\n1,2\n")
        self.invoke("--apply")
        self.assertEqual(data.read_bytes(), b'{"datasets":[{"dataset_id":"old"}]}')
        self.assertEqual(raw.read_bytes(), b"a,b\n1,2\n")
        self.assertEqual(json.loads(self.manifest.read_bytes())["hooks"]["Stop"][0], original)
        self.assertFalse(self.toml.exists())
        self.assertIn(" 0 个文件", self.invoke("--apply"))

    def test_inline_no_second_source(self):
        previous = (b'# project\n[hooks]\n[[hooks.PreToolUse]]\nmatcher = "Bash"\n'
                    b'[[hooks.PreToolUse.hooks]]\ntype = "command"\ncommand = "echo keep"\n')
        self.toml.write_bytes(previous)
        self.invoke("--apply")
        self.assertFalse(self.manifest.exists())
        self.assertTrue(self.toml.read_bytes().startswith(previous))
        cfg = tomllib.loads(self.toml.read_text(encoding="utf-8"))
        self.assertEqual(len(cfg["hooks"]["PreToolUse"]), 2)
        self.assertIn("commandWindows", cfg["hooks"]["Stop"][0]["hooks"][0])
        self.assertIn(" 0 个文件", self.invoke("--apply"))

    def test_source_state_never_copied(self):
        self.invoke("--apply")
        (self.analysis / "log.jsonl").write_bytes(b'{"run_id":"private"}\n')
        (self.analysis / "registry.json").write_bytes(b'{"datasets":["private"]}')
        local = self.root / "scripts" / INSTALLER.name
        local.parent.mkdir()
        shutil.copyfile(INSTALLER, local)
        target = self.root.parent / "fresh"
        subprocess.run(["git", "init", "-q", str(target)], check=True)
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(local), str(target),
                        "--apply"], check=True, capture_output=True)
        self.assertEqual((target / "analysis/log.jsonl").read_bytes(), b"")
        self.assertEqual(json.loads((target / "analysis/registry.json").read_bytes())["datasets"], [])

    def test_conflicting_hook_sources_stop_before_copy(self):
        self.toml.write_bytes(b"[hooks]\n")
        self.manifest.write_bytes(b'{"hooks":{}}')
        self.invoke("--apply", success=False)
        self.assertFalse(self.analysis.exists())

    def test_conflicting_code_stop_before_copy(self):
        self.analysis.mkdir()
        wrapper = self.analysis / "run_logged.py"
        wrapper.write_bytes(b"# custom")
        self.invoke("--apply", success=False)
        self.assertEqual(wrapper.read_bytes(), b"# custom")
        self.assertFalse(self.manifest.exists())
        self.assertFalse((self.root / ".agents").exists())

    def test_link_refused(self):
        outside = self.root.parent / "other"
        outside.mkdir()
        try:
            self.analysis.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"当前文件系统不允许建立测试链接：{exc}")
        self.invoke("--apply", success=False)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.root / ".agents").exists())


if __name__ == "__main__":
    unittest.main()
