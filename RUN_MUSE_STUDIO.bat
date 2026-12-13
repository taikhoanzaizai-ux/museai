@echo off
chcp 65001 >nul
title Muse Studio Pro - AI Creative Studio + 22 Skill
cd /d "%~dp0"
echo Dang khoi dong Muse Studio Pro...

python run_server.py

if errorlevel 1 (
    echo.
    echo [LOI] Khong the khoi dong Muse Studio Pro. Hay xem thong bao loi o tren.
)
pause
