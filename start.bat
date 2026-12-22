@echo off
chcp 65001 >nul
title 零售销售 BI 系统 - 一键启动
echo ============================================
echo    零售销售 BI 系统 一键启动
echo ============================================
echo.

rem ---------- 1. 检查数据库(按端口 5432 判断,不依赖固定服务名) ----------
netstat -an | findstr /R /C:":5432 .*LISTENING" >nul
if not errorlevel 1 goto db_ok

echo [提示] 数据库端口 5432 未监听,尝试启动 PostgreSQL 服务...
for %%S in (postgresql-x64-17 postgresql-x64-16 postgresql-x64-15 postgresql-x64-14) do (
    sc query %%S >nul 2>&1
    if not errorlevel 1 (
        echo [启动] 服务 %%S ...
        net start %%S >nul 2>&1
    )
)
netstat -an | findstr /R /C:":5432 .*LISTENING" >nul
if errorlevel 1 (
    echo [错误] 无法启动数据库,请手动打开"服务"管理器启动 PostgreSQL 后重试
    pause
    exit /b 1
)

:db_ok
echo [OK] 数据库 PostgreSQL 运行中

rem ---------- 2. 启动后端 ----------
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [错误] 未找到 .venv,请先按 README 安装 Python 依赖
    pause
    exit /b 1
)
echo [启动] 后端 API (端口 8000)...
start "BI后端" cmd /k "cd /d %~dp0backend && ..\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000"

rem ---------- 3. 启动前端 ----------
if not exist "%~dp0frontend\node_modules" (
    echo [错误] 未找到 frontend\node_modules,请先在 frontend 目录执行 npm install
    pause
    exit /b 1
)
echo [启动] 前端页面 (端口 5173)...
start "BI前端" cmd /k "cd /d %~dp0frontend && npm run dev"

rem ---------- 4. 打开浏览器 ----------
echo [等待] 服务就绪中(约 8 秒)...
timeout /t 8 /nobreak >nul
start http://localhost:5173

echo.
echo ============================================
echo    全部启动完成!浏览器已打开。
echo    - 本窗口可以关闭,不影响系统运行
echo    - 停止系统:关闭"BI后端"和"BI前端"两个窗口
echo    - 数据打不开?确认两个窗口没有报错信息
echo ============================================
pause
