@echo off
chcp 65001 >nul
cd /d "%~dp0"
title STM32G431 上位机

where python >nul 2>nul
if errorlevel 1 (
    echo 没有找到 python。请先安装 Python 3.10 或更高版本，
    echo 安装时勾选 "Add python.exe to PATH"。
    echo 下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo 第一次运行，正在创建虚拟环境...
    python -m venv .venv
    if errorlevel 1 (
        echo 创建虚拟环境失败。
        pause
        exit /b 1
    )
)

echo 正在检查依赖...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo 安装依赖失败，请检查网络后重试。
    pause
    exit /b 1
)

echo 启动上位机。连接开发板前请确认设备管理器里已经出现 COM 口。
".venv\Scripts\python.exe" run.py
if errorlevel 1 pause
