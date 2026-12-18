@echo off
setlocal DisableDelayedExpansion
set "NoDefaultCurrentDirectoryInExePath=1"
if defined ANALYSIS_GUARD_PYTHON (
    "%ANALYSIS_GUARD_PYTHON%" -I -B -X utf8 "%~dp0..\scripts\global_guard.py"
) else (
    "%SystemRoot%\System32\where.exe" /q $PATH:py.exe
    if errorlevel 1 (
        python.exe -I -B -X utf8 "%~dp0..\scripts\global_guard.py"
    ) else (
        py.exe -3 -I -B -X utf8 "%~dp0..\scripts\global_guard.py"
    )
)
exit /b %errorlevel%
