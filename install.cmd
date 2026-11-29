@echo off
rem Dictator one-click install: Start-menu and desktop shortcuts with the Dictator icon, then start the app.
rem Run it again any time; it just refreshes the shortcuts. Start-at-login is a toggle in Settings.
rem   install.cmd                       finds Python 3.12+ by itself (see find_python.cmd)
rem   install.cmd "C:\path\python.exe"  uses that Python (an agent passes the one it just installed)
setlocal
set "HERE=%~dp0"
if not "%~1"=="" set "DICTATOR_PYTHON=%~1"
call "%HERE%find_python.cmd"
if not defined PY (
  echo Python 3.12 or newer was not found. Install Python 3.12 from python.org, then run this again.
  echo If it is installed, run:  install.cmd "C:\path\to\python.exe"
  timeout /t 8
  exit /b 1
)
echo Using Python: %PY%

rem the packages the app needs: say which are missing instead of failing silently later
set "MISSING="
for %%M in (numpy sounddevice PIL av onnxruntime huggingface_hub faster_whisper tkinter) do (
  "%PY%" -c "import %%M" >nul 2>&1
  if errorlevel 1 call set "MISSING=%%MISSING%% %%M"
)
if defined MISSING (
  echo Missing Python packages:%MISSING%
  echo They can be installed now from requirements.txt ^(a few hundred MB, from pypi.org^).
  choice /c YN /m "Install them now"
  if errorlevel 2 (
    echo Install them later with:  "%PY%" -m pip install -r "%HERE%requirements.txt"
    echo Then run install.cmd again.
    pause
    exit /b 1
  )
  "%PY%" -m pip install -r "%HERE%requirements.txt"
  if errorlevel 1 (
    echo The package install failed. The reason is above.
    pause
    exit /b 1
  )
  set "MISSING="
  for %%M in (numpy sounddevice PIL av onnxruntime huggingface_hub faster_whisper tkinter) do (
    "%PY%" -c "import %%M" >nul 2>&1
    if errorlevel 1 call set "MISSING=%%MISSING%% %%M"
  )
)
if defined MISSING (
  echo Still missing:%MISSING%
  echo tkinter comes with Python itself: reinstall Python from python.org with "tcl/tk and IDLE" ticked.
  pause
  exit /b 1
)
if not exist "%HERE%design\dictator.ico" "%PY%" "%HERE%icons.py"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = New-Object -ComObject WScript.Shell;" ^
  "$targets = @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'));" ^
  "foreach ($dir in $targets) {" ^
  "  $l = $s.CreateShortcut((Join-Path $dir 'Dictator.lnk'));" ^
  "  $l.TargetPath = $env:PYW;" ^
  "  $l.Arguments = '\"' + $env:HERE + 'dictator.py\" run';" ^
  "  $l.WorkingDirectory = $env:HERE.TrimEnd('\');" ^
  "  $l.IconLocation = $env:HERE + 'design\dictator.ico,0';" ^
  "  $l.Description = 'Dictator: hold-to-talk dictation';" ^
  "  $l.Save();" ^
  "  Write-Host ('  shortcut: ' + (Join-Path $dir 'Dictator.lnk'))" ^
  "}"
if errorlevel 1 (
  echo Could not create the shortcuts.
  pause
  exit /b 1
)

rem Start Dictator (a second start just opens its window). `open` waits for the app to come up by itself (up to 15 s).
start "" "%PYW%" "%HERE%dictator.py" run
"%PY%" "%HERE%dictator.py" open
if errorlevel 1 (
  echo.
  echo Dictator did not start. The reason is at the end of %APPDATA%\dictator\dictator.log
  echo ^(a line with CRASH^). Fix that, then run install.cmd again.
  pause
  exit /b 1
)
echo.
echo Dictator is installed. The icon is in the tray (bottom right).
echo On a new install its Setup page opens: pick how Dictator hears you, then hold Right Alt anywhere and speak.
echo (On a keyboard that types with AltGr, such as German, French, Polish or UK, the key is Right Ctrl instead.)
timeout /t 8
endlocal
exit /b 0
