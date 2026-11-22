@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==========================================
echo   天枢 - 拉取最新代码并重启服务
echo ==========================================
echo.

where git >nul 2>nul
if errorlevel 1 (
    echo [错误] 没有找到 Git。
    echo 请先在这台服务器安装 Git for Windows，然后重新双击本文件。
    echo.
    pause
    exit /b 1
)

git rev-parse --is-inside-work-tree >nul 2>nul
if errorlevel 1 (
    echo [错误] 当前文件夹不是 Git 仓库。
    echo 请确认项目是通过 Git 克隆到这台服务器的，而不是直接复制文件夹。
    echo.
    pause
    exit /b 1
)

echo [1/3] 正在拉取最新代码...
git pull --ff-only
if errorlevel 1 (
    echo.
    echo [错误] 拉取失败。常见原因：网络不通、没有登录 GitHub、或服务器上改过代码。
    echo 可以把本窗口截图发给技术人员。
    echo.
    pause
    exit /b 1
)

echo.
echo [2/3] 正在停止服务...
schtasks /End /TN TianshuWeb >nul 2>nul

echo [3/3] 正在启动服务...
schtasks /Run /TN TianshuWeb >nul 2>nul

timeout /t 2 >nul
echo.
echo 完成。请刷新网页或打开 App 检查。
echo 如果页面没有恢复，请打开「综合管理器」查看服务状态。
echo.
pause
