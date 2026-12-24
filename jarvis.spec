# Empaquetado con PyInstaller (un ejecutable por sistema; compílalo en cada uno):
#     pip install pyinstaller && pyinstaller jarvis.spec
# El resultado queda en dist/jarvis/. Copia junto a él config.yaml, rutinas.yaml,
# .env y la carpeta models/ (no se incluyen: son tuyos y pesan mucho).
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

ocultos = collect_submodules("jarvis") + ["pynput.keyboard._win32", "pynput.keyboard._xorg", "pystray._win32", "pystray._xorg", "plyer.platforms"]

a = Analysis(
    ["main.py"],
    pathex=["."],
    datas=[("jarvis/io/panel.html", "jarvis/io"), ("plugins/ejemplo_plugin.py", "plugins")],
    hiddenimports=ocultos,
    excludes=["tkinter.test"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="jarvis", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="jarvis")
