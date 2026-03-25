"""
build_beta.py — Compila o HUD PLO6 em executável para distribuição.
Gera:  dist/HUD_PLO6_beta/   com HUD_PLO6.exe + Calibrar.exe
Zip:   dist/HUD_PLO6_beta.zip
"""
import os, sys, shutil, subprocess, zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(BASE, "dist", "HUD_PLO6_beta")

print("=" * 60)
print("  HUD PLO6 — Build beta")
print("=" * 60)

# ── 1. Limpa builds anteriores ───────────────────────────────────────────────
for d in ("build", os.path.join("dist", "HUD_PLO6_beta")):
    path = os.path.join(BASE, d)
    if os.path.exists(path):
        print(f"[CLEAN] {d}")
        shutil.rmtree(path)

# ── 2. PyInstaller ───────────────────────────────────────────────────────────
print("\n[BUILD] Compilando... (pode levar alguns minutos)")
ret = subprocess.run(
    [sys.executable, "-m", "PyInstaller", "--clean", "hud_beta.spec"],
    cwd=BASE,
)
if ret.returncode != 0:
    print("\n[ERRO] Build falhou.")
    sys.exit(1)

# ── 3. Copia config.ini padrão (sem calibração) ──────────────────────────────
import configparser
cfg = configparser.ConfigParser()
cfg["CurrentProfile"] = {"selected": "Layout_instancia_1"}
cfg["WebConfig"] = {"base_url": "https://sisweb.app/hud2025/play"}
cfg["OverlayPositions"] = {}
# seções vazias para o usuário calibrar
cfg["Layout_instancia_1"] = {}
cfg["Layout_instancia_2"] = {}
cfg["Layout_instancia_3"] = {}
out_cfg = os.path.join(DIST, "config.ini")
with open(out_cfg, "w", encoding="utf-8") as f:
    cfg.write(f)
print(f"[DATA] config.ini padrão copiado")

# strategies.json já é incluído pelo spec via --add-data

# ── 4. Cria ZIP ───────────────────────────────────────────────────────────────
zip_path = os.path.join(BASE, "dist", "HUD_PLO6_beta.zip")
if os.path.exists(zip_path):
    os.remove(zip_path)
print(f"\n[ZIP] Criando {zip_path} ...")
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(DIST):
        for fname in files:
            fpath = os.path.join(root, fname)
            arcname = os.path.relpath(fpath, os.path.dirname(DIST))
            zf.write(fpath, arcname)
size_mb = os.path.getsize(zip_path) / 1024 / 1024
print(f"[ZIP] {zip_path}  ({size_mb:.1f} MB)")

print("\n" + "=" * 60)
print("  Build concluído!")
print(f"  Pasta:  dist\\HUD_PLO6_beta\\")
print(f"  ZIP:    dist\\HUD_PLO6_beta.zip  ({size_mb:.1f} MB)")
print("=" * 60)
print("""
Como instalar na outra máquina:
  1. Extrair HUD_PLO6_beta.zip em qualquer pasta
  2. Abrir os 3 LDPlayers com PPPoker
  3. Executar Calibrar.exe  →  clicar nas 6 cartas  →  Salvar
  4. Executar HUD_PLO6.exe  →  clicar Iniciar
""")
