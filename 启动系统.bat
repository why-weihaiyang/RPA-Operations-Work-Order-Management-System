@echo off
chcp 65001 >nul
title RPA 运维工单管理系统
cd /d "%~dp0"

echo ============================================
echo    RPA 运维工单管理系统 - 启动中...
echo ============================================
echo.

REM 检查依赖是否安装，未安装则自动安装
python -c "import fastapi, uvicorn, openpyxl, pymupdf" 2>nul
if errorlevel 1 (
    echo [提示] 首次运行，正在安装依赖...
    pip install -r requirements.txt
    echo.
)

REM 显示局域网访问地址（供团队成员访问）
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do (
    set "IP=%%a"
    goto :showip
)
:showip
set "IP=%IP: =%"
echo 本机访问地址:   http://localhost:8000
echo 局域网团队访问: http://%IP%:8000
echo.
echo [提示] 关闭本窗口即停止系统。数据保存在 data 文件夹。
echo ============================================
echo.

REM 自动打开浏览器（延迟2秒等服务启动）
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://localhost:8000"

REM 启动服务（0.0.0.0 允许局域网访问）
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
