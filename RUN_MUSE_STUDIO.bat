@echo off
chcp 65001 >nul
title QUÂN MUSE - AI Creative Studio + 22 Skill
cd /d "%~dp0"
echo Dang khoi dong QUÂN MUSE...

python run_server.py

if errorlevel 1 (
    echo.
    echo [LOI] Khong the khoi dong QUÂN MUSE. Hay xem thong bao loi o tren.
)
pause
