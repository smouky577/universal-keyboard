@echo off
chcp 65001 >nul
rem Universal Keyboard: no longer start by itself with Windows (double click this file)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Remove-Item -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath('Startup')) 'Universal Keyboard.lnk')"
echo Готово: Universal Keyboard вече не тръгва сама с Windows.
pause
