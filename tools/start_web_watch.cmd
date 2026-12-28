@echo off
chcp 65001 >nul
cd /d "%~dp0.."
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0web_watch.ps1" %*
echo.
echo [web_watch] 监听已停止（关闭此窗口不影响工作台）。
pause
