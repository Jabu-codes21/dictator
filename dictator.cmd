@echo off
rem Dictator launcher. "dictator.cmd" alone starts dictation in the background; "dictator.cmd <command>" runs a command.
rem Uses the same Python search as install.cmd (find_python.cmd; DICTATOR_PYTHON=path\python.exe picks one).
setlocal
call "%~dp0find_python.cmd"
if not defined PY (
  echo Python 3.12 or newer was not found. Install it from python.org, then try again.
  exit /b 1
)
if "%~1"=="" (
  start "" "%PYW%" "%~dp0dictator.py" run
  echo Dictator started. Hold Right Alt to dictate. "dictator.cmd stop" to quit.
  exit /b 0
)
"%PY%" "%~dp0dictator.py" %*
