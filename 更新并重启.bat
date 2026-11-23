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
set "TASK="
for /f "usebackq delims=" %%T in (`python -c "import json,pathlib; p=pathlib.Path('runtime/service_config.json'); print(json.loads(p.read_text(encoding='utf-8-sig')).get('task','') if p.exists() else '')"`) do set "TASK=%%T"
if not defined TASK set "TASK=TianshuWeb"
schtasks /End /TN "%TASK%" >nul 2>nul
if errorlevel 1 echo [警告] 停止任务 %TASK% 失败（可能未注册或权限不足）。

echo [3/3] 正在启动服务...
schtasks /Run /TN "%TASK%" >nul 2>nul
if errorlevel 1 (
    echo [错误] 启动任务 %TASK% 失败。
    echo 请打开「综合管理器」检查部署状态，或重新运行公网部署。
    echo.
    pause
    exit /b 1
)

timeout /t 2 >nul
echo.
echo 完成。请刷新网页或打开 App 检查。
echo 如果页面没有恢复，请打开「综合管理器」查看服务状态。
echo.
pause
