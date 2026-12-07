@echo off
rem Builds dist\Timekeeper.exe - a single portable file, no installation needed.
rem Requires Python 3.9+ from python.org (tkinter is included there).
setlocal
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller pywin32 || goto :error
python -m PyInstaller --noconfirm --clean timekeeper.spec || goto :error
echo.
echo Done: %cd%\dist\Timekeeper.exe
exit /b 0
:error
echo Build failed.
exit /b 1
