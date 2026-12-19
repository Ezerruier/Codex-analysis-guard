"""Use the release fixtures with the plugin's own runtime and the global dispatcher."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import test_analysis_guard as release

PLUGIN = release.SOURCE / "plugins/analysis-guard"
SCRIPTS = PLUGIN / "scripts"


class PluginTests(release.GuardTests):
    @staticmethod
    def source_file(name):
        return SCRIPTS / Path(name).name

    def cli(self, *args, **kwargs):
        if args[0] == release.HOOK:
            args = ("-I", "-B", str(SCRIPTS / "global_guard.py"), *args[1:])
        return super().cli(*args, **kwargs)

    def test_33_session_start(self):
        rid = self.run_model()
        event = dict(hook_event_name="SessionStart", cwd=str(self.root))
        output = json.loads(self.cli(release.HOOK, stdin=json.dumps(event)).stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "SessionStart")
        summary = output["additionalContext"]
        self.assertIn(rid, summary)
        self.assertIn("Active datasets: 1", summary)
        self.assertNotIn(self.read(release.REGISTRY)["datasets"][0]["sha256"][:12], summary)
        self.record()
        summary = json.loads(self.cli(release.HOOK, stdin=json.dumps(event)).stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn(self.read(release.LOG)["conclusion"], summary)

    def test_session_start_partial_summary_is_one_json_object(self):
        (self.root / release.REGISTRY).write_bytes(b"{")
        event = dict(hook_event_name="SessionStart", cwd=str(self.root))
        output = json.loads(self.cli(release.HOOK, stdin=json.dumps(event)).stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "SessionStart")
        self.assertIn("Pending:", output["additionalContext"])
        self.assertIn("分析闸门状态读取失败", output["additionalContext"])

    def test_interpreter_and_script_binding(self):
        for version, (extension, exe) in enumerate([
            ("R", "Rscript --vanilla"), ("m", "matlab -batch"),
            ("do", "StataMP-64 /e do")], start=2):
            target = "analysis/main." + extension
            plan = dict(release.proposal("P0"), script=target, version=version)
            (self.root / target).touch()
            self.cli(release.GUARD, "plan", release.encode(plan))
            self.approve("P0")
            command = f"python {release.WRAPPER} --plan-id P0 -- {exe} {target}"
            self.hook(command)
            self.hook(command + " extra", deny=True)
            self.hook(f"{exe} {target}", deny=True)
            if extension == "m":
                self.hook(command.replace("-batch", "-r"), deny=True)
                (self.root / "analysis/main.p").touch()
                self.hook(command, deny=True)

    def test_project_boundaries(self):
        self.run_model()
        sub = self.root / "sub"
        sub.mkdir()
        self.hook("git status", deny=True, cwd=str(sub))
        (sub / ".git").mkdir()
        self.hook("git status", cwd=str(sub))
        self.hook("git status", deny=True, cwd=str(sub),
                  tool_input={"command": "git status", "workdir": str(self.root)})
        self.hook("git status", deny=True,
                  tool_input={"command": "git status", "workdir": str(sub)})

    def test_hook_does_not_import_project_code(self):
        (self.root / release.GUARD).write_text("raise SystemExit(9)", encoding="utf-8")
        self.hook("git status")
        self.hook(release.NORMAL)


class InstallationTests(unittest.TestCase):
    def test_session_start_without_project(self):
        for source in ("startup", "resume", "clear", "compact"):
            with self.subTest(source=source):
                event = dict(hook_event_name="SessionStart", cwd=str(self.root), source=source)
                result = subprocess.run(
                    [sys.executable, "-I", "-B", str(SCRIPTS / "global_guard.py")],
                    cwd=self.root, input=json.dumps(event).encode(), capture_output=True,
                    check=True, timeout=20)
                output = json.loads(result.stdout)["hookSpecificOutput"]
                self.assertEqual(output["hookEventName"], "SessionStart")
                self.assertIn("$analysis-guard", output["additionalContext"])
        self.assertFalse((self.root / "analysis").exists())

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="guard plugin 中文 ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_script(self, script, *args, success=True):
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(script), *args],
                                cwd=self.root, capture_output=True, timeout=20)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout.decode()

    def test_marketplace_and_hook_command(self):
        marketplace = release.SOURCE / ".agents/plugins/marketplace.json"
        item, = json.loads(marketplace.read_bytes())["plugins"]
        self.assertEqual((release.SOURCE / item["source"]["path"]).resolve(), PLUGIN)
        meta = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_bytes())
        hooks = json.loads((PLUGIN / meta["hooks"]).read_bytes())["hooks"]
        self.assertEqual(set(hooks), {"SessionStart", "PreToolUse", "PostToolUse", "Stop"})
        entry = hooks["PreToolUse"][0]["hooks"][0]
        cmd = entry["commandWindows"] if os.name == "nt" else ["/bin/sh", "-c", entry["command"]]
        for command in ("Rscript analysis/p.R", "python analysis/p.py",
                        "matlab -batch analysis/p.m", "stata -b do analysis/p.do"):
            event = dict(hook_event_name="PreToolUse", cwd=str(self.root), tool_name="Bash",
                         tool_input={"command": command})
            result = subprocess.run(cmd, input=json.dumps(event).encode(), cwd=self.root,
                                    env=dict(os.environ, PLUGIN_ROOT=str(PLUGIN),
                                             ANALYSIS_GUARD_PYTHON=sys.executable),
                                    capture_output=True, check=True, timeout=20)
            output = json.loads(result.stdout)["hookSpecificOutput"]
            self.assertEqual(output["permissionDecision"], "deny")
        self.assertFalse((self.root / "analysis").exists())

    def test_init_preserves_existing_records(self):
        init = SCRIPTS / "init_project.py"
        self.run_script(init)
        registry = self.root / release.REGISTRY
        registry.write_bytes(b'{"datasets":[],"history":["fixture"]}')
        self.run_script(init)
        self.assertIn(b"fixture", registry.read_bytes())
        (self.root / release.GUARD).write_bytes(b"# custom")
        self.run_script(init, success=False)
        self.assertEqual((self.root / release.GUARD).read_bytes(), b"# custom")

    def test_upgrade_preview_and_apply(self):
        base = self.root / "analysis"
        base.mkdir()
        upgrade = release.SOURCE / "upgrade.py"
        for name in ("guard.py", "run_logged.py"):
            (base / name).write_bytes((release.SOURCE / "analysis" / name).read_bytes())
        original = (base / "guard.py").read_bytes()
        self.run_script(upgrade)
        self.assertEqual((base / "guard.py").read_bytes(), original)
        self.run_script(upgrade, "--apply")
        for name in ("guard.py", "run_logged.py"):
            self.assertEqual((base / name).read_bytes(), (SCRIPTS / name).read_bytes())
        (base / "runs").mkdir()
        self.run_script(upgrade, "--apply", success=False)
