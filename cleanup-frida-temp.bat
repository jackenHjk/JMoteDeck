@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Clean MoteDeck Frida temp directories

rem Removes ONLY directories named frida-<32 hex chars> under %TEMP% and
rem %LOCALAPPDATA%\Temp. Those are extracted Frida helper/agent blobs left by
rem MoteDeck's Chromecast HID worker. Nothing else is touched.
rem Usage: cleanup-frida-temp.bat        (asks before stopping MoteDeck)
rem        cleanup-frida-temp.bat /Y     (no prompt)

set "deleted=0"
set "kept=0"
set "scanned=0"
set "prev="

tasklist /FI "IMAGENAME eq MoteDeck.exe" /NH 2>nul | findstr /I /C:"MoteDeck.exe" >nul
if not errorlevel 1 (
    echo MoteDeck is running; its active Frida folder cannot be deleted.
    if /I not "%~1"=="/Y" (
        choice /C YN /N /M "Stop MoteDeck and frida-helper processes now? [Y/N] "
        if errorlevel 2 exit /b 2
    )
    taskkill /F /IM "MoteDeck.exe" >nul 2>&1
    taskkill /F /IM "frida-helper-x86.exe" >nul 2>&1
    taskkill /F /IM "frida-helper-x86_64.exe" >nul 2>&1
    taskkill /F /IM "frida-helper-arm64.exe" >nul 2>&1
    ping -n 3 127.0.0.1 >nul
)

for %%R in ("%TEMP%" "%LOCALAPPDATA%\Temp") do (
    set "root=%%~R"
    if /I not "!root!"=="!prev!" call :scan "!root!"
    set "prev=!root!"
)

echo.
echo Scanned : %scanned%
echo Deleted : %deleted%
echo Skipped : %kept%  ^(in use or locked^)
if %kept% GTR 0 echo Close MoteDeck and run this file again to remove the rest.
exit /b 0

:scan
set "root=%~1"
if not exist "%root%" exit /b 0
for /d %%D in ("%root%\frida-*") do call :one "%%~fD"
exit /b 0

:one
set "dir=%~1"
set "name=%~nx1"
set "ok=1"
if /I not "!name:~0,6!"=="frida-" set "ok=0"
if not "!name:~38!"=="" set "ok=0"
set "hex=!name:~6!"
for /f "delims=0123456789abcdefABCDEF" %%c in ("!hex!") do set "ok=0"
if "!ok!"=="0" exit /b 0
set /a scanned+=1
rmdir /s /q "!dir!" >nul 2>&1
if exist "!dir!" (
    set /a kept+=1
) else (
    set /a deleted+=1
)
exit /b 0
