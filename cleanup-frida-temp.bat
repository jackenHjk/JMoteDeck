@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Clean MoteDeck temp artifacts

rem Removes MoteDeck-owned temp artifacts from %TEMP% and %LOCALAPPDATA%\Temp:
rem   frida-<32 hex chars>       Frida helper/agent blobs
rem   motedeck-* / motedeck_*    BLE diagnostics, VB-CABLE extraction, app caches
rem   rc003-app-icons            old app icon cache
rem   comtypes_cache\MoteDeck-*  generated COM typelib cache
rem   remote-mic-* / motedeck-tests-*.log    test leftovers
rem   repair-result-*            only when result.json has MoteDeck's schema/stage
rem   tmp*                       only when it contains MoteDeck/ or devices.json
rem Other programs' files (including Office TCD*.tmp) are NOT touched.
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

for /d %%D in ("%root%\frida-*") do call :frida "%%~fD"
for /d %%D in ("%root%\motedeck-*") do call :del "%%~fD"
for /d %%D in ("%root%\motedeck_*") do call :del "%%~fD"
if exist "%root%\rc003-app-icons" call :del "%root%\rc003-app-icons"
if exist "%root%\comtypes_cache\MoteDeck-312" call :del "%root%\comtypes_cache\MoteDeck-312"
if exist "%root%\comtypes_cache\MoteDeckHidHelper-312" call :del "%root%\comtypes_cache\MoteDeckHidHelper-312"
for /d %%D in ("%root%\remote-mic-native-tests-*") do call :del "%%~fD"
for /d %%D in ("%root%\remote-mic-repair-*") do call :del "%%~fD"
for /d %%D in ("%root%\remote-mic-devices-*") do call :del "%%~fD"
for %%F in ("%root%\.remote-mic-logs-*.tmp") do call :delf "%%~fF"
for %%F in ("%root%\motedeck-tests-*.log") do call :delf "%%~fF"
for /d %%D in ("%root%\repair-result-*") do call :repair "%%~fD"
for /d %%D in ("%root%\tmp*") do call :tmpcheck "%%~fD"
exit /b 0

:frida
set "dir=%~1"
if not exist "%dir%" exit /b 0
set "name=%~nx1"
set "ok=1"
if /I not "!name:~0,6!"=="frida-" set "ok=0"
if not "!name:~38!"=="" set "ok=0"
set "hex=!name:~6!"
for /f "delims=0123456789abcdefABCDEF" %%c in ("!hex!") do set "ok=0"
if "!ok!"=="0" exit /b 0
goto :del

:repair
if not exist "%~1\result.json" exit /b 0
findstr /I /C:"schema" "%~1\result.json" >nul
if errorlevel 1 exit /b 0
findstr /I /C:"stage" "%~1\result.json" >nul
if errorlevel 1 exit /b 0
goto :del

:tmpcheck
if not exist "%~1" exit /b 0
if exist "%~1\MoteDeck" goto :del
if exist "%~1\devices.json" goto :del
exit /b 0

:del
if not exist "%~1" exit /b 0
set /a scanned+=1
rmdir /s /q "%~1" >nul 2>&1
if exist "%~1" (
    set /a kept+=1
) else (
    set /a deleted+=1
)
exit /b 0

:delf
if not exist "%~1" exit /b 0
set /a scanned+=1
del /f /q "%~1" >nul 2>&1
if exist "%~1" (
    set /a kept+=1
) else (
    set /a deleted+=1
)
exit /b 0
