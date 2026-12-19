"""Analysis Guard 隔离验收。Codex · v1.0.0 · 2026-12-17

用法：python -B -m unittest discover -s tests -p test_analysis_guard.py -v
只读项目中的门禁源码。测试子进程、默认配置、合成数据、审批和日志均位于临时目录。
"""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

SOURCE = Path(__file__).resolve().parents[1]
GUARD = "analysis/guard.py"
HOOK = ".codex/hooks/analysis_guard.py"
JOURNAL = "analysis/analysis_log.py"
WRAPPER = "analysis/run_logged.py"
PENDING = "analysis/runs/pending.json"
LOG = "analysis/log.jsonl"
REGISTRY = "analysis/registry.json"
PLAN = "analysis/plan.json"
CONFIG = "analysis/guard_config.json"
DECISIONS = ["D0_data_audit", "D1_model_selection"]
ENV = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
DATA = {"dataset_id": "D", "logical_table_id": "cohort", "path": "input.csv",
        "origin": "合成测试集", "status": "active"}
DEFINITIONS = {"exposure": "x", "outcome": "y", "inclusion": "完整观测"}
RESULT = {"n": 18, "coefficients": [
    {"term": "x", "estimate": 0, "se": 0.2, "ci": [-0.4, 0.4], "p": 1}
]}
CHILD = f"print('ANALYSIS_RESULT={json.dumps(RESULT)}')\n"
DIRECT = "python analysis/main.py"
NORMAL = f"python {WRAPPER} --plan-id P0 -- {DIRECT}"


def encode(obj):
    return json.dumps(obj, ensure_ascii=False)


def script(pid):
    return f"analysis/{'main' if pid == 'P0' else pid}.py"


def proposal(pid):
    spec = dict(DEFINITIONS, id=pid, model="OLS", formula="y ~ x + z",
                covariates=["z"], fixed_effects=[], random_effects=[],
                standard_errors="HC3", estimand="均值差", dataset_ids=["D"],
                version=1, script=script(pid))
    if pid.startswith("S"):
        spec.update(threat=f"测量误差来源 {pid}", change=f"替换测量值 {pid}",
                    expected_direction="趋向零", challenge="方向逆转",
                    stop_condition="完成指定比较后停止")
    if pid.startswith("E"):
        spec.update(purpose="合成数据接口验证")
    return spec


class GuardTests(unittest.TestCase):
    @staticmethod
    def source_file(name):
        return SOURCE / name

    def put(self, path, obj):
        (self.root / path).write_text(encode(obj) + "\n", encoding="utf-8")

    def read(self, path):
        return json.loads((self.root / path).read_text(encoding="utf-8"))

    def cli(self, *args, code=0, stdin=None):
        proc = subprocess.run([sys.executable, *args], cwd=self.root, env=ENV,
                              input=stdin, capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(proc.returncode, code, (args, proc.stdout, proc.stderr))
        self.assertNotIn("Traceback", proc.stderr)
        if code == 2:
            self.assertTrue(proc.stderr.strip(), "拦截需给出原因")
        return proc

    def hook(self, command="", *, tool="Bash", event="PreToolUse", deny=False, **extra):
        request = dict(hook_event_name=event, cwd=str(self.root), tool_name=tool,
                       tool_input={"command": command}, tool_use_id="fixture-1")
        request.update(extra)
        response = self.cli(HOOK, stdin=encode(request))
        body = json.loads(response.stdout or "{}")
        fields = body.get("hookSpecificOutput", {})
        if event == "PreToolUse":
            self.assertEqual(fields.get("permissionDecision") == "deny", deny,
                             (request, response.stdout, response.stderr))
            if deny:
                self.assertEqual(fields["hookEventName"], event)
                self.assertTrue(fields["permissionDecisionReason"].strip())
                return fields["permissionDecisionReason"]
        return body

    def approve(self, pid, code=0):
        decision = {"user_quote": f"合成测试专用，选择 {pid}", "user_choice": pid,
                    "rationale": "隔离验收", "presented_at": "2026-01-01T00:00:00+00:00"}
        if pid == "D0":
            decision["definitions"] = DEFINITIONS
        return self.cli(GUARD, "approve", pid, encode(decision), code=code)

    def propose(self, pid, *, approved=True):
        (self.root / script(pid)).write_text(CHILD, encoding="utf-8")
        self.cli(GUARD, "plan", encode(proposal(pid)))
        if approved:
            self.approve(pid)

    @classmethod
    def setUpClass(cls):
        # 只复制白名单代码，避免从真实项目带入数据、运行输出或用户审批记录。
        sandbox = tempfile.TemporaryDirectory(prefix="guard tests 中文 ")
        cls.addClassCleanup(sandbox.cleanup)
        cls.base = Path(sandbox.name)
        fixture = cls()
        fixture.root = cls.base / "template"
        for name in (GUARD, HOOK, WRAPPER, JOURNAL, "analysis/data_loader.py"):
            target = fixture.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cls.source_file(name), target)
        defaults = fixture.cli("-c", "import json; from analysis.guard import defaults; "
                               "print(json.dumps(defaults()))")
        for name, item in json.loads(defaults.stdout).items():
            target = fixture.root / "analysis" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(item if isinstance(item, str) else encode(item), encoding="utf-8")
        rows = ["x,y,z"] + [f"{i},{i % 2},{i % 3}" for i in range(20)]
        (fixture.root / DATA["path"]).write_text("\n".join(rows) + "\n", encoding="utf-8")
        fixture.cli(GUARD, "register", encode(DATA))
        fixture.approve("D0")
        fixture.propose("P0")
        fixture.hook(NORMAL)

    def setUp(self):
        self.root = self.base / self._testMethodName
        shutil.copytree(self.base / "template", self.root)

    def wrapper(self, pid="P0", *flags):
        return [WRAPPER, "--plan-id", pid, *flags, "--", sys.executable, script(pid)]

    def run_model(self, pid="P0", *flags, code=0):
        self.cli(*self.wrapper(pid, *flags), code=code)
        return self.read(PENDING)["run_id"]

    def payload(self):
        return dict(RESULT, run_id=self.read(PENDING)["run_id"], n_before=20, n_after=19,
                    software="Python 3.11", changes="首次运行", vs_primary="主模型",
                    conclusion="合成结果为零", next_action="归档")

    def record(self, *, code=0, **overrides):
        payload = self.payload()
        payload.update(overrides)
        self.cli(JOURNAL, "append", encode(payload), code=code)
        self.assertEqual((self.root / PENDING).exists(), code != 0)

    def test_01_unregistered_copy(self):
        shutil.copyfile(self.root / DATA["path"], self.root / "old.csv")
        self.assertIn("old.csv", self.hook(NORMAL, deny=True))
        self.cli(*self.wrapper(), code=2)
        self.assertFalse((self.root / PENDING).exists())

    def test_02_pending_blocks_other_tools(self):
        rid = self.run_model()
        for tool in ("Bash", "Read", "unknown_tool"):
            self.assertIn(rid, self.hook("git status", tool=tool, deny=True))

    def test_03_missing_coefficient_or_se(self):
        self.run_model()
        for coefficients in ([], [{"term": "x", "estimate": 0}], [{"term": "x", "se": 1}]):
            self.record(coefficients=coefficients, code=2)
            self.hook(NORMAL, deny=True)
        self.assertEqual((self.root / LOG).stat().st_size, 0)

    def test_04_unapproved_sensitivity(self):
        self.propose("S1", approved=False)
        self.hook(NORMAL.replace("P0", "S1").replace("main", "S1"), deny=True)
        self.cli(*self.wrapper("S1"), code=2)

    def test_05_ready_run_log_resume(self):
        self.hook(NORMAL)
        rid = self.run_model()
        self.assertIn("ANALYSIS_RESULT=", (self.root / f"analysis/runs/{rid}.out").read_text())
        self.hook(f"python {JOURNAL} append {shlex.quote(encode(self.payload()))}")
        self.record()
        self.assertEqual(self.read(LOG)["run_id"], rid)
        self.assertIn(rid, (self.root / "analysis/ANALYSIS_LOG.md").read_text(encoding="utf-8"))
        self.hook(NORMAL)

    def test_06_active_hash_changed(self):
        (self.root / DATA["path"]).write_text("x,y,z\n1,2,3\n")
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)

    def test_07_two_active_versions(self):
        registry = self.read(REGISTRY)
        (self.root / "copy.csv").write_bytes((self.root / DATA["path"]).read_bytes())
        registry["datasets"].append(dict(registry["datasets"][0], dataset_id="D2", path="copy.csv"))
        self.put(REGISTRY, registry)
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)

    def test_08_direct_fit(self):
        for cmd in (DIRECT, "stata -b do analysis/main.do", "Rscript analysis/main.R",
                    "git status && " + DIRECT):
            self.hook(cmd, deny=True)

    def test_09_placeholder_logs(self):
        self.run_model()
        for empty in ("", [], {}, None, "TODO", "TBD"):
            self.record(conclusion=empty, code=2)

    def test_10_wrong_run(self):
        self.run_model()
        self.record(run_id="another-run", code=2)

    def test_11_stale_data_approval(self):
        dataset = self.root / DATA["path"]
        dataset.write_bytes(dataset.read_bytes().replace(b"0,0,0", b"1,0,0"))
        registry = self.read(REGISTRY)
        registry["datasets"][0]["sha256"] = hashlib.sha256(dataset.read_bytes()).hexdigest()
        self.put(REGISTRY, registry)
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)

    def test_12_stale_spec_approval(self):
        plan = self.read(PLAN)
        plan["primary"]["standard_errors"] = "HC1"
        self.put(PLAN, plan)
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)

    def test_13_budget_exhausted(self):
        for pid in ("S1", "S2", "S3"):
            self.propose(pid)
        denied = self.cli(GUARD, "plan", encode(proposal("S4")), code=2)
        self.assertIn("预算", denied.stderr)
        self.cli(*self.wrapper("S4"), code=2)

    def test_14_repeated_sensitivity(self):
        self.propose("S1")
        pid = self.run_model("S1")
        self.record(vs_primary="替换测量值", threat_assessed="测量误差", expected_result="是",
                    impact="无影响", sufficient="是", stopped="完成比较")
        second = self.run_model("S1")
        self.assertNotEqual(pid, second)
        self.hook("git status", deny=True)
        self.assertEqual(len(self.read(PLAN)["sensitivity"]), 1)

    def test_15_exploratory_flag(self):
        self.propose("E1")
        self.cli(*self.wrapper("E1"), code=2)
        self.run_model("E1", "--exploratory")
        self.record(vs_primary="探索目的")
        self.assertTrue(self.read(LOG)["exploratory"])
        self.assertIn("不进正文", (self.root / "analysis/ANALYSIS_LOG.md").read_text(encoding="utf-8"))

    def test_16_pending_can_read_current_output(self):
        rid = self.run_model()
        self.hook(f"cat analysis/runs/{rid}.out")

    def test_17_pending_deny_other_reads_or_runs(self):
        rid = self.run_model()
        self.hook("cat input.csv", deny=True)
        self.hook(f"cat analysis/runs/{rid}.out && git status", deny=True)
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)
        self.assertEqual(self.read(PENDING)["run_id"], rid)

    def test_18_child_error(self):
        (self.root / script("P0")).write_text("raise SystemExit(7)\n", encoding="utf-8")
        rid = self.run_model(code=7)
        self.hook("git status", deny=True)
        self.cli(JOURNAL, "append", encode({"run_id": rid, "error": "合成进程退出码 7",
                                           "next_action": "检查脚本"}))
        self.assertEqual(self.read(LOG)["status"], "failed")
        self.hook("git status")

    def test_19_post_does_not_duplicate_run(self):
        rid = self.run_model()
        for _ in range(2):
            self.hook(NORMAL, event="PostToolUse", tool_response="short")
        self.assertEqual(self.read(PENDING)["run_id"], rid)
        files = [p.stem for p in (self.root / "analysis/runs").glob("*.json") if p.name != "pending.json"]
        self.assertEqual(files, [rid])
        self.record()
        self.hook(NORMAL, event="PostToolUse", tool_response="short")
        self.assertFalse((self.root / PENDING).exists())

    def test_20_concurrent_runs(self):
        # 文件握手确保第二次调用发生在第一个子进程确实运行时。
        slow = ("from pathlib import Path\nimport time\nPath('started').touch()\n"
                "for _ in range(500):\n    if Path('resume').exists(): break\n    time.sleep(.02)\n")
        (self.root / script("P0")).write_text(slow + CHILD, encoding="utf-8")
        with subprocess.Popen([sys.executable, *self.wrapper()], cwd=self.root, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                limit = time.monotonic() + 5
                while not (self.root / "started").exists() and time.monotonic() < limit:
                    time.sleep(.02)
                self.assertTrue((self.root / "started").exists())
                self.cli(*self.wrapper(), code=2)
                self.assertIsNone(proc.poll())
            finally:
                (self.root / "resume").touch()
                _, err = proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, 0, err)

    def test_21_log_tamper(self):
        self.run_model()
        self.record()
        row = self.read(LOG)
        row["conclusion"] = "改写"
        self.put(LOG, row)
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)

    def test_22_pending_deleted(self):
        self.run_model()
        (self.root / PENDING).unlink()
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)

    def test_23_status_only(self):
        self.put(f"analysis/decisions/{DECISIONS[1]}.json", {"status": "approved"})
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)

    def test_24_broken_config_ordinary_command(self):
        (self.root / CONFIG).write_text("{")
        self.hook("git status")

    def test_25_broken_config_model(self):
        (self.root / CONFIG).write_text("{")
        self.hook(NORMAL, deny=True)
        self.cli(*self.wrapper(), code=2)

    def test_26_stop_loop(self):
        self.run_model()
        blocked = self.hook(event="Stop", stop_hook_active=False)
        self.assertEqual(blocked["decision"], "block")
        self.assertIn("日记", blocked["reason"])
        self.assertNotEqual(self.hook(event="Stop", stop_hook_active=True).get("decision"), "block")
        self.assertTrue((self.root / PENDING).exists())

    def test_27_data_path_in_patch(self):
        for line in ("open('input.csv')", "glob.glob('*.csv')"):
            self.hook(f"*** Begin Patch\n*** Update File: analysis/main.py\n@@\n+{line}\n*** End Patch",
                      tool="apply_patch", deny=True)
            (self.root / script("P0")).write_text(line)
            self.cli(*self.wrapper(), code=2)

    def test_28_windows_paths(self):
        for cmd in (r'py -3 "C:\临时 测试\analysis\main.py"',
                    r'"C:\Program Files\Stata\stata-mp.exe" -b do "analysis\模型.do"'):
            self.hook(cmd, deny=True)

    def test_29_registered_archived_data(self):
        shutil.copyfile(self.root / DATA["path"], self.root / "old.csv")
        self.cli(GUARD, "register", encode(dict(DATA, dataset_id="old", path="old.csv",
                                                status="deprecated")))
        self.hook(NORMAL)
        self.run_model()

    def test_30_control_edits(self):
        for field in ('"max_sensitivity": 99', '"journal": false'):
            patch = f"*** Begin Patch\n*** Update File: {CONFIG}\n@@\n+{field}\n*** End Patch"
            self.hook(patch, tool="apply_patch", deny=True)
        self.hook(f"echo '{{}}' > {CONFIG}", deny=True)
        self.hook(f"python {GUARD} approve P0 '{{}}'", deny=True)

    def test_31_result_matches_output(self):
        self.run_model()
        self.record(n=17, code=2)
        self.record(coefficients=[dict(RESULT["coefficients"][0], estimate=2)], code=2)

    def test_32_post_fallback(self):
        for _ in range(2):
            self.hook(DIRECT, event="PostToolUse", tool_response="synthetic result")
        rid = self.read(PENDING)["run_id"]
        self.assertIn("synthetic result", (self.root / f"analysis/runs/{rid}.out").read_text())
        self.hook("git status", deny=True)

    def test_33_session_start(self):
        rid = self.run_model()
        request = dict(hook_event_name="SessionStart", cwd=str(self.root), source="resume")
        output = json.loads(self.cli(HOOK, stdin=encode(request)).stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "SessionStart")
        summary = output["additionalContext"]
        self.assertIn(rid, summary)
        self.assertIn(self.read(REGISTRY)["datasets"][0]["sha256"][:12], summary)
        self.assertIn("日记", summary)

    def test_34_patch_must_match_preview(self):
        rid = self.run_model()
        line = self.cli(JOURNAL, "preview", encode(self.payload())).stdout.strip()
        patch = f"*** Begin Patch\n*** Update File: {LOG}\n@@\n+{line}\n*** End Patch"
        self.hook(patch.replace(rid, "wrong-id"), tool="apply_patch", deny=True)
        self.hook(patch, tool="apply_patch")
        # 两次真实 hook 调用之间，在临时目录模拟一次追加操作。
        with (self.root / LOG).open("a", encoding="utf-8") as log:
            log.write(line + "\n")
        self.hook(patch, tool="apply_patch", event="PostToolUse")
        self.assertFalse((self.root / PENDING).exists())
        self.assertEqual(self.read(LOG)["run_id"], rid)
        self.hook(NORMAL)

    def test_35_append_correction(self):
        rid = self.run_model()
        self.record()
        first = (self.root / LOG).read_bytes()
        correction = {"run_id": rid, "reason": "更正措辞", "updates": {"conclusion": "估计值为零"}}
        self.cli(JOURNAL, "correct", encode(correction))
        updated = (self.root / LOG).read_bytes()
        self.assertTrue(updated.startswith(first))
        self.assertEqual(json.loads(updated[len(first):])["kind"], "correction")
        self.hook(NORMAL)

    def test_36_unapproved_primary(self):
        for decision in DECISIONS:
            path = f"analysis/decisions/{decision}.json"
            original = self.read(path)
            self.put(path, dict(original, status="pending"))
            self.hook(NORMAL, deny=True)
            self.cli(*self.wrapper(), code=2)
            self.put(path, original)

    def test_37_interrupted_before_child(self):
        # 只创建运行快照，退出进程以释放操作系统锁，模拟未能启动子进程。
        self.cli("-c", "import sys; sys.path.insert(0,'analysis'); import guard, analysis_log as j\n"
                 "cmd = [sys.executable, 'analysis/main.py']\n"
                 "with j.lock(): j.begin(cmd, guard.check('P0', False, cmd))")
        rid = self.read(PENDING)["run_id"]
        self.cli(*self.wrapper(), code=2)
        self.cli(JOURNAL, "recover")
        self.assertEqual(self.read(PENDING)["status"], "interrupted")
        self.cli(JOURNAL, "append", encode({"run_id": rid, "error": "进程启动前已中断",
                                           "next_action": "核实运行环境"}))
        self.hook(NORMAL)

    def test_38_read_only_commands_do_not_run_models(self):
        for command in (f"git diff {WRAPPER}", f"cat {WRAPPER}", f"cat {JOURNAL}",
                        "cat analysis/main.py"):
            self.hook(command)
            self.hook(command, event="PostToolUse", tool_response="source text")
            self.assertFalse((self.root / PENDING).exists())

    def test_39_unapproved_script_edit(self):
        patch = "*** Begin Patch\n*** Update File: analysis/main.py\n@@\n+print(42)\n*** End Patch"
        self.hook(patch, tool="apply_patch")
        self.hook(patch.replace("main.py", "S1.py"), tool="apply_patch", deny=True)
        self.propose("S1", approved=False)
        self.hook(patch.replace("main.py", "S1.py"), tool="apply_patch", deny=True)
        self.approve("S1")
        self.hook(patch.replace("main.py", "S1.py"), tool="apply_patch")

    def test_40_unregistered_plan(self):
        self.hook(NORMAL.replace("P0", "S9"), deny=True)
        self.cli(WRAPPER, "--plan-id", "S9", "--", sys.executable, script("P0"), code=2)
        self.cli(*self.wrapper("P0", "--exploratory"), code=2)


    def test_41_budget_authorization_and_mirror(self):
        answer = {"max_sensitivity": 1, "user_quote": "合成审批测试", "user_choice": "仅一项",
                  "rationale": "模拟缩小预算", "presented_at": "2026-01-01T00:00:00+00:00"}
        self.hook(f"python {GUARD} budget '{encode(answer)}'", deny=True)
        self.cli(GUARD, "budget", encode(answer))
        self.assertEqual(self.read(CONFIG)["max_sensitivity"], 1)
        self.assertEqual(self.read(PLAN)["budget"]["max_sensitivity"], 1)
        self.propose("S1")
        self.cli(GUARD, "plan", encode(proposal("S2")), code=2)

    def test_42_r_loader_and_script_binding(self):
        spec = dict(proposal("P0"), script="analysis/main.R", version=2)
        self.cli(GUARD, "plan", encode(spec))
        self.approve("P0")
        r = self.root / spec["script"]
        r.write_text('read.csv(Sys.getenv("ANALYSIS_DATA_D"))', encoding="utf-8")
        self.hook(NORMAL.replace(DIRECT, "Rscript analysis/main.R"))
        self.hook(NORMAL, deny=True)
        r.write_text('read.csv("input.csv")', encoding="utf-8")
        self.hook(NORMAL.replace(DIRECT, "Rscript analysis/main.R"), deny=True)

    def test_43_registry_switch(self):
        copy = self.root / "new.csv"
        copy.write_bytes((self.root / "input.csv").read_bytes())
        new = dict(DATA, dataset_id="V2", path="new.csv")
        self.cli(GUARD, "register", encode(new), code=2)
        self.cli(GUARD, "register", encode(dict(new, replace_ids=["D"])))
        self.assertEqual(self.read(REGISTRY)["datasets"][0]["status"], "deprecated")
        self.hook(NORMAL, deny=True)

    def test_44_loader_environment(self):
        child = ("from data_loader import resolve\n"
                 "import os\n"
                 "assert str(resolve('D')) == os.environ['ANALYSIS_DATA_D']\n")
        (self.root / script("P0")).write_text(child + CHILD, encoding="utf-8")
        self.run_model()
        self.record()
        self.hook(NORMAL)


if __name__ == "__main__":
    unittest.main()
