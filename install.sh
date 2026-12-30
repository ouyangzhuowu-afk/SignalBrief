#!/usr/bin/env bash
set -euo pipefail

# SignalBrief macOS / Linux 全生态一键安装脚本
# 用法:
#   bash ./install.sh              # 默认安装全部支持的工具 (Claude Code / Codex / WorkBuddy / Antigravity)
#   bash ./install.sh claude       # 仅安装到 Claude Code
#   bash ./install.sh codex        # 仅安装到 Codex
#   bash ./install.sh workbuddy    # 仅安装到 WorkBuddy

TARGET="${1:-all}"
REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
OUTPUT_DIR="$HOME/Documents/SignalBrief"
mkdir -p "$OUTPUT_DIR"

install_skill() {
  local dest="$1"
  mkdir -p "$dest/scripts" "$dest/config"
  cp "$REPO_ROOT/skills/signal-brief/SKILL.md" "$dest/SKILL.md"
  cp "$REPO_ROOT/scripts/fetch_briefing.py" "$dest/scripts/fetch_briefing.py"
  cp "$REPO_ROOT/scripts/brief_exchange.py" "$dest/scripts/brief_exchange.py"
  cp "$REPO_ROOT/scripts/wechat_public.py" "$dest/scripts/wechat_public.py"
  cp "$REPO_ROOT/scripts/push_email.py" "$dest/scripts/push_email.py"
  cp "$REPO_ROOT/scripts/doctor.py" "$dest/scripts/doctor.py"
  cp "$REPO_ROOT/config/rss_sources.json" "$dest/config/rss_sources.json"
  cp "$REPO_ROOT/config/rss_sources.wechat.json" "$dest/config/rss_sources.wechat.json"
}

if [[ "$TARGET" == "all" || "$TARGET" == "codex" || "$TARGET" == "antigravity" ]]; then
  AGENTS_DIR="$HOME/.agents/skills/signal-brief"
  install_skill "$AGENTS_DIR"
  echo "[OK] Codex / 通用 Agent Skill 已安装: $AGENTS_DIR"
fi

if [[ "$TARGET" == "all" || "$TARGET" == "claude" ]]; then
  CLAUDE_DIR="$HOME/.claude/skills/signal-brief"
  CLAUDE_CMD_DIR="$HOME/.claude/commands"
  install_skill "$CLAUDE_DIR"
  mkdir -p "$CLAUDE_CMD_DIR"
  cat > "$CLAUDE_CMD_DIR/signal-brief.md" <<EOF
---
description: 生成今天的《SignalBrief 每日信号简报》（50 个全球可靠深度信息源）
---

请严格按照 \`~/.claude/skills/signal-brief/SKILL.md\` 执行：
1. 运行 \`python3 "$CLAUDE_DIR/scripts/fetch_briefing.py" --hours 24 --rss-only --rss-config "$CLAUDE_DIR/config/rss_sources.json" --out "$OUTPUT_DIR/.latest_raw.json"\`。
2. 读取 \`$OUTPUT_DIR/.latest_raw.json\`，去重、聚类并跨源交叉印证。
3. 按固定四栏高密度中文结构撰写简报，保存为 \`$OUTPUT_DIR/YYYY-MM-DD.md\`（当天北京时间），如已配置 QQ 邮箱则调用 \`push_email.py\` 推送，并在对话中直接呈现。
EOF
  echo "[OK] Claude Code Skill 与 /signal-brief 命令已安装: $CLAUDE_DIR"
fi

if [[ "$TARGET" == "all" || "$TARGET" == "workbuddy" ]]; then
  WB_DIR="$HOME/.workbuddy/skills/signal-brief"
  install_skill "$WB_DIR"
  echo "[OK] WorkBuddy Skill 已安装: $WB_DIR"
fi

echo ""
echo "==> 运行环境自检..."
python3 "$REPO_ROOT/scripts/doctor.py" --quick --rss-only

echo ""
echo "全部安装完成！使用方式："
echo "  - Claude Code : 任意目录输入 /signal-brief，或在仓库内输入 /briefing"
echo "  - Codex       : 直接说「生成今天的 SignalBrief 简报」"
echo "  - WorkBuddy   : 直接说「生成今天的 SignalBrief 简报」"
echo "  - 豆包 / Kimi : 运行 python3 scripts/export_for_chat.py --copy，把 outputs/today_for_chat_*.txt 拖进对话框即可"
