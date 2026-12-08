# PyInstaller recipe: builds a single portable dist/Slidewatch.exe
#   uv sync --group build && uv run pyinstaller --noconfirm --clean slidewatch.spec
# or without uv:
#   python -m pip install pyinstaller pywin32
#   python -m PyInstaller --noconfirm --clean slidewatch.spec

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=[],
    datas=[("slidewatch/assets", "slidewatch/assets")],
    # pywin32 powers the PowerPoint slide triggers (optional at build time)
    hiddenimports=["win32com.client", "pythoncom", "pywintypes"],
    excludes=["pydoc", "test", "lib2to3"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Slidewatch",
    console=False,          # no black console window
    debug=False,
    strip=False,
    upx=False,              # UPX-packed exes trigger antivirus false positives
    runtime_tmpdir=None,
    icon="slidewatch/assets/slidewatch.ico",
)
