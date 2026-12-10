@echo off
chcp 65001 >nul
rem Universal Keyboard: start by itself with Windows (double click this file)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$l = Join-Path ([Environment]::GetFolderPath('Startup')) 'Universal Keyboard.lnk'; $p = (Get-Command pythonw.exe -ErrorAction Stop).Source; $s = (New-Object -ComObject WScript.Shell).CreateShortcut($l); $s.TargetPath = $p; $s.Arguments = '\"%~dp0universal_keyboard.pyw\"'; $s.WorkingDirectory = '%~dp0'; $s.Save()"
if errorlevel 1 (
    echo Грешка: не намирам Python ^(pythonw.exe^). Инсталирай Python 3 и го добави в PATH.
) else (
    echo Готово: Universal Keyboard ще тръгва сама при всяко влизане в Windows.
)
pause
