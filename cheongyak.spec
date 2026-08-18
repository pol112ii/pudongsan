# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 설정 파일.

    pyinstaller cheongyak.spec

윈도우에서 빌드하면 dist/청약노트.exe 파일 하나가 나옵니다.
파이썬이 없는 PC 에 그 파일만 복사해서 더블클릭하면 됩니다.
설정.json 과 청약결과 폴더는 exe 옆에 만들어집니다.

PyInstaller 5.x / 6.x 어느 쪽에서도 빌드되도록 인자를 맞춰 두었습니다.
"""

APP_NAME = "청약노트"

a = Analysis(
    ["run_app.py"],
    pathex=["."],
    binaries=[],
    datas=[("cheongyak/data/demo.json", "cheongyak/data")],
    hiddenimports=[
        "tkinter",
        "tkinter.ttk",
        "tkinter.scrolledtext",
        "tkinter.messagebox",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["numpy", "pandas", "matplotlib", "PIL", "pytest", "setuptools"],
    noarchive=False,
)

pyz = PYZ(a.pure)

# PyInstaller 5.x 는 a.zipfiles 를 함께 넘겨야 하고, 6.x 에는 없습니다.
_exe_args = [pyz, a.scripts, a.binaries]
if hasattr(a, "zipfiles"):
    _exe_args.append(a.zipfiles)
_exe_args += [a.datas, []]

exe = EXE(
    *_exe_args,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,   # 검은 콘솔 창 없이 GUI 로 뜹니다
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
