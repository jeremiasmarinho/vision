"""
debug_captura.py — Diagnóstico visual das regiões de captura.
Salva imagens ampliadas de cada região e imprime RGB detectados.
Execute com as janelas do PPPoker abertas.
"""
import configparser, os, glob
import cv2, mss, numpy as np
from PIL import Image

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.ini")
OUT_DIR     = os.path.join(os.path.dirname(__file__), "debug_regioes")
os.makedirs(OUT_DIR, exist_ok=True)

VALID_RANKS   = frozenset({"A","K","Q","J","T","9","8","7","6","5","4","3","2"})
RANK_THRESH   = 0.55   # threshold mais baixo para debug
WHITE_THRESH  = 240
RED_DOM, GRN_DOM, BLU_DOM = 30, 20, 20

def _load_templates():
    templates = {}
    base = os.path.dirname(__file__)
    for path in sorted(glob.glob(os.path.join(base, "*.png"))):
        base_n = os.path.splitext(os.path.basename(path))[0]
        if base_n.startswith(("tpl_", "template_")):
            continue
        rank = base_n.split("_")[0].upper()
        if rank not in VALID_RANKS:
            continue
        img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if img is not None:
            templates.setdefault(rank, []).append(img)
    return templates

def _suit_from_rgb(r, g, b):
    if r - max(g, b) > RED_DOM: return "h"
    if g - max(r, b) > GRN_DOM: return "c"
    if b - max(r, g) > BLU_DOM: return "d"
    return "s"

def _detect(region, templates, sct, expand=8):
    re_ = {"top": region["top"]-expand, "left": region["left"]-expand,
           "width": region["width"]+expand*2, "height": region["height"]+expand*2}
    ro  = dict(region)
    raw_e = np.array(sct.grab(re_))
    raw_o = np.array(sct.grab(ro))
    gray  = cv2.cvtColor(raw_e, cv2.COLOR_BGRA2GRAY)
    _, bw = cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY)

    best_rank, best_score = None, -1.0
    for rank, imgs in templates.items():
        for tpl in imgs:
            rh, rw = bw.shape; th, tw = tpl.shape
            if th > rh or tw > rw:
                sc = min(rh/th, rw/tw)
                tpl = cv2.resize(tpl, (max(1,int(tw*sc)), max(1,int(th*sc))), cv2.INTER_AREA)
                th, tw = tpl.shape
            if th > rh or tw > rw:
                continue
            res = cv2.matchTemplate(bw, tpl, cv2.TM_CCOEFF_NORMED)
            _, mv, _, _ = cv2.minMaxLoc(res)
            if mv > best_score:
                best_score, best_rank = mv, rank

    # RGB
    h, w = raw_o.shape[:2]
    y0, y1 = int(h*.15), int(h*.85)
    x0, x1 = int(w*.15), int(w*.85)
    crop = raw_o[y0:y1, x0:x1]
    rgb  = cv2.cvtColor(crop, cv2.COLOR_BGRA2RGB).astype(np.float32)
    rc, gc, bc = rgb[:,:,0], rgb[:,:,1], rgb[:,:,2]
    wm = (rc>WHITE_THRESH) & (gc>WHITE_THRESH) & (bc>WHITE_THRESH)
    dm = (rc<30) & (gc<30) & (bc<30)
    mask = ~(wm | dm)
    n = int(mask.sum())
    if n > 0:
        rv, gv, bv = float(rc[mask].mean()), float(gc[mask].mean()), float(bc[mask].mean())
    else:
        rv, gv, bv = 0.0, 0.0, 0.0

    suit = _suit_from_rgb(rv, gv, bv)
    return best_rank, best_score, suit, rv, gv, bv, raw_o

def main():
    parser = configparser.ConfigParser()
    parser.read(CONFIG_PATH, encoding="utf-8")
    templates = _load_templates()
    print(f"Templates: {len(templates)} ranks")

    with mss.mss() as sct:
        for sec_name in ["Layout_instancia_1", "Layout_instancia_2"]:
            if sec_name not in parser:
                print(f"[SKIP] {sec_name} não encontrado")
                continue
            sec = parser[sec_name]
            print(f"\n{'='*50}")
            print(f"  {sec_name}")
            print(f"{'='*50}")

            for i in range(1, 7):
                key = f"hand_card{i}"
                if key not in sec:
                    continue
                parts = [p.strip() for p in sec[key].split(",")]
                region = {"left": int(parts[0]), "top": int(parts[1]),
                          "width": int(parts[2]), "height": int(parts[3])}
                rank, score, suit, rv, gv, bv = _detect(region, templates, sct)[:6]
                raw = _detect(region, templates, sct)[6]

                # Salva imagem ampliada
                img = Image.fromarray(cv2.cvtColor(raw, cv2.COLOR_BGRA2RGB))
                img = img.resize((img.width*8, img.height*8), Image.NEAREST)
                fname = f"{sec_name}_hand{i}.png"
                img.save(os.path.join(OUT_DIR, fname))

                detected = f"{rank}{suit}" if rank and score >= RANK_THRESH else f"?? (score={score:.2f})"
                print(f"  hand{i}: {detected:8s}  RGB=({rv:.0f},{gv:.0f},{bv:.0f})  score={score:.2f}")

            for i in range(1, 6):
                key = f"board_card{i}"
                if key not in sec:
                    continue
                parts = [p.strip() for p in sec[key].split(",")]
                region = {"left": int(parts[0]), "top": int(parts[1]),
                          "width": int(parts[2]), "height": int(parts[3])}
                rank, score, suit, rv, gv, bv = _detect(region, templates, sct)[:6]
                detected = f"{rank}{suit}" if rank and score >= RANK_THRESH else f"?? (score={score:.2f})"
                print(f"  board{i}: {detected:8s}  RGB=({rv:.0f},{gv:.0f},{bv:.0f})  score={score:.2f}")

    print(f"\nImagens salvas em: {OUT_DIR}")
    print("Abra as imagens para verificar se as regiões estão sobre as cartas corretas.")

if __name__ == "__main__":
    main()
