# 隔离验收记录

## 1.1.2 · SessionStart 输出协议

2026-12-19，在 Windows 和 Python 3.12.3 下执行 `python -B -X utf8 -m unittest discover -s tests`，共 103 项，102 项通过，1 项因创建目录符号链接缺少权限而跳过。

- 未初始化的全局插件、已初始化的插件和单项目入口均解析整段 stdout，检查 `hookSpecificOutput.hookEventName` 和 `additionalContext`。另测登记表损坏的情况，确保已经生成的摘要和错误提示一起封装为一个 JSON 对象。
- 四个事件的隔离测试覆盖启动摘要、待记账拦截、PostToolUse 兜底与去重、Stop 防循环。仅使用临时目录和合成样本。
- 本机 Codex CLI 0.179.0-alpha.5.1 重新审核插件后，原故障场景的 `hook/completed` 事件显示 SessionStart 为 `completed`。同一临时会话的 PreToolUse 和 Stop 也已完成。独立客户端未能创建命令进程，该次会话没有产生 PostToolUse 事件。

### Windows 目录符号链接补测

首次全量测试跳过的 `test_install.InstallTest.test_link_refused` 已在 Windows 单独通过。普通进程创建目录符号链接时收到 WinError 1314，测试辅助程序仅将临时链接的创建交给经 UAC 授权的 PowerShell。安装器和原用例断言仍以普通权限运行。补测核实了以下结果。

- `analysis` 为真实目录符号链接，重解析标记为 `0xA000000C`，目标为临时工作树外的测试目录。
- 安装器以非零状态退出，外部目标目录为空，工作树中没有新增 `.agents`、`.codex/hooks.json` 或 `AGENTS.md`。
- 单项结果为 `Ran 1 test in 3.717s — OK`，跳过 0 项。合并首次全量和独立补测，103 个用例均已通过。

## 1.1.1 · 全局插件与单项目兼容性

2026-12-18，在 Windows、Python 3.14.9 下执行 `python -B -X utf8 -m unittest discover -s tests`。共 101 项，100 项通过，1 项跳过，无失败。当前 Windows 账户无法在临时目录创建目录符号链接，跳过了旧安装器的链接拒绝测试。

- 旧版 51 项包含原有 44 项流程检查和 7 项项目安装测试。
- 插件版在临时目录复用 44 项流程检查，验证全局调度器与插件自带程序。另有 6 项检查命令与脚本绑定、跨项目隔离、工作区模块隔离、市场与钩子启动、初始化及旧版升级。
- 在独立的临时 Codex 配置中执行市场添加、插件安装、`hooks/list` 和 `skills/list`，识别出 1 个插件技能与 4 个待信任的钩子。实际启用前仍需用户审核。
- 这些测试仅使用合成输入。解释器绑定测试不拟合模型，未覆盖 Linux、macOS 或真实 Stata 环境，未代替用户完成受信任会话中的端到端验证。

## 1.0.0 · 2026-12-17 · Linux / Python 3.12.14 · 初次验证

运行 `python3 -B -m unittest discover -s tests -v`，51 项通过，无失败、无跳过。原始数据、真实模型和真实用户决策均未参与测试。前 44 项调用命令行或模拟 Codex 事件，后 7 项在临时 Git 仓库中验收安装。Windows 路径为模拟输入，未在 Windows、真实 R/Stata 或经用户信任的 Codex 会话中端到端运行。

| 编号 | 场景 | 预期 | 实际 | 结果 |
|---|---|---|---|---|
| 01 | 未登记的历史数据副本 | 双重拦截 | 符合预期 | PASS |
| 02 | 未记账调用其他工具 | 拒绝并指出 run_id | 符合预期 | PASS |
| 03 | 缺系数或 SE | 拒绝，保留 pending | 符合预期 | PASS |
| 04 | S1 未批准 | 拒绝 | 符合预期 | PASS |
| 05 | 完整审批与记账 | 运行并恢复放行 | 符合预期 | PASS |
| 06 | active 内容变化 | 拒绝 | 符合预期 | PASS |
| 07 | 同一逻辑表两个 active | 拒绝 | 符合预期 | PASS |
| 08 | 直接或组合调用模型 | 拒绝 | 符合预期 | PASS |
| 09 | 空壳占位日志 | 拒绝 | 符合预期 | PASS |
| 10 | 错误 run_id | 拒绝 | 符合预期 | PASS |
| 11 | 数据变化后沿用旧审批 | 拒绝 | 符合预期 | PASS |
| 12 | 变更标准误后沿用旧审批 | 拒绝 | 符合预期 | PASS |
| 13 | 预算满后申请 S4 | 拒绝 | 符合预期 | PASS |
| 14 | 相同 S1 重跑 | 不另占额度，产生新 run_id | 符合预期 | PASS |
| 15 | 探索性标志 | 缺失时拒绝，携带时标注不进正文 | 符合预期 | PASS |
| 16 | 只读当前输出 | 放行 | 符合预期 | PASS |
| 17 | 读取无关文件或重跑 | 拒绝 | 符合预期 | PASS |
| 18 | 子进程报错 | 留存失败记录，补记后放行 | 符合预期 | PASS |
| 19 | PostToolUse 重复触发 | 无重复归档 | 符合预期 | PASS |
| 20 | 并发运行 | 第二次拒绝 | 符合预期 | PASS |
| 21 | 改写历史日记 | 检测并阻断 | 符合预期 | PASS |
| 22 | 删除 pending | 从归档发现未记账 | 符合预期 | PASS |
| 23 | 仅填 approved | 拒绝 | 符合预期 | PASS |
| 24 | 配置损坏且普通命令 | 放行 | 符合预期 | PASS |
| 25 | 配置损坏且模型命令 | 拒绝 | 符合预期 | PASS |
| 26 | Stop 防循环 | 首次阻断，再次保留 pending | 符合预期 | PASS |
| 27 | 硬编码与通配符 | 脚本补丁和执行均拒绝 | 符合预期 | PASS |
| 28 | Windows 路径模拟 | 识别直接启动 | 符合预期 | PASS |
| 29 | 已登记历史版 | 不重复拦截 | 符合预期 | PASS |
| 30 | 修改配置或自行审批 | 拦截 | 符合预期 | PASS |
| 31 | 结构化输出与日记不符 | 拒绝 | 符合预期 | PASS |
| 32 | 未捕获执行的 Post 兜底 | 保留一份输出 | 符合预期 | PASS |
| 33 | 恢复会话 | 显示摘要和待办 | 符合预期 | PASS |
| 34 | 预览后补丁追加 | 拒绝错误 ID，正确记录归档 | 符合预期 | PASS |
| 35 | 追加更正 | 旧行保留 | 符合预期 | PASS |
| 36 | D0 或 D1 未批 | 拒绝 | 符合预期 | PASS |
| 37 | 模拟 wrapper 中断 | 恢复并记录 | 符合预期 | PASS |
| 38 | 普通脚本只读 | 不误报运行 | 符合预期 | PASS |
| 39 | 脚本编辑审批 | 仅批准后放行 | 符合预期 | PASS |
| 40 | 未知计划或标志不符 | 拒绝 | 符合预期 | PASS |
| 41 | 预算变更 | 保留独立审批并同步上限 | 符合预期 | PASS |
| 42 | R 读取方式与脚本绑定 | 受控路径放行，写死路径拒绝 | 符合预期 | PASS |
| 43 | 切换版本 | 要求显式确认，旧审批失效 | 符合预期 | PASS |
| 44 | 子进程数据环境 | loader 与受控路径相符 | 符合预期 | PASS |
| 45 | 已有同名代码不同 | 安装前停止 | 符合预期 | PASS |
| 46 | 同层双配置源 | 安装前停止 | 符合预期 | PASS |
| 47 | 内联 TOML | 保留旧定义且不新增 JSON | 符合预期 | PASS |
| 48 | JSON 与已有记录 | 保留原有配置、数据和登记 | 符合预期 | PASS |
| 49 | 符号链接 | 拒绝写入外部 | 符合预期 | PASS |
| 50 | 预览、安装、重复安装 | 预览无写入，可重复安装并启动 | 符合预期 | PASS |
| 51 | 源仓库有运行记录 | 新项目仍使用空白模板 | 符合预期 | PASS |

## 首次安装的 hooks.json 差异

```diff
diff --git a/.codex/hooks.json b/.codex/hooks.json
new file mode 100644
index 0000000..6b9a46e
--- /dev/null
+++ b/.codex/hooks.json
@@ -0,0 +1,55 @@
+{
+  "hooks": {
+    "SessionStart": [
+      {
+        "matcher": "startup|resume|clear|compact",
+        "hooks": [
+          {
+            "type": "command",
+            "command": "python3 \"$(git rev-parse --show-toplevel)/.codex/hooks/analysis_guard.py\"",
+            "commandWindows": "py -3 -c \"import runpy, subprocess; runpy.run_path(subprocess.check_output(['git','rev-parse','--show-toplevel']).decode().strip()+'/.codex/hooks/analysis_guard.py', run_name='__main__')\"",
+            "timeout": 120
+          }
+        ]
+      }
+    ],
+    "PreToolUse": [
+      {
+        "matcher": "*",
+        "hooks": [
+          {
+            "type": "command",
+            "command": "python3 \"$(git rev-parse --show-toplevel)/.codex/hooks/analysis_guard.py\"",
+            "commandWindows": "py -3 -c \"import runpy, subprocess; runpy.run_path(subprocess.check_output(['git','rev-parse','--show-toplevel']).decode().strip()+'/.codex/hooks/analysis_guard.py', run_name='__main__')\"",
+            "timeout": 120
+          }
+        ]
+      }
+    ],
+    "PostToolUse": [
+      {
+        "matcher": "Bash|apply_patch",
+        "hooks": [
+          {
+            "type": "command",
+            "command": "python3 \"$(git rev-parse --show-toplevel)/.codex/hooks/analysis_guard.py\"",
+            "commandWindows": "py -3 -c \"import runpy, subprocess; runpy.run_path(subprocess.check_output(['git','rev-parse','--show-toplevel']).decode().strip()+'/.codex/hooks/analysis_guard.py', run_name='__main__')\"",
+            "timeout": 120
+          }
+        ]
+      }
+    ],
+    "Stop": [
+      {
+        "hooks": [
+          {
+            "type": "command",
+            "command": "python3 \"$(git rev-parse --show-toplevel)/.codex/hooks/analysis_guard.py\"",
+            "commandWindows": "py -3 -c \"import runpy, subprocess; runpy.run_path(subprocess.check_output(['git','rev-parse','--show-toplevel']).decode().strip()+'/.codex/hooks/analysis_guard.py', run_name='__main__')\"",
+            "timeout": 120
+          }
+        ]
+      }
+    ]
+  }
+}
```
