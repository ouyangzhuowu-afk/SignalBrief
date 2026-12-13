### 5. 保存归档并可选推送邮件
1. 仓库内使用 `outputs/`，独立安装默认使用 `~/Documents/SignalBrief`。将完整 Markdown 保存为 `<OUTPUT_DIR>/YYYY-MM-DD.md`（使用当天北京时间日期）；
2. 仅在用户明确授权该次投递且邮件已配置时调用邮件脚本。仅在任务内返回的简报跳过此步。
   ```bash
   python <SKILL_OR_REPO_DIR>/scripts/push_email.py --file "<OUTPUT_DIR>/YYYY-MM-DD.md" --title "SignalBrief 每日信号简报 · YYYY-MM-DD"
   ```
3. 在回复中直接呈现完整简报内容、本地保存路径与推送状态。
