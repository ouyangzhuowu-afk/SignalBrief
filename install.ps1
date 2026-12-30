<#
.SYNOPSIS
  SignalBrief Windows 全生态一键安装脚本
.DESCRIPTION
  一键将 SignalBrief（50 个精选全球可靠深度信息源）安装到主流 AI Agent：
  - Claude Code (~/.claude/skills/signal-brief + /signal-brief 命令)
  - OpenAI Codex / 通用 Agent Skills (~/.agents/skills/signal-brief)
  - 腾讯 WorkBuddy (~/.workbuddy/skills/signal-brief)
  - Antigravity (~/.gemini/config/sidecars/signal-brief 每天 10:00 自动定时，检测到已安装时自动部署)

  默认采用纯 50 个可靠信息源模式（零微信/WeFlow 依赖）。
  示例：
    .\install.ps1                       # 默认安装全部 Agent 技能 + 自动检测 Antigravity 定时
    .\install.ps1 -Target claude        # 仅安装到 Claude Code
    .\install.ps1 -Target codex         # 仅安装到 Codex
    .\install.ps1 -Target workbuddy     # 仅安装到 WorkBuddy
    .\install.ps1 -Target antigravity   # 仅安装到 Antigravity 定时任务
    .\install.ps1 -EnableWeChat         # 进阶：启用本机微信扩展
#>
param(
    [ValidateSet("all", "antigravity", "claude", "codex", "workbuddy")]
    [string]$Target = "all",
    [switch]$EnableWeChat
)

$ErrorActionPreference = "Stop"
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = "1"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$OutputDir = Join-Path $env:USERPROFILE "Documents\SignalBrief"
$FetchFlags = if ($EnableWeChat) { "" } else { "--rss-only" }

function Install-SelfContainedSkill([string]$DestDir) {
    $ScriptsDir = Join-Path $DestDir "scripts"
    $ConfigDir = Join-Path $DestDir "config"
    New-Item -ItemType Directory -Force -Path $ScriptsDir, $ConfigDir | Out-Null

    Copy-Item (Join-Path $RepoRoot "skills\signal-brief\SKILL.md") (Join-Path $DestDir "SKILL.md") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\fetch_briefing.py") (Join-Path $ScriptsDir "fetch_briefing.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\brief_exchange.py") (Join-Path $ScriptsDir "brief_exchange.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\wechat_public.py") (Join-Path $ScriptsDir "wechat_public.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\weflow_ensure.py") (Join-Path $ScriptsDir "weflow_ensure.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\push_email.py") (Join-Path $ScriptsDir "push_email.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\doctor.py") (Join-Path $ScriptsDir "doctor.py") -Force
    Copy-Item (Join-Path $RepoRoot "config\rss_sources.json") (Join-Path $ConfigDir "rss_sources.json") -Force
    Copy-Item (Join-Path $RepoRoot "config\rss_sources.wechat.json") (Join-Path $ConfigDir "rss_sources.wechat.json") -Force
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

# 1. Codex / Antigravity / Open Agent Skills (~/.agents/skills/signal-brief)
if ($Target -in @("all", "codex", "antigravity")) {
    $AgentsSkillDir = Join-Path $env:USERPROFILE ".agents\skills\signal-brief"
    Install-SelfContainedSkill $AgentsSkillDir
    Write-Host "[OK] Codex / 通用 Agent Skill 已安装: $AgentsSkillDir" -ForegroundColor Green
}

# 2. Claude Code (~/.claude/skills/signal-brief + ~/.claude/commands/signal-brief.md)
if ($Target -in @("all", "claude")) {
    $ClaudeSkillDir = Join-Path $env:USERPROFILE ".claude\skills\signal-brief"
    $ClaudeCmdDir = Join-Path $env:USERPROFILE ".claude\commands"
    Install-SelfContainedSkill $ClaudeSkillDir
    New-Item -ItemType Directory -Force -Path $ClaudeCmdDir | Out-Null
    $CmdContent = @"
---
description: 生成今天的《SignalBrief 每日信号简报》（50 个全球可靠深度信息源）
---

请严格按照 `~/.claude/skills/signal-brief/SKILL.md` 执行：
1. 运行 `python "$($ClaudeSkillDir)\scripts\fetch_briefing.py" --hours 24 --rss-only --rss-config "$($ClaudeSkillDir)\config\rss_sources.json" --out "$($OutputDir)\.latest_raw.json"`。
2. 读取 `$($OutputDir)\.latest_raw.json`，去重、聚类并跨源交叉印证。
3. 按固定四栏高密度中文结构撰写简报，保存为 `$($OutputDir)\YYYY-MM-DD.md`（当天北京时间），如已配置 QQ 邮箱则调用 `push_email.py` 推送，并在对话中直接呈现。
"@
    [System.IO.File]::WriteAllText((Join-Path $ClaudeCmdDir "signal-brief.md"), $CmdContent, [System.Text.UTF8Encoding]::new($false))
    Write-Host "[OK] Claude Code Skill 与 /signal-brief 命令已安装: $ClaudeSkillDir" -ForegroundColor Green
}

# 3. 腾讯 WorkBuddy (~/.workbuddy/skills/signal-brief)
if ($Target -in @("all", "workbuddy")) {
    $WbSkillDir = Join-Path $env:USERPROFILE ".workbuddy\skills\signal-brief"
    Install-SelfContainedSkill $WbSkillDir
    Write-Host "[OK] WorkBuddy Skill 已安装: $WbSkillDir" -ForegroundColor Green
}

# 4. Antigravity 每日 10:00 自动定时 Sidecar
$HasGemini = Test-Path (Join-Path $env:USERPROFILE ".gemini")
if ($Target -eq "antigravity" -or ($Target -eq "all" -and $HasGemini)) {
    $SidecarDir = Join-Path $env:USERPROFILE ".gemini\config\sidecars\signal-brief"
    New-Item -ItemType Directory -Force -Path $SidecarDir | Out-Null

    Copy-Item (Join-Path $RepoRoot "scripts\fetch_briefing.py") (Join-Path $SidecarDir "fetch_briefing.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\brief_exchange.py") (Join-Path $SidecarDir "brief_exchange.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\wechat_public.py") (Join-Path $SidecarDir "wechat_public.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\weflow_ensure.py") (Join-Path $SidecarDir "weflow_ensure.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\push_email.py") (Join-Path $SidecarDir "push_email.py") -Force
    Copy-Item (Join-Path $RepoRoot "scripts\doctor.py") (Join-Path $SidecarDir "doctor.py") -Force
    Copy-Item (Join-Path $RepoRoot "config\rss_sources.json") (Join-Path $SidecarDir "rss_sources.json") -Force
    Copy-Item (Join-Path $RepoRoot "config\rss_sources.wechat.json") (Join-Path $SidecarDir "rss_sources.wechat.json") -Force

    $SidecarTemplate = Get-Content (Join-Path $RepoRoot "config\sidecar.example.json") -Raw -Encoding UTF8
    $SidecarRendered = $SidecarTemplate.Replace("<YOUR_USERNAME>", $env:USERNAME).Replace(" <FETCH_FLAGS>", $(if ($FetchFlags) { " $FetchFlags" } else { "" }))
    [System.IO.File]::WriteAllText((Join-Path $SidecarDir "sidecar.json"), $SidecarRendered, [System.Text.UTF8Encoding]::new($false))

    $MailTarget = Join-Path $SidecarDir "qqmail_config.json"
    if (-not (Test-Path $MailTarget)) {
        Copy-Item (Join-Path $RepoRoot "config\qqmail_config.example.json") $MailTarget
        Write-Host "[INFO] 已创建 QQ 邮箱配置模板: $MailTarget （可选，填入授权码即可每日邮件推送）" -ForegroundColor Yellow
    }
    Write-Host "[OK] Antigravity 每天 10:00 自动定时任务已安装: $SidecarDir" -ForegroundColor Green
}

Write-Host "`n==> 运行环境自检..." -ForegroundColor Cyan
if ($EnableWeChat) {
    python (Join-Path $RepoRoot "scripts\doctor.py") --quick
} else {
    python (Join-Path $RepoRoot "scripts\doctor.py") --quick --rss-only
}

Write-Host "`n全部安装完成！使用方式：" -ForegroundColor Green
Write-Host "  - Claude Code : 任意目录输入 /signal-brief，或在仓库内输入 /briefing"
Write-Host "  - Codex       : 直接说「生成今天的 SignalBrief 简报」"
Write-Host "  - WorkBuddy   : 直接说「生成今天的 SignalBrief 简报」（或去技能管理查看 signal-brief）"
Write-Host "  - Antigravity : 重启后每天上午 10:00 自动生成，也可随时说「生成今日简报」"
Write-Host "  - 豆包 / Kimi : 双击本仓库根目录的 run-for-doubao.bat，把生成的 .txt 拖进对话框即可"
