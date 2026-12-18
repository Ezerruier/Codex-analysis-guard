## Analysis Guard
涉及数据分析、模型设计或回归运行前，先读 .agents/skills/analysis-guard/SKILL.md。
所有分析必须经 analysis/run_logged.py 执行，遵守数据来源、分析日记、敏感性预算和用户决策四道门。
跑完回归先记日记，记完日记再做其他工作。未经用户明确批准不得写模型、跑模型、自行审批或解除门禁。
Codex PreToolUse 无法拦截所有 shell 调用，因此 run_logged.py 是强制分析入口。
