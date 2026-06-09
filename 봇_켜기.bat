@echo off
chcp 65001 >nul
title 라니봇 - 디스코드 봇
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo ============================================
echo   라니봇을 시작합니다...
echo   이 창을 닫으면 봇이 꺼집니다.
echo ============================================
echo.
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" main.py
echo.
echo ============================================
echo   봇이 종료되었습니다.
echo   다시 켜려면 이 파일을 다시 실행하세요.
echo ============================================
pause >nul
