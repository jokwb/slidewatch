@echo off
rem Builds dist\Slidewatch.exe - a single portable file, no installation needed.
rem Uses uv (https://docs.astral.sh/uv/) if it is installed, otherwise pip.
setlocal
cd /d "%~dp0"
where uv >nul 2>nul
if %errorlevel%==0 (
    uv sync --locked --group build || goto :error
    uv run pyinstaller --noconfirm --clean slidewatch.spec || goto :error
) else (
    rem Requires Python 3.9+ from python.org (tkinter is included there).
    python -m pip install --upgrade pyinstaller pywin32 || goto :error
    python -m PyInstaller --noconfirm --clean slidewatch.spec || goto :error
)
echo.
echo Done: %cd%\dist\Slidewatch.exe
exit /b 0
:error
echo Build failed.
exit /b 1
