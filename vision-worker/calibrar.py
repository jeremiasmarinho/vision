"""
calibrar.py — Calibração simplificada de posição das cartas (2 instâncias)
===========================================================================
Interface gráfica com botões para ajustar o deslocamento entre as duas
janelas do emulador. Não requer conhecimento técnico.

Uso:
    cd vision-worker
    python calibrar.py
"""

import configparser
import os
import sys
import threading
import tkinter as tk
from tkinter import messagebox

import mss
import numpy as np
from PIL import Image, ImageDraw, ImageTk

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.ini")

PREVIEW_W    = 300   # largura do preview (px)
PREVIEW_H    = 120   # altura do preview (px)
DARK_THRESH  = 30
WHITE_THRESH = 240


# ── helpers de config ─────────────────────────────────────────────────────────

def _load_base_regions():
    parser = configparser.ConfigParser()
    parser.read(CONFIG_PATH, encoding="utf-8")

    selected = ""
    if "CurrentProfile" in parser:
        selected = parser["CurrentProfile"].get("selected", "").strip()
    if not selected or selected not in parser:
        for s in parser.sections():
            if s.lower().startswith("layout_"):
                selected = s
                break

    if not selected or selected not in parser:
        return [], [], "(sem layout)"

    sec = parser[selected]

    def read_regions(prefix, count):
        out = []
        for i in range(1, count + 1):
            key = f"{prefix}{i}"
            if key not in sec:
                break
            parts = [p.strip() for p in sec[key].split(",")]
            if len(parts) != 4:
                break
            left, top, w, h = map(int, parts)
            out.append({"left": left, "top": top, "width": w, "height": h})
        return out

    return read_regions("hand_card", 6), read_regions("board_card", 5), selected


def _saved_offset():
    parser = configparser.ConfigParser()
    parser.read(CONFIG_PATH, encoding="utf-8")
    try:
        return int(parser["InstanciasCalibracao"]["offset_x_p2"])
    except (KeyError, ValueError):
        return 561   # valor padrão razoável


def _save_offset(ox: int):
    parser = configparser.ConfigParser()
    parser.read(CONFIG_PATH, encoding="utf-8")
    if "InstanciasCalibracao" not in parser:
        parser["InstanciasCalibracao"] = {}
    parser["InstanciasCalibracao"]["offset_x_p2"] = str(ox)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        parser.write(f)


# ── captura e score ───────────────────────────────────────────────────────────

def _envelope(regions: list[dict]) -> dict | None:
    if not regions:
        return None
    pad  = 25
    lft  = min(r["left"]             for r in regions) - pad
    top  = min(r["top"]              for r in regions) - pad
    rgt  = max(r["left"] + r["width"]  for r in regions) + pad
    bot  = max(r["top"]  + r["height"] for r in regions) + pad
    return {"left": lft, "top": top, "width": rgt - lft, "height": bot - top}


def _content_score(bgra: np.ndarray) -> float:
    gray = bgra[:, :, :3].max(axis=2)
    useful = np.sum((gray > DARK_THRESH) & (gray < WHITE_THRESH))
    return float(useful) / max(gray.size, 1) * 100


def _capture(sct: mss.mss, env: dict, offset_x: int = 0) -> tuple[Image.Image, float]:
    region = {
        "left":   env["left"] + offset_x,
        "top":    env["top"],
        "width":  max(env["width"],  1),
        "height": max(env["height"], 1),
    }
    try:
        raw   = sct.grab(region)
        bgra  = np.array(raw)
        score = _content_score(bgra)
        rgb   = bgra[:, :, [2, 1, 0]]          # BGR→RGB (sem canal alfa)
        img   = Image.fromarray(rgb.astype(np.uint8))
        img   = img.resize((PREVIEW_W, PREVIEW_H), Image.NEAREST)
    except Exception:
        img   = Image.new("RGB", (PREVIEW_W, PREVIEW_H), (40, 20, 20))
        score = 0.0
    return img, score


def _scan_best_offset(env: dict, progress_cb=None) -> tuple[int, float]:
    best_dx, best_score = 0, 0.0
    with mss.mss() as sct:
        for dx in range(0, 701, 2):
            region = {
                "left":   env["left"] + dx,
                "top":    env["top"],
                "width":  max(env["width"],  1),
                "height": max(env["height"], 1),
            }
            try:
                raw   = sct.grab(region)
                bgra  = np.array(raw)
                score = _content_score(bgra)
                if score > best_score and dx > 40:
                    best_score = score
                    best_dx    = dx
            except Exception:
                pass
            if progress_cb and dx % 60 == 0:
                progress_cb(dx)
    return best_dx, best_score


# ── placeholder enquanto não há captura ──────────────────────────────────────

def _placeholder(text: str) -> Image.Image:
    img  = Image.new("RGB", (PREVIEW_W, PREVIEW_H), (28, 28, 40))
    draw = ImageDraw.Draw(img)
    draw.text((10, PREVIEW_H // 2 - 8), text, fill=(120, 120, 140))
    return img


# ── App principal ─────────────────────────────────────────────────────────────

class CalibrarApp:

    BG  = "#14141f"
    BG2 = "#1e1e2e"
    FG  = "#d0d0e0"
    ACC = "#4ade80"
    WAR = "#facc15"
    ERR = "#f87171"
    BTN = "#2a2a3e"

    def __init__(self, root: tk.Tk):
        self.root    = root
        self.offset  = tk.IntVar(value=_saved_offset())
        self._sct    = mss.mss()
        self._live   = True
        self._tk_p1  = None
        self._tk_p2  = None

        hand, board, self.layout = _load_base_regions()
        self.env = _envelope(hand + board)

        root.title("Calibração das Cartas")
        root.configure(bg=self.BG)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build()
        self._tick()

    # ── construção da interface ───────────────────────────────────────────────

    def _build(self):
        r = self.root
        BG, BG2, FG, ACC, BTN = self.BG, self.BG2, self.FG, self.ACC, self.BTN

        # Título
        tk.Label(r, text="Calibração — Posição das Cartas",
                 bg=BG, fg=ACC, font=("Segoe UI", 15, "bold")).pack(pady=(14, 2))
        tk.Label(r, text=f"Layout ativo: {self.layout}",
                 bg=BG, fg="#666", font=("Segoe UI", 9)).pack()

        if self.env is None:
            tk.Label(r, text="⚠  Nenhum layout encontrado no config.ini.",
                     bg=BG, fg=self.ERR, font=("Segoe UI", 11)).pack(pady=20)
            return

        # Previews lado a lado
        pf = tk.Frame(r, bg=BG)
        pf.pack(padx=18, pady=10)

        self._lbl_img_p1, self._lbl_score_p1 = self._preview_panel(
            pf, col=0, title="Mesa 1  (referência)")
        self._lbl_img_p2, self._lbl_score_p2 = self._preview_panel(
            pf, col=1, title="Mesa 2  (ajustar →)")

        # Controle de offset
        cf = tk.Frame(r, bg=BG)
        cf.pack(pady=6)

        tk.Label(cf, text="Deslocamento da Mesa 2:",
                 bg=BG, fg=FG, font=("Segoe UI", 11)).grid(row=0, column=0,
                                                             columnspan=7, pady=(0, 8))

        bkw = dict(bg=BTN, fg=FG, relief="flat", cursor="hand2",
                   font=("Segoe UI", 12, "bold"), padx=10, pady=6)

        tk.Button(cf, text="−100", command=lambda: self._adj(-100), **bkw).grid(row=1, column=0, padx=3)
        tk.Button(cf, text="−10",  command=lambda: self._adj(-10),  **bkw).grid(row=1, column=1, padx=3)
        tk.Button(cf, text="−1",   command=lambda: self._adj(-1),   **bkw).grid(row=1, column=2, padx=3)

        tk.Label(cf, textvariable=self.offset, bg=BG, fg=ACC,
                 font=("Segoe UI", 22, "bold"), width=5).grid(row=1, column=3, padx=10)
        tk.Label(cf, text="px", bg=BG, fg=FG,
                 font=("Segoe UI", 11)).grid(row=1, column=4)

        tk.Button(cf, text="+1",   command=lambda: self._adj(1),   **bkw).grid(row=1, column=5, padx=3)
        tk.Button(cf, text="+10",  command=lambda: self._adj(10),  **bkw).grid(row=1, column=6, padx=3)
        tk.Button(cf, text="+100", command=lambda: self._adj(100), **bkw).grid(row=1, column=7, padx=3)

        # Ações
        af = tk.Frame(r, bg=BG)
        af.pack(pady=(8, 6))

        tk.Button(af, text="🔍  Detectar automaticamente",
                  command=self._auto,
                  bg="#1a3a5c", fg=FG, relief="flat", cursor="hand2",
                  font=("Segoe UI", 11), padx=16, pady=7
                  ).pack(side="left", padx=8)

        tk.Button(af, text="✓  Salvar",
                  command=self._save,
                  bg="#14532d", fg=FG, relief="flat", cursor="hand2",
                  font=("Segoe UI", 11, "bold"), padx=16, pady=7
                  ).pack(side="left", padx=8)

        # Status
        self._status = tk.Label(r,
            text="Ajuste até a Mesa 2 mostrar a imagem do jogo.",
            bg=BG, fg="#888", font=("Segoe UI", 9), wraplength=620)
        self._status.pack(pady=(2, 12))

    def _preview_panel(self, parent, col: int, title: str):
        BG2, FG, ACC = self.BG2, self.FG, self.ACC
        f = tk.Frame(parent, bg=BG2, bd=0, highlightbackground="#333",
                     highlightthickness=1)
        f.grid(row=0, column=col, padx=8)
        tk.Label(f, text=title, bg=BG2, fg=FG,
                 font=("Segoe UI", 10, "bold")).pack(pady=(8, 4))
        ph   = ImageTk.PhotoImage(_placeholder("Aguardando..."))
        limg = tk.Label(f, image=ph, bg=BG2)
        limg.pack(padx=6)
        lscr = tk.Label(f, text="—", bg=BG2, fg=ACC,
                         font=("Segoe UI", 11, "bold"))
        lscr.pack(pady=(4, 8))
        limg._ph = ph   # evita garbage-collect
        return limg, lscr

    # ── lógica ───────────────────────────────────────────────────────────────

    def _adj(self, delta: int):
        self.offset.set(max(0, self.offset.get() + delta))

    def _tick(self):
        if not self._live:
            return
        if self.env:
            ox = self.offset.get()
            img1, s1 = _capture(self._sct, self.env, offset_x=0)
            img2, s2 = _capture(self._sct, self.env, offset_x=ox)
            self._set_preview(self._lbl_img_p1, self._lbl_score_p1, img1, s1)
            self._set_preview(self._lbl_img_p2, self._lbl_score_p2, img2, s2)
        self.root.after(350, self._tick)

    def _set_preview(self, lbl_img, lbl_score, img: Image.Image, score: float):
        tk_img = ImageTk.PhotoImage(img)
        lbl_img.configure(image=tk_img)
        lbl_img._ph = tk_img
        if score > 8:
            cor, txt = self.ACC, f"Conteúdo:  {score:.0f}%  ✓"
        elif score > 2:
            cor, txt = self.WAR, f"Conteúdo:  {score:.0f}%  ?"
        else:
            cor, txt = self.ERR, f"Conteúdo:  {score:.0f}%  ✗ (sem imagem)"
        lbl_score.configure(text=txt, fg=cor)

    def _auto(self):
        if self.env is None:
            return
        self._set_status("🔍  Varrendo a tela... aguarde alguns segundos.")

        def run():
            dx, score = _scan_best_offset(
                self.env,
                progress_cb=lambda d: self.root.after(
                    0, lambda: self._set_status(f"🔍  Varrendo... {d} / 700 px")),
            )
            self.root.after(0, lambda: self._on_auto(dx, score))

        threading.Thread(target=run, daemon=True).start()

    def _on_auto(self, dx: int, score: float):
        self.offset.set(dx)
        if score > 5:
            self._set_status(
                f"✓  Detectado: offset {dx} px  (conteúdo {score:.0f}%). "
                "Confira o preview da Mesa 2 e clique em Salvar.")
        else:
            self._set_status(
                f"⚠  Nada encontrado (score={score:.1f}%). "
                "Verifique se a Mesa 2 está visível na tela.")

    def _save(self):
        ox = self.offset.get()
        _save_offset(ox)
        self._set_status(
            f"✓  Offset {ox} px salvo.  "
            f"Inicie a Mesa 2 com:   python main.py --player 2 --offset-x {ox}")
        messagebox.showinfo(
            "Salvo!",
            f"Offset  {ox} px  salvo no config.ini.\n\n"
            f"Para iniciar a Mesa 2:\n"
            f"python main.py --player 2 --offset-x {ox}",
        )

    def _set_status(self, msg: str):
        self._status.configure(text=msg)
        self.root.update_idletasks()

    def _on_close(self):
        self._live = False
        try:
            self._sct.close()
        except Exception:
            pass
        self.root.destroy()


def main():
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except AttributeError:
            pass

    root = tk.Tk()
    CalibrarApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
