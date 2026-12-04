# SignalBrief — Claude Code Guide

See `AGENTS.md` and `skills/signal-brief/SKILL.md` for full instructions.

- Run `/briefing` (defined in `.claude/commands/briefing.md`) or ask Claude Code to "生成今天的 SignalBrief 简报".
- All scripts use Python 3.10+ standard library only (`pip install` is not required).
- Default mode is `--rss-only` (44 curated public sources, ~7 seconds, zero external desktop dependencies).
