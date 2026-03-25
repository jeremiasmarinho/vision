"""
gui_widgets.py - Tkinter GUI overlay widgets for the HUD.
Reconstructed from Python 3.11 bytecode.
"""
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk
import card_reader


class DraggableOverlayWindow(tk.Toplevel):
    """Janela de overlay arrastavel que fica sobre outras janelas."""

    def __init__(self, master, owner_hwnd, overlay_type, title=""):
        super().__init__(master)
        self.overrideredirect(True)
        self.wm_attributes("-topmost", True)
        self.config(bg="white")
        self._start_x = None
        self._start_y = None
        self.main_frame = tk.Frame(self, bg="white")
        self.main_frame.pack(fill="both", expand=True)
        self.owner_hwnd = owner_hwnd
        self.overlay_type = overlay_type
        self.bind("<ButtonPress-1>", self._start_move)
        self.bind("<B1-Motion>", self._on_motion)
        self.bind("<ButtonRelease-1>", self._stop_move)

    def _start_move(self, event):
        self.master.pause_monitoring()
        self._start_x = event.x
        self._start_y = event.y

    def _on_motion(self, event):
        x = self.winfo_pointerx() - self._start_x
        y = self.winfo_pointery() - self._start_y
        self.geometry(f"+{x}+{y}")

    def _stop_move(self, event):
        self.master.resume_monitoring()
        if self.overlay_type != "board":
            self.master.sync_and_save_overlay_position(self.owner_hwnd, self.overlay_type)

    def update_cards(self, results):
        """Atualiza as cartas exibidas na janela."""
        for widget in self.main_frame.winfo_children():
            widget.destroy()
        color_map = {"h": "red", "d": "blue", "c": "green", "s": "black"}
        for i, card_info in enumerate(results):
            rank = card_info.get("rank", "")
            suit = card_info.get("suit", "")
            if not rank:
                rank = "?"
            display_text = rank if rank != "_" else ""
            fg_color = color_map.get(suit, "gray")
            card_label = tk.Label(
                self.main_frame,
                text=display_text,
                font=("Arial", 14, "bold"),
                fg=fg_color,
                bg="white"
            )
            card_label.pack(side=tk.LEFT, padx=0)
            card_label.bind("<ButtonPress-1>", self._start_move)
            card_label.bind("<B1-Motion>", self._on_motion)
            card_label.bind("<ButtonRelease-1>", self._stop_move)
            card_label.bind(
                "<Button-3>",
                lambda event, c=card_info, h=self.owner_hwnd: self.master.handle_card_click(event, c, h)
            )

    def update_text(self, text, bg_color="black", text_color="white"):
        """Atualiza texto na janela."""
        for widget in self.main_frame.winfo_children():
            widget.destroy()
        label = tk.Label(
            self.main_frame,
            text=text,
            font=("Arial", 14, "bold"),
            fg=text_color,
            bg=bg_color
        )
        label.pack(side=tk.LEFT, padx=5, pady=2)
        label.bind("<ButtonPress-1>", self._start_move)
        label.bind("<B1-Motion>", self._on_motion)
        label.bind("<ButtonRelease-1>", self._stop_move)

    def update_tip(self, text, color="black", game_client_width=378):
        """Atualiza dica de texto na janela."""
        for widget in self.main_frame.winfo_children():
            widget.destroy()
        label = tk.Label(
            self.main_frame,
            text=text,
            font=("Arial", 10),
            fg=color,
            bg="#FFFFAA",
            wraplength=160,
            justify=tk.CENTER
        )
        label.pack(side=tk.LEFT, padx=5, pady=2, fill=tk.X, expand=True)
        label.bind("<ButtonPress-1>", self._start_move)
        label.bind("<B1-Motion>", self._on_motion)
        label.bind("<ButtonRelease-1>", self._stop_move)


def prompt_for_template(app, card_info):
    """Exibe janela para o usuario corrigir o rank de uma carta."""
    label = None
    img = card_info.get("image")

    win = tk.Toplevel(app)
    win.title("Corrigir Carta")
    win.geometry("320x200")
    win.attributes("-topmost", True)
    win.lift()
    win.focus_force()

    tk.Label(win, text="Qual e esta carta?").pack(pady=(20, 5))

    if img is not None:
        try:
            photo = img.resize((60, 48), Image.NEAREST)
            photo = ImageTk.PhotoImage(photo)
            img_label = tk.Label(win, image=photo)
            img_label.image = photo
            img_label.pack(pady=(0, 5))
        except Exception:
            pass

    button_frame = tk.Frame(win)
    button_frame.pack(pady=(0, 5), padx=5)

    ranks_list = [
        ("A", "A"), ("K", "K"), ("Q", "Q"), ("J", "J"), ("10", "T"),
        ("9", "9"), ("8", "8"), ("7", "7"), ("6", "6"),
        ("5", "5"), ("4", "4"), ("3", "3"), ("2", "2")
    ]

    def _on_rank_click(rank_to_save):
        try:
            if card_info.get("image") is None:
                messagebox.showerror("Erro", "Sem imagem para salvar.", parent=win)
                return
            card_reader.save_template(card_info["image"], rank_to_save)
            win.destroy()
        except Exception as e:
            messagebox.showerror("Erro", str(e), parent=win)

    row1 = tk.Frame(button_frame)
    row1.pack(pady=2, padx=2)
    row2 = tk.Frame(button_frame)
    row2.pack(pady=2, padx=2)

    for i, (disp, val) in enumerate(ranks_list):
        p = row1 if i < 7 else row2
        btn = tk.Button(
            p,
            text=disp,
            width=3,
            height=2,
            command=lambda v=val: _on_rank_click(v)
        )
        btn.pack(side=tk.LEFT, padx=2, pady=2)

    tk.Button(win, text="Cancelar", command=lambda v=None: win.destroy()).pack(side=tk.BOTTOM, pady=5)
    win.transient(app)
    win.grab_set()
    win.wait_window()


class JanelaCartasVivas(tk.Toplevel):
    """Janela que exibe o mapa de cartas vivas do deck."""

    def __init__(self, master):
        super().__init__(master)
        self.title("Cartas Vivas")
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.withdraw)
        self.configure(bg="white")
        self.frame_grid = tk.Frame(self, bg="white")
        self.frame_grid.pack(padx=2, pady=1)
        self.mapa_labels = {}
        self.cartas_selecionadas = set()
        self.naipes = ("s", "h", "c", "d")
        self.ranks = ("2", "3", "4", "5", "6", "7", "8", "9", "T", "J", "Q", "K", "A")
        self.cores_naipe = {"s": "black", "h": "red", "c": "#32CD32", "d": "blue"}

        for i, naipe in enumerate(self.naipes):
            for j, rank in enumerate(self.ranks):
                card_str = f"{rank}{naipe}"
                txt = "10" if rank == "T" else rank
                cor = self.cores_naipe[naipe]
                lbl = tk.Label(
                    self.frame_grid,
                    text=txt,
                    font=("Consolas", 12, "bold"),
                    fg=cor,
                    bg="white",
                    width=3,
                    cursor="hand2"
                )
                lbl.grid(row=i, column=j, padx=0, pady=0)
                lbl.bind("<Button-1>", lambda e, c=card_str: self.toggle_selecao_carta(c))
                self.mapa_labels[card_str] = lbl

    def toggle_selecao_carta(self, card_str):
        """Toggle selecao de uma carta viva."""
        if card_str in self.cartas_selecionadas:
            self.cartas_selecionadas.remove(card_str)
        else:
            self.cartas_selecionadas.add(card_str)
        self._atualizar_visual_carta(card_str)
        if hasattr(self.master, "on_carta_viva_clicada"):
            self.master.on_carta_viva_clicada(card_str)

    def limpar_selecoes(self):
        """Limpa todas as selecoes de cartas."""
        self.cartas_selecionadas.clear()
        for card_str in self.mapa_labels.keys():
            self._atualizar_visual_carta(card_str)

    def _atualizar_visual_carta(self, card_str):
        """Atualiza visual de uma carta especifica baseado no estado."""
        lbl = self.mapa_labels.get(card_str)
        if lbl is None:
            return
        naipe = card_str[-1]
        if card_str in self.cartas_selecionadas:
            lbl.config(fg=self.cores_naipe.get(naipe, "black"), bg="#FFFF99")
        else:
            current_fg = lbl.cget("fg")
            if current_fg == "#E0E0E0":
                lbl.config(fg="#E0E0E0", bg="white")
            else:
                lbl.config(fg=self.cores_naipe.get(naipe, "black"), bg="white")

    def atualizar_cartas_vivas(self, cartas_mortas_set):
        """
        Pinta de cinza claro as cartas que estao no set (mortas).
        Pinta da cor normal as que nao estao (vivas).
        Desseleciona automaticamente cartas que ficaram mortas.
        """
        cartas_a_remover = [c for c in self.cartas_selecionadas if c in cartas_mortas_set]
        for card_str in cartas_a_remover:
            self.cartas_selecionadas.remove(card_str)

        for naipe in self.naipes:
            for rank in self.ranks:
                card_str = f"{rank}{naipe}"
                lbl = self.mapa_labels.get(card_str)
                if lbl is None:
                    continue
                if card_str in cartas_mortas_set:
                    lbl.config(fg="#E0E0E0", bg="white")
                elif card_str in self.cartas_selecionadas:
                    lbl.config(fg=self.cores_naipe.get(naipe, "black"), bg="#FFFF99")
                else:
                    lbl.config(fg=self.cores_naipe.get(naipe, "black"), bg="white")
