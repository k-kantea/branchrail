@echo off
rem Branchrail launcher for PowerShell and cmd. Finds Python 3.11 or later and runs the Branchrail script with the same arguments.
rem When a name is a .cmd or .bat file that starts Python, cmd does not come back from it:
rem the command has run by then, and its exit code is the result.
setlocal
set "BRANCHRAIL_SCRIPT=%~dp0..\skills\branchrail\scripts\branchrail.py"
set "BRANCHRAIL_RUN=import runpy, sys; sys.version_info >= (3, 11) or sys.exit(86); sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"

where python >nul 2>nul
if errorlevel 1 goto try_py
python -c "%BRANCHRAIL_RUN%" "%BRANCHRAIL_SCRIPT%" %*
if %errorlevel%==86 goto try_py
if %errorlevel%==9009 goto try_py
exit /b %errorlevel%

:try_py
where py >nul 2>nul
if errorlevel 1 goto try_python3
py -c "%BRANCHRAIL_RUN%" "%BRANCHRAIL_SCRIPT%" %*
if %errorlevel%==86 goto try_python3
if %errorlevel%==9009 goto try_python3
exit /b %errorlevel%

:try_python3
where python3 >nul 2>nul
if errorlevel 1 goto no_python
python3 -c "%BRANCHRAIL_RUN%" "%BRANCHRAIL_SCRIPT%" %*
if %errorlevel%==86 goto no_python
if %errorlevel%==9009 goto no_python
exit /b %errorlevel%

:no_python
echo Branchrail needs Python 3.11 or later, and did not find it (tried: python py python3). Install it from https://www.python.org/downloads/ and run the command again.
exit /b 1
