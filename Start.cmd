@echo off
cd /d "%~dp0"
if not exist "requirements.txt" (
 echo Extract all files before starting.
 pause
 exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || goto failed
)
if not exist ".venv\installed-v4" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
  echo OK>.venv\installed-v4
)
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false --server.fileWatcherType none
:failed
pause
