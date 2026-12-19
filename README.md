# Codex-analysis-guard · 分析闸门

分析闸门是一套用于 Codex 研究项目的技能和 Hooks。它在模型拟合前核对数据版本与用户审批，限制敏感性分析数量，并在每次回归后要求先记日记。

| 闸门 | 何时暂停 |
|---|---|
| 数据来源 | 发现未登记文件、同一逻辑表有多个有效版本，或文件哈希发生变化 |
| 分析日记 | 上次运行尚未记账，或成功记录缺少规格、样本量、系数或标准误 |
| 敏感性预算 | 已批项目超出预算，或探索性分析没有明确标记 |
| 用户决策 | 数据、主模型或当前分析计划缺少有效审批 |

**全局插件 1.1.2 · Python 3.11+ 标准库 · 支持 Python、R、MATLAB、Stata**
模型本身需要的统计软件及依赖由研究项目提供。这里仅含空白研究模板和合成测试，不提供预先批准的模型。

[插件技能](plugins/analysis-guard/skills/analysis-guard/SKILL.md) · [插件钩子](plugins/analysis-guard/hooks/hooks.json) · [验收记录](TESTING.md) · [Codex Hooks 文档](https://developers.openai.com/codex/hooks/)

## 全局安装

在支持插件和 Hooks 的 Codex 中运行以下命令。同一用户安装一次，现有项目和新项目都可使用。

```sh
codex plugin marketplace add Ezerruier/Codex-analysis-guard
codex plugin add analysis-guard@analysis-guard
```

也可以把仓库克隆到研究项目之外，进入仓库根目录，把第一条命令换成 `codex plugin marketplace add .`。使用本地市场时请保留克隆目录。

1. 在 Codex 设置的 Hooks 页面或 CLI 的 `/hooks` 审核并信任 `analysis-guard@analysis-guard` 的 SessionStart、PreToolUse、PostToolUse 和 Stop。钩子更新后按提示重新审核。
2. 在目标项目新开会话，调用 `$analysis-guard`。普通会话不写入分析文件。首次做分析时，技能会引导 Codex 在目标根目录运行插件的 `scripts/init_project.py`，初始化独立的程序、登记表、审批模板和空白日记。已有冲突时停止，不覆盖现有记录。
3. 每个研究项目单独审批、运行和记账。切换研究项目时请在目标项目打开会话，防止混用记录。未初始化时，钩子会拦截可识别的直接拟合命令，并提示初始化。

### 解释器设置

钩子自身需要 Python 3.11+。Windows 默认使用 `py -3` 或 `python.exe`，macOS 和 Linux 默认使用 `python3`。若要指定钩子解释器，请在启动 Codex 之前设置 `ANALYSIS_GUARD_PYTHON`。

| 模型入口 | 环境变量 | 用户配置键 | 包装器中 `--` 后的参数示例 |
|---|---|---|---|
| Python | `ANALYSIS_GUARD_PYTHON` | `python` | `python analysis/main.py` |
| R | `ANALYSIS_GUARD_RSCRIPT` | `rscript` | `Rscript --vanilla analysis/main.R` |
| MATLAB | `ANALYSIS_GUARD_MATLAB` | `matlab` | `matlab -batch analysis/main.m` |
| Stata | `ANALYSIS_GUARD_STATA` | `stata` | Windows 用 `StataMP-64 /e do analysis/main.do`，其他平台用 `stata -b do analysis/main.do` |

模型解释器优先使用显式程序路径，其次使用环境变量、`$CODEX_HOME/analysis-guard.json`（默认 `~/.codex/analysis-guard.json`）中对应的键，最后查找 PATH。文件是可选的 JSON 对象，值为可执行文件的绝对路径，不含额外参数。它只配置模型程序。普通 `python` 默认沿用包装器解释器，指定 Python 小版本或 `py -3` 时沿用该命令。MATLAB 和 R 还支持 MATLABROOT 和 R_HOME。

批准脚本后，只执行与计划一致的单条命令。MATLAB 包装器通过环境变量传递脚本路径，遇到同名 `.p` 文件时停止。数据使用 `ANALYSIS_DATA_<ID>` 获取。不要直接把上表中的参数作为独立命令运行。

### 从原有项目安装迁移

已安装插件的项目无需重复执行旧安装器。先核实全局钩子已受信任，再用 `/hooks` 检查并停用重复的项目级 Analysis Guard 条目，保留其他钩子。旧信任记录不自动转移。

原版 1.0.0 项目如果从未创建 `analysis/runs/`，可在项目根目录用 `python3 /path/to/Codex-analysis-guard/upgrade.py` 预览，核对后加 `--apply`。该脚本仅升级哈希匹配的 `guard.py` 和 `run_logged.py`。已有运行记录或代码修改时请先备份并人工核对，不要删除运行目录。已有 1.1.0 插件项目可继续使用原有分析程序。

## 单项目安装（保留的 1.0.0 方式）

此方式支持 Python、Rscript 和 Stata。需要 MATLAB 或全局生效时，请使用上面的插件。

在研究项目之外获取发行仓库。先审阅代码和预览结果，再执行第二条安装命令。将路径替换为目标 Git 工作树的根目录。

```bash
git clone https://github.com/Ezerruier/Codex-analysis-guard.git
cd Codex-analysis-guard
python3 scripts/install_analysis_guard.py "/path/to/research"
python3 scripts/install_analysis_guard.py "/path/to/research" --apply
```

Windows 可用 `py -3` 代替 `python3`。安装器会向 AGENTS.md 添加四行规则，复制技能与程序，按需创建空白状态文件，保留已有研究记录。遇到不同版本的同名代码、冲突配置或 pending 会停止。若已有项目内联 hooks，安装器向 TOML 追加规则，否则合并到 JSON。安装后在目标仓库检查差异及已有状态文件的兼容性。

1. 在 Codex 运行 `/hooks`，审核并信任新增命令。定义变更后需重新信任。
2. 新开会话或重启 Codex，确认 SessionStart 有分析摘要并能识别 `$analysis-guard`。

真实研究在受控的项目内进行。安装器不改项目的 Git 忽略策略。运行输出、审批原话、登记路径和日志可能包含受控信息，提交或共享前须逐项核查，切勿向本公开仓库上传这些文件。

## 三条日常流程

以下命令在目标仓库根目录运行。登记、计划、审批和预算写入由用户在独立终端执行。Codex 应先在对话中给四段决策单，收到回答后按原话准备 JSON 供用户核对。以下文件名是输入示例，只有审核后才可使用。命令支持单个 JSON 参数或 UTF-8 标准输入。示例采用 Bash 重定向，PowerShell 可使用 `Get-Content -Raw -Encoding utf8 文件名 | py -3 analysis/guard.py plan`，并将管道输出编码设为 UTF-8。

### 1. 审计、登记、确认 D0

```bash
python3 analysis/guard.py audit
python3 analysis/guard.py register < dataset.json
python3 analysis/guard.py approve D0 < d0-answer.json
```

先比较来源、逻辑表、大小、行数和哈希，再由用户裁决。每个候选文件各登记一次。登记对象示例仅说明格式。

```json
{
  "dataset_id": "cohort_1", "logical_table_id": "cohort",
  "path": "data/cohort.csv", "origin": "填写已核实的迁移批次与原始版本",
  "status": "active", "created_at": null
}
```

推荐提供审计时确认的 sha256，程序自动计算并核对。时间或行数无法核实时保留 null。对有表头的 UTF-8 CSV/TSV 自动数行，其他格式须另行核实 n_rows。历史版用 deprecated 或 forbidden。切换 active 时提交新 ID 并显式列出 replace_ids，旧版原件不动，登记变更有历史记录。

每份审批 JSON 必填 `presented_at`（带时区的 ISO 8601 决策单呈现时间）、`user_choice`、`user_quote`（真实原话）和 `rationale`。D0 另含 `definitions` 对象，内有 exposure、outcome、inclusion。如用户同时批准不同定义，可在 definitions.variants 下按 S1、E1 等 ID 指定各自的三项完整定义。批准时绑定当前全部 active 版本，变更后须重审。

### 2. 选定 P0、执行、立即记账

决策单列明数据、2–3 个候选模型、推荐理由和选择后果。用户作答后，以 [plan.json](analysis/plan.json) 的 primary 对象为模板，填写实际定义、公式、模型、估计量、协变量、固定与随机效应、标准误、dataset_ids 和脚本路径，version 从 1 开始。提交单个对象，列表无项目时用空数组。

```bash
python3 analysis/guard.py plan < p0.json
python3 analysis/guard.py approve P0 < d1-answer.json
```

只有 D0 和 D1 有效后才写模型。每次只拟合一个模型。Python 用 `from data_loader import resolve` 后调用 `resolve("cohort_1")`。R 和 Stata 从环境读取 `ANALYSIS_DATA_cohort_1`。不写数据文件路径或通配符。脚本与数据路径均相对 Git 根目录登记。Stata 批处理在独立运行目录执行并收集同名 .log 或 .smcl。

```bash
python3 analysis/run_logged.py --plan-id P0 -- python3 analysis/main.py
python3 analysis/analysis_log.py status
```

读取当前 `analysis/runs/<run_id>.out`。按真实输出补写，以下仅示意字段和类型，不能照抄作为研究证据。用 `python3 analysis/analysis_log.py append '单个JSON对象'` 提交。

```json
{
  "run_id": "当前运行ID", "n_before": 20, "n_after": 19, "n": 18,
  "coefficients": [{"term": "x", "estimate": 0, "se": 0.2, "ci": [-0.4, 0.4], "p": 1}],
  "software": "实际模型库与软件版本", "changes": "首次运行", "vs_primary": "主模型",
  "conclusion": "根据原始输出填写", "next_action": "说明下一步"
}
```

模型可在输出中单独打印一行 `ANALYSIS_RESULT=` 加一个 JSON 对象，包含上述样本量和系数数组，程序会核对所提供的字段。普通控制台文本需要人工核对。缺 CI 或 p 时在对应项写明 not_applicable 原因。JSONL 校验通过且 Markdown 已渲染后才清 pending。模型、数据、命令、版本及审批从运行快照自动补入。

### 3. 申请 S1

明确一个具体威胁、为什么值得检验、预期方向、推翻主结论的条件和停止条件。收到用户选择后在完整模型规格上增加 `threat`、`change`、`expected_direction`、`challenge`、`stop_condition`，ID 改为 S1，另登记对应脚本。

```bash
python3 analysis/guard.py plan < s1.json
python3 analysis/guard.py approve S1 < s1-answer.json
python3 analysis/run_logged.py --plan-id S1 -- Rscript analysis/s1.R
```

最后一条须在批准且完成相应脚本后执行。日记另写 threat_assessed、expected_result、impact、sufficient、stopped 五段简短文字。满足停止条件即停。默认 3 项，已批 ID 与规格哈希组合去重，保留历史消耗。新数据、P0 或 S* 规格版本变化可能产生新组合。需要调整时，用户在独立终端使用 `python3 analysis/guard.py budget < budget-answer.json`，输入四个审批字段及整数 max_sensitivity，自动同步配置和计划镜像。

E* 需独立审批并写 purpose，运行时在双横线前加 `--exploratory`。结果标记“exploratory，不进正文”。进入正式研究须另行获批并重新运行。

## 失败与更正

- 失败仍须 append，提交 run_id、error、next_action，可加 partial_results。禁止伪造系数。
- 遗留 RUNNING 时确认子进程已退出，执行 `python3 analysis/analysis_log.py recover` 后核对输出再补记。已追加但未完成渲染时使用 render。状态冲突时保留原件并核实可信备份。
- 要更正已完成日记，经用户确认后用 `python3 analysis/analysis_log.py correct` 输入 run_id、reason、updates 对象。更正只追加，不覆盖。
- 切换版本或模型规格后重新提交对应决策单，修改计划必须提高 version。历史 approved 标签不能替代运行前哈希复核。

## 能力边界

| 规则 | Codex Hook | wrapper 独立检查 | 需要人和技能确认 |
|---|---|---|---|
| 来源 | 检查脚本补丁与运行前冲突 | 校验 active、文件哈希、计划绑定和路径 | 迁移出处、不同文件是否为同一逻辑表 |
| 日记 | pending 限制、Stop、PostToolUse 兜底 | 加锁、留存快照和原始输出，复核日志 | 普通文本中的数字、脚本是否仅拟合一次 |
| 预算 | 检查 ID、审批、额度 | 同一套规则，重复规格不另计 | 科学威胁是否重复、何时停止、正文引用 |
| 决策 | 拦截可识别的管理写入和未审批模型 | 审批字段和规格哈希 | 原话真实性、脚本是否忠实实现获批规格 |

PreToolUse 只覆盖 Codex 发送的事件。命令与源码检查有误判和漏判的可能，外部 shell、动态生成的代码与仓库写权限均超出其完整控制范围。四门开关默认全开，journal 开关仅影响 Hook 的额外预检，已知 pending 和 wrapper 记账始终强制。配置只允许用户在明确授权下调整。需要更强审计时可独立管理审批文件、保护分支或在仓库外留存只读日志。

## 反馈与参与

[报告问题](https://github.com/Ezerruier/Codex-analysis-guard/issues/new?template=bug_report.yml) · [提出建议](https://github.com/Ezerruier/Codex-analysis-guard/issues/new?template=feature_request.yml) · [查看提交检查表](.github/pull_request_template.md)

公开反馈请使用合成数据，移除本地路径和身份信息。不要附上真实数据、原始日志、审批原话或凭证。

## 项目布局与测试

- `.agents/skills/analysis-guard/SKILL.md` 与 `AGENTS.md` 规定决策流程。
- `.codex/hooks.json` 注册 SessionStart、PreToolUse、PostToolUse、Stop，使用 `.codex/hooks/analysis_guard.py` 分发。
- `analysis/guard.py` 与 `data_loader.py` 共用登记、审批及运行校验。状态模板在同目录与 decisions/。
- `analysis/run_logged.py` 与 `analysis_log.py` 负责运行、恢复及日志。运行时才创建 runs/。
- `scripts/install_analysis_guard.py` 负责增量安装。运行 `python3 -B -m unittest discover -s tests -v` 复测。

- 2026-12-19 · 插件 1.1.2、单项目技能 1.0.1。SessionStart 将初始化提示、项目摘要和读取异常封装为单个 JSON 对象，修复以 `[Analysis Guard]` 开头的提示触发的解析错误。
- 2026-12-18 · 插件 1.1.1，新增全局钩子、项目隔离、MATLAB 与可配置解释器，启动摘要省略数据标识和结论。
- 2026-12-18 · 仓库说明更新，增加四门速查表与反馈入口。
- 2026-12-17 · 技能 1.0.0，含四门、跨平台启动命令、安装器与隔离测试。
