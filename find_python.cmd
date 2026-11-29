@echo off
rem Finds Python 3.12 or newer for install.cmd and dictator.cmd. Sets PY (python.exe) and PYW (pythonw.exe), or leaves
rem them empty. Order: an explicit path in %DICTATOR_PYTHON%, the usual install folders, the py launcher, the registry,
rem then PATH (skipping the Microsoft Store stub in \WindowsApps\). Works right after a fresh install, when this window
rem still has the old PATH.
set "PY="
set "PYW="
if defined DICTATOR_PYTHON call :try "%DICTATOR_PYTHON%"
for %%V in (312 313 314) do (
  if not defined PY call :try "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
  if not defined PY call :try "%ProgramFiles%\Python%%V\python.exe"
)
if not defined PY for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do call :try "%%P"
if not defined PY for %%H in (HKCU HKLM) do for %%V in (3.12 3.13 3.14) do (
  if not defined PY for /f "tokens=2,*" %%A in ('reg query "%%H\Software\Python\PythonCore\%%V\InstallPath" /ve 2^>nul ^| findstr /i "REG_SZ"') do call :try "%%B\python.exe"
)
if not defined PY for /f "delims=" %%P in ('where python 2^>nul ^| findstr /v /i "\\WindowsApps\\"') do if not defined PY call :try "%%P"
exit /b 0

:try
rem %1 = python.exe or pythonw.exe; accept it only if it runs and is 3.12 or newer
set "CAND=%~1"
set "CAND=%CAND:\\=\%"
if /i "%CAND:~-11%"=="pythonw.exe" set "CAND=%CAND:~0,-11%python.exe"
if not exist "%CAND%" exit /b 0
echo %CAND%| find /i "\WindowsApps\" >nul && exit /b 0
"%CAND%" -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 12) else 1)" >nul 2>&1 || exit /b 0
set "PY=%CAND%"
set "PYW=%CAND:~0,-10%pythonw.exe"
if not exist "%PYW%" set "PYW=%CAND%"
exit /b 0
