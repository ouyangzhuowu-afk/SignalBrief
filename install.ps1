<#
.SYNOPSIS
  SignalBrief Windows 一键安装脚本（默认纯可靠信息源模式，零微信/WeFlow 依赖）
.DESCRIPTION
  将核心脚本与 44 个精选可靠深度 RSS 源部署到 ~/.gemini/config/sidecars/signal-brief，
  自动填入当前 Windows 用户名生成 sidecar.json，并在未配置邮箱时创建 qqmail_config.json 模板。
  如需同时读取本人本机微信聊天（进阶可选），请加参数 -EnableWeChat。
#>
param(
    [switch]$EnableWeChat
)

$ErrorActionPreference = "Stop"
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = "1"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$TargetDir = Join-Path $env:USERPROFILE ".gemini\config\sidecars\signal-brief"
$OutputDir = Join-Path $env:USERPROFILE "Documents\SignalBrief"
$FetchFlags = if ($EnableWeChat) { "" } else { "--rss-only" }

Write-Host "==> 1. 创建安装与归档目录..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $TargetDir, $OutputDir | Out-Null

Write-Host "==> 2. 复制核心脚本与 44 个可靠信息源配置..." -ForegroundColor Cyan
Copy-Item (Join-Path $RepoRoot "scripts\fetch_briefing.py") (Join-Path $TargetDir "fetch_briefing.py") -Force
Copy-Item (Join-Path $RepoRoot "scripts\weflow_ensure.py") (Join-Path $TargetDir "weflow_ensure.py") -Force
Copy-Item (Join-Path $RepoRoot "scripts\push_email.py") (Join-Path $TargetDir "push_email.py") -Force
Copy-Item (Join-Path $RepoRoot "scripts\doctor.py") (Join-Path $TargetDir "doctor.py") -Force
Copy-Item (Join-Path $RepoRoot "config\rss_sources.json") (Join-Path $TargetDir "rss_sources.json") -Force

Write-Host "==> 3. 生成本机 Antigravity 定时任务配置 (sidecar.json)..." -ForegroundColor Cyan
$SidecarTemplate = Get-Content (Join-Path $RepoRoot "config\sidecar.example.json") -Raw -Encoding UTF8
$SidecarRendered = $SidecarTemplate.Replace("<YOUR_USERNAME>", $env:USERNAME).Replace(" <FETCH_FLAGS>", $(if ($FetchFlags) { " $FetchFlags" } else { "" }))
$SidecarTarget = Join-Path $TargetDir "sidecar.json"
[System.IO.File]::WriteAllText($SidecarTarget, $SidecarRendered, [System.Text.UTF8Encoding]::new($false))
Write-Host "    已写入: $SidecarTarget （模式: $(if ($EnableWeChat) { '可靠信息源 + 本机微信扩展' } else { '纯 44 个可靠信息源（推荐）' })）" -ForegroundColor Green

Write-Host "==> 4. 检查 QQ 邮箱推送配置（可选）..." -ForegroundColor Cyan
$MailTarget = Join-Path $TargetDir "qqmail_config.json"
if (-not (Test-Path $MailTarget)) {
    Copy-Item (Join-Path $RepoRoot "config\qqmail_config.example.json") $MailTarget
    Write-Host "    已创建模板: $MailTarget （如需每日邮件推送，请填入你自己的 QQ 邮箱和 16 位 SMTP 授权码）" -ForegroundColor Yellow
} else {
    Write-Host "    已保留你现有的 qqmail_config.json" -ForegroundColor Green
}

Write-Host "==> 5. 运行环境自检..." -ForegroundColor Cyan
if ($EnableWeChat) {
    python (Join-Path $TargetDir "doctor.py") --quick
} else {
    python (Join-Path $TargetDir "doctor.py") --quick --rss-only
}

Write-Host "`n安装完成！重启 Antigravity 后，每天上午 10:00 将自动生成简报并保存到: $OutputDir" -ForegroundColor Green
