@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
echo ============================================================
echo   SignalBrief 一键打包器（适用于 豆包 / Kimi / DeepSeek / ChatGPT）
echo ============================================================
echo 正在采集过去 24 小时 50 个全球可靠深度信息源（约 7-10 秒）...
echo.
python scripts\export_for_chat.py --hours 24
if errorlevel 1 (
    echo.
    echo [错误] 运行失败，请确认本机已安装 Python 3.10+。
    pause
    exit /b 1
)
echo.
echo 正在为你打开 outputs 文件夹，直接把最新的 today_for_chat_*.txt 拖进豆包发送即可！
explorer.exe "%~dp0outputs"
pause
