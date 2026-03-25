# -*- mode: python ; coding: utf-8 -*-
"""
hud_beta.spec — Gera HUD_PLO6_beta/ com dois executáveis:
  HUD_PLO6.exe   — HUD principal
  Calibrar.exe   — Calibrador de regiões
"""
import glob, os

HERE = os.path.dirname(os.path.abspath(SPEC))

# ── coleta arquivos de dados ─────────────────────────────────────────────────
def data_files():
    datas = []
    # templates de rank (*.png exceto debug_*)
    for p in glob.glob(os.path.join(HERE, "*.png")):
        datas.append((p, "."))
    # regras e estratégia
    datas.append((os.path.join(HERE, "strategies.json"), "."))
    return datas

DATAS = data_files()

HIDDEN = [
    "cv2",
    "mss",
    "mss.windows",
    "PIL._tkinter_finder",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageTk",
    "numpy",
]

# ── análise dos dois entry-points ────────────────────────────────────────────
a_hud = Analysis(
    ["hud_app.py"],
    pathex=[HERE],
    binaries=[],
    datas=DATAS,
    hiddenimports=HIDDEN,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

a_cal = Analysis(
    ["calibrar_regioes.py"],
    pathex=[HERE],
    binaries=[],
    datas=DATAS,
    hiddenimports=HIDDEN,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

MERGE((a_hud, "HUD_PLO6", "HUD_PLO6"), (a_cal, "Calibrar", "Calibrar"))

# ── HUD principal ────────────────────────────────────────────────────────────
pyz_hud = PYZ(a_hud.pure)
exe_hud = EXE(
    pyz_hud,
    a_hud.scripts,
    [],
    exclude_binaries=True,
    name="HUD_PLO6",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,           # sem janela de terminal
    disable_windowed_traceback=False,
)

# ── Calibrador ───────────────────────────────────────────────────────────────
pyz_cal = PYZ(a_cal.pure)
exe_cal = EXE(
    pyz_cal,
    a_cal.scripts,
    [],
    exclude_binaries=True,
    name="Calibrar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

# ── pasta final compartilhada ─────────────────────────────────────────────────
coll = COLLECT(
    exe_hud, a_hud.binaries, a_hud.zipfiles, a_hud.datas,
    exe_cal, a_cal.binaries, a_cal.zipfiles, a_cal.datas,
    strip=False,
    upx=False,
    name="HUD_PLO6_beta",
)
