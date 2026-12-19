---
name: analysis-guard
description: 分析闸门。研究数据审计、版本选择、模型设计、回归拟合、敏感性或探索性分析、回归结果记录及中断恢复时使用。先确认来源和用户决策，每次拟合后立即记账。
metadata:
  version: "1.1.2"
  updated: "2026-12-19"
---

# 分析闸门

Codex · 1.1.2 · 全局插件版，支持 Python、R、MATLAB、Stata。遵守项目的 AGENTS.md 和 project-spec，原始数据及历史记录只读。用户级插件负责钩子。分析前先确认四个钩子都已信任。禁止直接运行模型。

SessionStart 通过 JSON 的 `hookSpecificOutput.additionalContext` 提供初始化提示或项目摘要。若摘要缺失、报告读取失败或出现 `invalid session start JSON output`，先核对已加载的插件版本和钩子状态。已有项目用 `python analysis/analysis_log.py status` 核实待记账状态，确认后再继续。

## 项目初始化

只在用户请求研究分析时，在目标项目根目录使用本技能目录相对路径 `../../scripts/init_project.py` 的绝对路径执行 `python -I -B -X utf8 "<初始化脚本绝对路径>"`。已有完整安装则沿用，提示冲突时停下核查，不能覆盖状态。每个项目各自使用 analysis/，不要把数据、审批或日记写到插件目录。不需要逐项目注册钩子。

## 视频规则

背景：高德纳做数学问题卡了几周，第 31 次尝试才突破，中间大量测试结果都丢掉了。跑回归也要像他那样，在项目里放一个 analysis log，把每一次回归详详细细记下来：模型规格、相对上一次改了什么、样本量、系数、标准误。

硬规则一："跑完回归先记日记，记完日记再做别的内容。" 回归跑完到日记写好之间，不许做任何其他事。

硬规则二：hook 放在 PreToolUse，每次工具调用之前触发；跑新回归前先对比日志文件，确认上一次回归的结果已被正确、完整地记录（条目齐全、不是空壳），确认了才允许跑新的回归。

为什么用 hook：固定在某个时刻自动执行，不靠模型自己选择要不要做。

## 不可代替用户作出的决定

**任何门禁都不能由 AI 通过自行修改门禁配置、审批记录或历史日志来解除。需要降低约束时，必须先向用户说明原因并获得明确授权。**

未获用户批准前不得写模型代码、不得跑模型。不得因赶进度或结果不显著而追加分析。禁止重命名、临时脚本、内联执行、命令串联、改解释器、改正则、关门、提高预算、换源、重写哈希、冒用旧审批或删 pending 绕过检查。不得掩盖缺失或失败，不编造原话、数字、版本或结论，不将历史补录冒充新运行。

拦截后说明哪一道门、原因、可选方案及所需授权，停止相关操作。用户没有明确回答时保持 pending，沉默或笼统的“继续”不构成具体批准。用户明确选择后，逐字转录原话和适用范围供核对。为隔离自动工具与审批，登记、计划和批准命令交给用户在独立终端运行。禁止代用户执行或自行修改受保护文件。

## 工作顺序

1. **日记优先。** 查看 SessionStart 摘要或运行 `python analysis/analysis_log.py status`。有未记账运行时只执行下文的记账步骤。无 pending 也必须通过最近运行、日志字段、快照及哈希链校验。
2. **数据来源。** 用 `python analysis/guard.py audit` 只读盘点仓库。列出各版本路径、大小、行数、SHA-256、迁移依据、逻辑表关系和冲突。CSV/TSV 默认首行为表头，其他格式不能确认时报告未知。仅在获准范围内做必要的描述统计，禁止拟合。提交 D0 决策单，让用户选择每张逻辑表唯一的 active 版本并确认变量和样本定义。用 register 登记每个版本，历史版原地标为 deprecated 或 forbidden。脚本只用 `data_loader.resolve("数据集ID")` 或环境变量 `ANALYSIS_DATA_<ID>`，禁止写死路径、通配或挑最新文件。不得把未裁决目录加入排除项。
3. **用户决策。** 首次 P0、首次选模型、每次新增或实质性修改计划、切换数据、改变纳排标准、暴露、结局、协变量、估计量、聚类方式或放宽门禁前，均先出决策单并停下。D0 通过后申请 D1，用户选择后登记 P0 并批准。D2 对 S*、E* 分项审批。数据或定义变化从 D0 起重审，P0 变化重审 D1 及依赖计划，单项变化提高版本并重新审批。历史批准保留，仅适用于对应哈希。研究含义改变时必须先更新计划，不能只改脚本。
4. **敏感性预算。** 每个 S* 仅处理一个具体威胁，说明针对性、相对 P0 的改变、预期方向、动摇结论的结果、运行范围和停止条件。默认 3 个独立问题，按已批 ID 与规格哈希组合计数，运行历史保底。相同规格等价修复或仅改输出格式后重跑不另计，每次均需记账。不同威胁或实质性变更必须分别申请，不得拆分改名、合并问题或删除计划返还额度。达到停止条件即停止。预算满时解释已用额度、新威胁、既有分析不足、预期信息价值及替换、停止、扩容的后果，等用户决定。
5. **一次只拟合一个模型。** 只运行已批准的脚本。不得在一次 wrapper 调用中循环尝试多个规格。记录当前软件与模型版本，确保原始输出保存了记账必需数字。能控制输出格式时，输出一行 `ANALYSIS_RESULT=` 后接含 n_before、n_after、n、coefficients 的 JSON 对象用于比对。无结构化结果须人工核对。

## 每次决策单固定四段

① **数据现状**　版本与完整哈希、来源证据、总 n 与有效 n、缺失、分布、聚类及事件数、暴露与结局定义、风险及尚未核实的内容。

② **候选方案**　提供 2–3 个合理候选，逐一比较核心假设、适用条件、优点、风险与代价。数据阶段比较来源方案，不强凑模型。

③ **推荐**　给出推荐和一句话理由，指出关键假设及改选条件。

④ **需要用户选择**　列清每项选择的后果、将运行哪些分析、占用几项预算、需重做哪些审批。停下等待，回答有歧义先澄清。

## 执行入口

在项目根目录执行，脚本名和 ID 必须对应实际计划。下面是互斥的调用示例，每次只能择一执行，完成记账后才可继续。

- Python 主模型 `python analysis/run_logged.py --plan-id P0 -- python analysis/main.py`
- R 主模型 `python analysis/run_logged.py --plan-id P0 -- Rscript --vanilla analysis/main.R`
- MATLAB 主模型 `python analysis/run_logged.py --plan-id P0 -- matlab -batch analysis/main.m`
- Windows Stata 主模型 `python analysis/run_logged.py --plan-id P0 -- StataMP-64 /e do analysis/main.do`
- Stata 主模型 `python analysis/run_logged.py --plan-id P0 -- stata -b do analysis/main.do`
- 获批敏感性 `python analysis/run_logged.py --plan-id S1 -- Rscript analysis/s1.R`
- 探索性 `python analysis/run_logged.py --plan-id E1 --exploratory -- python analysis/e1.py`

### 解释器参数

钩子需要 Python 3.11+。Windows 自动使用 py -3 或 python，macOS 和 Linux 默认 python3。可在启动 Codex 前设置 ANALYSIS_GUARD_PYTHON 为 Python 绝对路径。下文 python 表示该环境可用的 Python 命令。

模型解释器依次使用命令中的显式路径、环境变量 ANALYSIS_GUARD_PYTHON、ANALYSIS_GUARD_RSCRIPT、ANALYSIS_GUARD_MATLAB 或 ANALYSIS_GUARD_STATA 中的对应值、CODEX_HOME 下 analysis-guard.json 的同名小写键（python、rscript、matlab、stata），最后查找 PATH。CODEX_HOME 默认 ~/.codex，文件可省略。配置值只写程序绝对路径，不含额外参数。Python 默认沿用启动包装器的解释器，指定 py -3 或特定小版本时使用该命令。MATLAB 和 R 还支持 MATLABROOT 和 R_HOME。Windows Stata 使用 /e do，其他平台使用 -b do。

以上命令只选择与登记脚本、已批计划相符的一种。Python 用 data_loader.resolve，R 用 Sys.getenv，MATLAB 用 getenv，Stata 用扩展宏函数 env 读取 ANALYSIS_DATA_<ID>。MATLAB 只传 .m 脚本路径，包装器构造批处理命令。不要用交互控制台或 MCP 直接运行分析。若解释器未安装或未加入 PATH，先确认可执行文件的绝对路径。其他语言需增加并验证单脚本入口，不能借用已支持的解释器绕过审批。

E* 须登记目的、数据及规格，明确标注“exploratory，不进正文”。禁止用探索性规避预算。值得纳入正式研究时须申请新正式计划并重新运行，禁止重贴标签。

## 记账、失败与恢复

- 只可查当前 status、pending.json、对应 run_id 的 .json 和 .out、对应脚本，以及用 `tail -n 1 analysis/log.jsonl` 查上一条。用直接命令，不串联、不重定向。读取当前输出属于记账。不得做其他任务。
- 使用 `python analysis/analysis_log.py append '单条JSON'`。先用 preview 可生成完整行。若用 apply_patch，仅允许在 analysis/log.jsonl 末尾原样追加预览所得的一行，已有历史时以最后一行作上下文。不要改 Markdown。
- 成功日志给 run_id、n_before、n_after、n、coefficients（每项 term、estimate、se、ci 数值对、p，缺 CI 或 p 写 not_applicable 原因）、software（含版本）、changes、vs_primary、conclusion、next_action。首次运行明确写首次。S* 加 threat_assessed、expected_result、impact、sufficient、stopped 五项文字，说明威胁、是否符合预期、影响、是否充分及能否停止。
- wrapper 自动绑定时间、命令、脚本及哈希、Git 提交、模型规格、计划版本、数据、审批和原始输出。PostToolUse 兜底的未核实运行还须提供可核实的 plan_id、spec 和 datasets。无法核实则保留现场并报告。
- 失败或中断照样 append，提供 run_id、error、next_action，有部分结果另附 partial_results。禁止把成功伪装成失败。崩溃遗留 RUNNING 时先确认进程结束且输出可核实，再用 `python analysis/analysis_log.py recover`。日志已落盘但状态未清时用 render 重建。遇到损坏停下请用户从可信备份核对恢复，绝不删除 pending。
- 更正须经用户确认，使用 correct 追加 run_id、reason、updates，保留原始行。禁止直接覆盖日志。只有校验、渲染、归档成功后才恢复其他任务。

## 技术边界

PreToolUse 只覆盖 Codex 实际分发的工具。wrapper 独立复核，但仓库脚本无法拦住所有外部终端、动态调用或直接改文件。哈希可检测不一致，无法独立认证用户身份或证明脚本科学含义。候选版本关系、用户真实授权、是否达到停止条件和正文引用均须人工复核。对外分享前排除真实数据、用户原话、运行输出及敏感日志。
