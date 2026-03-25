"""
calibrar_regioes.py — Calibração visual por clique nas cartas
=============================================================
Como usar:
  1. Abra as janelas do PPPoker (2 ou 3 instâncias)
  2. Execute este script:  python calibrar_regioes.py
  3. Uma janela vai abrir mostrando APENAS as instâncias do jogo
  4. Siga as instruções na tela para clicar em cada carta
  5. Clique em Salvar ao final

O script detecta automaticamente as janelas do PPPoker e captura
apenas essa área (sem o resto do desktop).
"""

import configparser
import ctypes
from ctypes import wintypes
import os
import sys
import tkinter as tk
from tkinter import messagebox

import mss
import numpy as np
from PIL import Image, ImageDraw, ImageTk

if getattr(sys, "frozen", False):
    _app_dir = os.path.dirname(sys.executable)
else:
    _app_dir = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(_app_dir, "config.ini")

# ── Espaçamentos relativos entre cartas (medidos em qualquer layout PPPoker)
# Distância entre card_i e card_1 na mão (apenas X, Y fixo)
HAND_DX = [0, 20, 39, 59, 81, 103]   # offsets para cartas 1-6
HAND_W, HAND_H = 15, 22

# Distância entre board_i e board_1
BOARD_DX = [0, 62, 124, 186, 248]    # offsets para cartas 1-5
BOARD_W, BOARD_H = 16, 22

# Diferença entre board_card1 e hand_card1 (Y)
# Será determinada pelo clique do usuário no board, mas usamos default se não clicar
BOARD_DEFAULT_DY = -390   # board fica ~390px acima da mão

# Escala máxima do preview
PREVIEW_SCALE = 0.85

# Palavras-chave para detectar janelas do jogo (emuladores LDPlayer)
GAME_TITLE_KEYWORDS = ("ldplayer",)

BG   = "#14141f"
FG   = "#d0d0e0"
ACC  = "#4ade80"
WAR  = "#facc15"
ERR  = "#f87171"
BTN  = "#2a2a3e"


def _find_game_rects(keywords=GAME_TITLE_KEYWORDS) -> list[tuple[int,int,int,int]]:
    """Retorna lista de (left, top, right, bottom) de todas as janelas do jogo visíveis."""
    rects: list[tuple[int,int,int,int]] = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _):
        if not ctypes.windll.user32.IsWindowVisible(hwnd):
            return True
        n = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, n + 1)
        if any(kw in buf.value.lower() for kw in keywords):
            r = wintypes.RECT()
            ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
            if r.right - r.left > 100 and r.bottom - r.top > 100:
                rects.append((r.left, r.top, r.right, r.bottom))
        return True

    ctypes.windll.user32.EnumWindows(EnumProc(_cb), 0)
    return rects


def _full_screenshot() -> tuple[Image.Image, dict]:
    """Captura apenas a área das janelas do jogo (ou tela inteira como fallback)."""
    rects = _find_game_rects()
    with mss.mss() as sct:
        if rects:
            pad = 40
            lft = max(0, min(r[0] for r in rects) - pad)
            top = max(0, min(r[1] for r in rects) - pad)
            rgt = max(r[2] for r in rects) + pad
            bot = max(r[3] for r in rects) + pad
            mon = {"left": lft, "top": top, "width": rgt - lft, "height": bot - top}
            label = f"{len(rects)} janela(s) do jogo detectada(s)"
        else:
            mon = sct.monitors[0]
            label = "janelas do jogo não encontradas — capturando tela inteira"
        print(f"[CALIB] {label}")
        raw  = sct.grab(mon)
        bgra = np.array(raw)
        rgb  = bgra[:, :, [2, 1, 0]]
        return Image.fromarray(rgb.astype(np.uint8)), mon


def _build_regions(hand1_x, hand1_y, board1_x, board1_y):
    """Constrói listas de regiões a partir dos dois pontos clicados."""
    hand  = [{"left": hand1_x  + HAND_DX[i],  "top": hand1_y,
              "width": HAND_W, "height": HAND_H}  for i in range(6)]
    board = [{"left": board1_x + BOARD_DX[i], "top": board1_y,
              "width": BOARD_W, "height": BOARD_H} for i in range(5)]
    return hand, board


def _draw_regions(img: Image.Image, hand, board, scale, color_hand, color_board):
    draw = ImageDraw.Draw(img)
    for r in hand:
        x0 = int(r["left"] * scale)
        y0 = int(r["top"]  * scale)
        x1 = x0 + max(2, int(r["width"]  * scale))
        y1 = y0 + max(2, int(r["height"] * scale))
        draw.rectangle([x0, y0, x1, y1], outline=color_hand, width=2)
    for r in board:
        x0 = int(r["left"] * scale)
        y0 = int(r["top"]  * scale)
        x1 = x0 + max(2, int(r["width"]  * scale))
        y1 = y0 + max(2, int(r["height"] * scale))
        draw.rectangle([x0, y0, x1, y1], outline=color_board, width=2)
    return img


def _save_to_config(mesa1_hand, mesa1_board, mesa2_hand, mesa2_board,
                    mesa3_hand=None, mesa3_board=None):
    parser = configparser.ConfigParser()
    parser.read(CONFIG_PATH, encoding="utf-8")

    def write_sec(name, hand, board):
        if name not in parser:
            parser[name] = {}
        sec = parser[name]
        for i, r in enumerate(hand, 1):
            sec[f"hand_card{i}"] = f"{r['left']}, {r['top']}, {r['width']}, {r['height']}"
        for i, r in enumerate(board, 1):
            sec[f"board_card{i}"] = f"{r['left']}, {r['top']}, {r['width']}, {r['height']}"

    write_sec("Layout_instancia_1", mesa1_hand, mesa1_board)
    write_sec("Layout_instancia_2", mesa2_hand, mesa2_board)
    if mesa3_hand:
        write_sec("Layout_instancia_3", mesa3_hand, mesa3_board)

    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        parser.write(f)


# ── App ────────────────────────────────────────────────────────────────────────

STEPS = [
    ("MESA 1 — clique na 1ª carta da MÃO (canto esquerdo das 6 cartas)", "hand1",  "#4ade80"),
    ("MESA 1 — clique na 1ª carta do BOARD (5 cartas do centro da mesa)", "board1", "#60a5fa"),
    ("MESA 2 — clique na 1ª carta da MÃO (canto esquerdo das 6 cartas)", "hand2",  "#f97316"),
    ("MESA 2 — clique na 1ª carta do BOARD (5 cartas do centro da mesa)", "board2", "#e879f9"),
    ("MESA 3 — clique na 1ª carta da MÃO (canto esquerdo das 6 cartas)", "hand3",  "#facc15"),
    ("MESA 3 — clique na 1ª carta do BOARD (5 cartas do centro da mesa)", "board3", "#f87171"),
]


class CalibrApp:

    def __init__(self, root: tk.Tk):
        self.root   = root
        self.step   = 0
        self.clicks = {}   # key: "hand1", "board1", "hand2", "board2" → (screen_x, screen_y)

        root.title("Calibração — Clique nas Cartas")
        root.configure(bg=BG)
        root.resizable(True, True)

        # Captura
        self.full_img, self.monitor = _full_screenshot()
        self.img_w = self.full_img.width
        self.img_h = self.full_img.height

        # Escala para caber na tela — reserva 260px para cabeçalho + botões
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight() - 260
        scale_x  = screen_w  / self.img_w
        scale_y  = screen_h  / self.img_h
        self.scale = min(scale_x, scale_y, PREVIEW_SCALE)

        disp_w = int(self.img_w * self.scale)
        disp_h = int(self.img_h * self.scale)

        # Instrução
        self._lbl_step = tk.Label(root, text="", bg=BG, fg=ACC,
                                  font=("Segoe UI", 13, "bold"), wraplength=disp_w - 20)
        self._lbl_step.pack(pady=(10, 4))

        self._lbl_sub = tk.Label(root, text="", bg=BG, fg=FG,
                                 font=("Segoe UI", 10), wraplength=disp_w - 20)
        self._lbl_sub.pack(pady=(0, 6))

        # Canvas
        self._canvas = tk.Canvas(root, width=disp_w, height=disp_h,
                                 bg="#000", cursor="crosshair", highlightthickness=0)
        self._canvas.pack()
        self._canvas.bind("<Button-1>", self._on_click)

        # Botões
        bf = tk.Frame(root, bg=BG)
        bf.pack(pady=8)
        self._btn_save = tk.Button(bf, text="✓  Salvar no config.ini",
                                   command=self._save,
                                   bg="#14532d", fg=FG, relief="flat",
                                   font=("Segoe UI", 11, "bold"), padx=14, pady=6,
                                   state="disabled")
        self._btn_save.pack(side="left", padx=8)

        tk.Button(bf, text="↩  Refazer último clique",
                  command=self._undo,
                  bg=BTN, fg=FG, relief="flat",
                  font=("Segoe UI", 10), padx=12, pady=6).pack(side="left", padx=8)

        tk.Button(bf, text="📷  Atualizar captura",
                  command=self._refresh,
                  bg=BTN, fg=FG, relief="flat",
                  font=("Segoe UI", 10), padx=12, pady=6).pack(side="left", padx=8)

        self._update_ui()
        self._redraw()

    # ── ui ────────────────────────────────────────────────────────────────────

    def _update_ui(self):
        total = len(STEPS)  # 6
        if self.step < total:
            msg, _, _ = STEPS[self.step]
            self._lbl_step.config(text=f"Passo {self.step + 1}/{total}:  {msg}")
            done = [STEPS[i][0].split("—")[0].strip() for i in range(self.step)]
            sub = "Concluídos: " + " | ".join(done) if done else \
                  "Clique diretamente sobre a carta indicada na imagem abaixo."
            if self.step == 4:
                sub += "  —  2 mesas calibradas: pode salvar agora ou continuar com a 3ª mesa."
            self._lbl_sub.config(text=sub)
            # Habilita salvar após 2 mesas (passos 1-4 concluídos)
            if self.step >= 4:
                self._btn_save.config(state="normal")
        else:
            self._lbl_step.config(text="✓ Todos os pontos registrados (3 mesas)!")
            self._lbl_sub.config(text="Confira as caixas coloridas e clique Salvar.")
            self._btn_save.config(state="normal")

    def _redraw(self):
        img = self.full_img.copy()
        img = img.resize((int(self.img_w * self.scale),
                          int(self.img_h * self.scale)), Image.NEAREST)

        # Desenha regiões já calculadas
        for key, (sx, sy) in self.clicks.items():
            bx = int(sx * self.scale)
            by = int(sy * self.scale)
            if "hand" in key:
                color = "#4ade80" if key == "hand1" else ("#f97316" if key == "hand2" else "#facc15")
                for dx in HAND_DX:
                    x0 = bx + int(dx  * self.scale)
                    x1 = x0 + max(2, int(HAND_W  * self.scale))
                    y1 = by + max(2, int(HAND_H  * self.scale))
                    draw = ImageDraw.Draw(img)
                    draw.rectangle([x0, by, x1, y1], outline=color, width=2)
            else:
                color = "#60a5fa" if key == "board1" else ("#e879f9" if key == "board2" else "#f87171")
                for dx in BOARD_DX:
                    x0 = bx + int(dx  * self.scale)
                    x1 = x0 + max(2, int(BOARD_W * self.scale))
                    y1 = by + max(2, int(BOARD_H * self.scale))
                    draw = ImageDraw.Draw(img)
                    draw.rectangle([x0, by, x1, y1], outline=color, width=2)

            # Marca o ponto clicado
            draw = ImageDraw.Draw(img)
            draw.ellipse([bx - 5, by - 5, bx + 5, by + 5], outline="white", width=2)

        self._tk_img = ImageTk.PhotoImage(img)
        self._canvas.delete("all")
        self._canvas.create_image(0, 0, anchor="nw", image=self._tk_img)

    # ── eventos ───────────────────────────────────────────────────────────────

    def _on_click(self, event):
        if self.step >= len(STEPS):
            return
        # Converte de coordenadas do canvas para coordenadas de tela reais
        screen_x = int(event.x / self.scale) + self.monitor["left"]
        screen_y = int(event.y / self.scale) + self.monitor["top"]

        _, key, _ = STEPS[self.step]
        self.clicks[key] = (screen_x, screen_y)
        self.step += 1
        self._update_ui()
        self._redraw()

    def _undo(self):
        if self.step > 0:
            self.step -= 1
            _, key, _ = STEPS[self.step]
            self.clicks.pop(key, None)
            self._btn_save.config(state="disabled")
            self._update_ui()
            self._redraw()

    def _refresh(self):
        self.full_img, self.monitor = _full_screenshot()
        self._redraw()

    # ── salvar ────────────────────────────────────────────────────────────────

    def _save(self):
        h1x, h1y = self.clicks["hand1"]
        b1x, b1y = self.clicks["board1"]
        h2x, h2y = self.clicks["hand2"]
        b2x, b2y = self.clicks["board2"]

        mesa1_hand, mesa1_board = _build_regions(h1x, h1y, b1x, b1y)
        mesa2_hand, mesa2_board = _build_regions(h2x, h2y, b2x, b2y)

        mesa3_hand = mesa3_board = None
        msg_extra = ""
        if "hand3" in self.clicks and "board3" in self.clicks:
            h3x, h3y = self.clicks["hand3"]
            b3x, b3y = self.clicks["board3"]
            mesa3_hand, mesa3_board = _build_regions(h3x, h3y, b3x, b3y)
            msg_extra = f"\nMesa 3 mão:  ({h3x}, {h3y})\nMesa 3 board: ({b3x}, {b3y})"

        _save_to_config(mesa1_hand, mesa1_board, mesa2_hand, mesa2_board,
                        mesa3_hand, mesa3_board)

        n_mesas = 3 if mesa3_hand else 2
        messagebox.showinfo(
            "Salvo!",
            f"Coordenadas de {n_mesas} mesas salvas no config.ini.\n\n"
            f"Mesa 1 mão:  ({h1x}, {h1y})\n"
            f"Mesa 1 board: ({b1x}, {b1y})\n"
            f"Mesa 2 mão:  ({h2x}, {h2y})\n"
            f"Mesa 2 board: ({b2x}, {b2y})"
            f"{msg_extra}\n\n"
            "Reinicie o hud_app.py para aplicar."
        )
        self.root.destroy()


def main():
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except AttributeError:
            pass

    root = tk.Tk()
    CalibrApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
