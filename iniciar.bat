@echo off
chcp 65001 > nul
echo.
echo  ╔══════════════════════════════════════════╗
echo  ║   HUD PLO6 — Iniciando...                ║
echo  ╚══════════════════════════════════════════╝
echo.

:: Lê o offset salvo pelo calibrador (padrão 561 se não existir)
set OFFSET=561
for /f "tokens=2 delims== " %%A in ('findstr /i "offset_x_p2" vision-worker\config.ini 2^>nul') do set OFFSET=%%A

echo  Offset Mesa 2: %OFFSET% px
echo.

echo  [1/4] Servidor central...
start "Cerebro Central" cmd /k "cd cerebro-central && python server.py"
timeout /t 2 /nobreak > nul

echo  [2/4] Interface HUD...
start "HUD UI" cmd /k "cd hud-ui && python -m http.server 8080"
timeout /t 1 /nobreak > nul

echo  [3/4] Leitor de cartas - Mesa 1...
start "Mesa 1" cmd /k "cd vision-worker && python main.py --player 1"
timeout /t 1 /nobreak > nul

echo  [4/4] Leitor de cartas - Mesa 2 (offset %OFFSET%px)...
start "Mesa 2" cmd /k "cd vision-worker && python main.py --player 2 --offset-x %OFFSET%"

echo.
echo  ✓ Tudo iniciado!
echo.
echo  Abra no navegador:  http://localhost:8080
echo.
echo  Para calibrar a posição das cartas:
echo    cd vision-worker
echo    python calibrar.py
echo.
pause
