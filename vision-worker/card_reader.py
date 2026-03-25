"""
card_reader.py - Screen-based card recognition module using template matching.
Reconstructed from Python 3.11 bytecode.
"""
import os
import sys
import time
import configparser
from PIL import Image, ImageStat
import cv2
import numpy as np
import uuid


# --- Path helpers ---

def get_base_path():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_internal_path(relative_path):
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(get_base_path(), relative_path)


def get_external_path(relative_path):
    return os.path.join(get_base_path(), relative_path)


# --- Module-level constants ---

CONFIG_PATH = get_external_path("config.ini")
INTERNAL_TEMPLATE_DIR = get_internal_path("templates")
EXTERNAL_TEMPLATE_DIR = get_external_path("templates")
DEFAULT_BASE_URL = "https://sisweb.app/hud2025/play"
PLAYER_ID = str(uuid.uuid4())
ANCHOR_TEMPLATE_FILENAME = "template_plo6.png"
LOADED_PROFILES = {}
DEFAULT_PROFILE_NAME = "Layout_Emulator"
TEMPLATES = {}

# Populated by load_config_values()
IMG_CACHE = {}
CONFIG_DATA = {}
POS_MAP = {}
BASE_URL = DEFAULT_BASE_URL
RAW_CONFIG = None
BOARD_POS = None
HAND_POS = None
STRENGTH_POS = None
ADVICE_POS = None
MAIN_POS = None
VIVAS_POS = None


# --- Layout helpers ---

def get_layout_bbox(prof_data):
    """Calcula os limites dinamicos do layout com margem de 50px."""
    opps = prof_data.get("opp_coords", [])
    hand = prof_data.get("hand_coords", [])
    all_coords = opps + hand
    if not all_coords:
        return {"x_min": 0, "y_min": 0, "x_max": 367, "y_max": 700}
    x_min = min(c.get("x", 0) for c in all_coords) - 50
    y_min = min(c.get("y", 0) for c in all_coords) - 50
    x_max = max(c.get("x", 0) + c.get("w", 0) for c in all_coords) + 50
    y_max = max(c.get("y", 0) + c.get("h", 0) for c in all_coords) + 50
    return {"x_min": x_min, "y_min": y_min, "x_max": x_max, "y_max": y_max}


def load_config_values():
    """Carrega configuracoes do arquivo config.ini e popula globals."""
    global LOADED_PROFILES, DEFAULT_PROFILE_NAME, BASE_URL, PLAYER_ID
    global BOARD_POS, HAND_POS, STRENGTH_POS, ADVICE_POS, MAIN_POS, VIVAS_POS
    global POS_MAP, RAW_CONFIG

    config = configparser.ConfigParser()
    try:
        config.read(CONFIG_PATH, encoding="utf-8")
    except Exception as e:
        print(f"Erro config: {e}")

    RAW_CONFIG = config
    LOADED_PROFILES = {}

    for section in config.sections():
        if not section.startswith("Layout_"):
            continue
        profile_data = {}
        key = section
        profile_data["anchor_template"] = config.get(section, "anchor_template", fallback=ANCHOR_TEMPLATE_FILENAME)
        profile_data["anchor_template_2"] = config.get(section, "anchor_template_2", fallback=None)
        profile_data["anchor_std_cx"] = config.getfloat(section, "anchor_std_cx", fallback=0.0)
        profile_data["anchor_std_cy"] = config.getfloat(section, "anchor_std_cy", fallback=0.0)
        profile_data["anchor_std_cx_2"] = config.getfloat(section, "anchor_std_cx_2", fallback=0.0)
        profile_data["anchor_std_cy_2"] = config.getfloat(section, "anchor_std_cy_2", fallback=0.0)
        profile_data["anchor_std_x"] = config.getint(section, "anchor_std_x", fallback=0)
        profile_data["anchor_std_y"] = config.getint(section, "anchor_std_y", fallback=0)

        coord_groups = (
            ("hand_coords", 6, "hand_card"),
            ("board_coords", 5, "board_card"),
            ("opp_coords", 5, "opponent_seat"),
        )
        for (group_key, count, prefix) in coord_groups:
            items = []
            for i in range(1, count + 1):
                val = config.get(section, f"{prefix}{i}", fallback=None)
                if val:
                    x, y, w, h = map(int, val.split(","))
                    items.append({"x": x, "y": y, "w": w, "h": h})
            profile_data[group_key] = items

        profile_data["bbox_std"] = get_layout_bbox(profile_data)
        LOADED_PROFILES[key] = profile_data

    # Set default profile
    if LOADED_PROFILES:
        keys = list(LOADED_PROFILES.keys())
        DEFAULT_PROFILE_NAME = keys[0]

    if config.has_section("CurrentProfile"):
        sel = config.get("CurrentProfile", "selected", fallback=None)
        if sel and sel in LOADED_PROFILES:
            DEFAULT_PROFILE_NAME = sel

    # Window positions
    pos_map = {}
    if config.has_section("GlobalPositions"):
        wp_win = config["GlobalPositions"]
        pos_map["main_window_pos"] = wp_win.get("main_window_pos", "600x280+100+100")
        pos_map["vivas_window_pos"] = wp_win.get("vivas_window_pos", "+800+100")

    if config.has_section("Overlays"):
        wp_ov = config["Overlays"]
        defaults_ov = {
            "board_offset": "0,-83",
            "hand_offset": "49,193",
            "strength_offset": "-164,74",
            "advice_offset": "-77,-354",
        }
        for k in ("board_offset", "hand_offset", "strength_offset", "advice_offset"):
            pos_map[k] = wp_ov.get(k, defaults_ov[k])

    POS_MAP = pos_map
    BOARD_POS = pos_map.get("board_offset")
    HAND_POS = pos_map.get("hand_offset")
    STRENGTH_POS = pos_map.get("strength_offset")
    ADVICE_POS = pos_map.get("advice_offset")
    MAIN_POS = pos_map.get("main_window_pos")
    VIVAS_POS = pos_map.get("vivas_window_pos")

    if config.has_section("WebConfig"):
        base_url = config.get("WebConfig", "base_url", fallback=DEFAULT_BASE_URL)
        BASE_URL = base_url


def find_dual_anchors(img_full, profile_name, click_x, click_y):
    """Encontra as duas ancoras de template na imagem para calibracao."""
    prof = LOADED_PROFILES.get(profile_name)
    if prof is None:
        return None
    if not prof.get("anchor_template_2"):
        return None

    SEARCH_SIZE = 800
    roi1_l = max(0, click_x - 400)
    roi1_t = max(0, click_y - 400)
    roi1_img = img_full.crop((roi1_l, roi1_t, roi1_l + SEARCH_SIZE, roi1_t + SEARCH_SIZE))
    res1 = find_table_anchor(roi1_img, profile_name)
    if res1 is None:
        return None

    a1_local_x = res1.get("anc1", {}).get("x", 0)
    a1_local_y = res1.get("anc1", {}).get("y", 0)
    scale_approx = res1.get("scale", 1.0)
    a1_w = int(prof.get("anchor_std_cx", 0) * 2)
    a1_h = int(prof.get("anchor_std_cy", 0) * 2)
    c1_x = roi1_l + a1_local_x
    c1_y = roi1_t + a1_local_y

    dx_std = prof.get("anchor_std_cx_2", 0) - prof.get("anchor_std_cx", 0)
    dy_std = prof.get("anchor_std_cy_2", 0) - prof.get("anchor_std_cy", 0)
    img_w, img_h = img_full.size

    roi2_l = max(0, int(c1_x + dx_std * scale_approx) - 50)
    roi2_r = min(img_w, roi2_l + 100)
    roi2_t = max(0, int(c1_y + dy_std * scale_approx) - 50)
    roi2_b = min(img_h, roi2_t + 100)
    roi2_img = img_full.crop((roi2_l, roi2_t, roi2_r, roi2_b))

    anchor2_tpl = get_image_from_cache(prof.get("anchor_template_2"))
    if anchor2_tpl is None:
        return None

    img_gray = cv2.cvtColor(np.array(roi2_img), cv2.COLOR_RGB2GRAY)
    t_h, t_w = anchor2_tpl.shape
    found2 = None
    for s in np.linspace(0.85, 1.15, 12):
        nw = int(t_w * s)
        nh = int(t_h * s)
        res = cv2.matchTemplate(img_gray, cv2.resize(anchor2_tpl, (nw, nh)), cv2.TM_CCOEFF_NORMED)
        _, mv, _, ml = cv2.minMaxLoc(res)
        if found2 is None or mv > found2[0]:
            found2 = (mv, ml, s, nw, nh)

    if found2 is None or found2[0] < 0.6:
        return None

    mv, ml, s, nw, nh = found2
    a2_local_x = ml[0] + nw // 2
    a2_local_y = ml[1] + nh // 2
    a2_w = nw
    a2_h = nh
    c2_x = roi2_l + a2_local_x
    c2_y = roi2_t + a2_local_y

    scale_x = abs(c2_x - c1_x) / max(abs(dx_std), 1)
    scale_y = abs(c2_y - c1_y) / max(abs(dy_std), 1)
    avg_scale = (scale_x + scale_y) / 2

    return {
        "anc1": {"x": c1_x, "y": c1_y},
        "scale_x": scale_x,
        "scale_y": scale_y,
        "scale": avg_scale,
    }


def get_image_from_cache(filename):
    """Carrega imagem do cache ou do disco."""
    if filename is None:
        return None
    if filename in IMG_CACHE:
        return IMG_CACHE[filename]
    for d in (EXTERNAL_TEMPLATE_DIR, INTERNAL_TEMPLATE_DIR, get_base_path()):
        p = os.path.join(d, filename)
        if os.path.exists(p):
            img = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                IMG_CACHE[filename] = img
                return img
    return None


def load_templates():
    """Carrega todos os templates de carta do disco."""
    global TEMPLATES
    TEMPLATES = {}
    for d in (INTERNAL_TEMPLATE_DIR, EXTERNAL_TEMPLATE_DIR):
        if not os.path.exists(d):
            continue
        for f in os.listdir(d):
            if not f.endswith(".png"):
                continue
            rank = os.path.splitext(f)[0]
            if rank.startswith("template_"):
                rank = rank.split("_", 1)[1].upper()
            img = cv2.imread(os.path.join(d, f), cv2.IMREAD_GRAYSCALE)
            if img is not None:
                if rank not in TEMPLATES:
                    TEMPLATES[rank] = []
                TEMPLATES[rank].append(img)


def find_table_anchor(pil_img, profile_name):
    """Encontra a ancora principal da mesa na imagem PIL."""
    target = ANCHOR_TEMPLATE_FILENAME
    prof = LOADED_PROFILES.get(profile_name)
    if prof and prof.get("anchor_template"):
        target = prof["anchor_template"]
    anchor_img = get_image_from_cache(target)
    if anchor_img is None:
        return None
    img_gray = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2GRAY)
    t_h, t_w = anchor_img.shape
    found = None
    for s in np.linspace(0.5, 1.5, 25):
        nw = int(t_w * s)
        nh = int(t_h * s)
        if nw < 1 or nh < 1:
            continue
        res = cv2.matchTemplate(img_gray, cv2.resize(anchor_img, (nw, nh)), cv2.TM_CCOEFF_NORMED)
        _, mv, _, ml = cv2.minMaxLoc(res)
        if found is None or mv > found[0]:
            found = (mv, ml, s, nw, nh)
    if found is None or found[0] < 0.6:
        return None
    mv, ml, s, nw, nh = found
    cx = ml[0] + nw // 2
    cy = ml[1] + nh // 2
    return {"anc1": {"x": cx, "y": cy}, "scale": s, "scale_x": s, "scale_y": s}


def get_projected_box(orig, anc_data, profile_name):
    """Projeta coordenadas baseadas no Centro da Ancora 1 e Escalas Hibridas."""
    prof = LOADED_PROFILES.get(profile_name, LOADED_PROFILES.get(DEFAULT_PROFILE_NAME))
    if not isinstance(anc_data, dict):
        return orig
    std_cx = prof.get("anchor_std_cx", 0) if prof else 0
    std_cy = prof.get("anchor_std_cy", 0) if prof else 0
    anc1 = anc_data.get("anc1", {})
    c1_x = anc1.get("x", 0) if isinstance(anc1, dict) else 0
    c1_y = anc1.get("y", 0) if isinstance(anc1, dict) else 0
    sx = anc_data.get("scale_x", anc_data.get("scale", 1.0))
    sy = anc_data.get("scale_y", anc_data.get("scale", 1.0))
    vx = orig.get("x", 0) - prof.get("anchor_std_x", 0) if prof else orig.get("x", 0)
    vy = orig.get("y", 0) - prof.get("anchor_std_y", 0) if prof else orig.get("y", 0)
    fx = int(c1_x + (vx) * sx)
    fy = int(c1_y + (vy) * sy)
    fw = int(orig.get("w", 0) * sx)
    fh = int(orig.get("h", 0) * sy)
    return {"x": fx, "y": fy, "w": fw, "h": fh}


def _preprocess_card_image(pil_img):
    """Converte imagem de carta para binario para matching."""
    img_np = np.array(pil_img.convert("L"))
    _, thresh = cv2.threshold(img_np, 190, 255, cv2.THRESH_BINARY)
    return Image.fromarray(thresh, "RGB") if len(thresh.shape) == 3 else Image.fromarray(thresh)


def _remove_yellow_border(img):
    """Remove borda amarela (highlight de carta selecionada) da imagem."""
    img = img.convert("RGB")
    pix = img.load()
    w, h = img.size
    for x in range(w):
        for y in range(h):
            r, g, b = pix[x, y]
            if r > 60 and g > 150 and b < 60:
                pix[x, y] = (255, 255, 255)
    return img


def _is_empty_slot(img):
    """Verifica se o slot de carta esta vazio (branco/claro)."""
    if isinstance(img, np.ndarray):
        if img.size == 0:
            return True
    gray = img.convert("L") if not isinstance(img, np.ndarray) else img
    w, h = gray.size if hasattr(gray, "size") else (gray.shape[1], gray.shape[0])
    total_pixels = w * h
    if total_pixels == 0:
        return False
    pixel_sum = np.sum(np.array(gray))
    if pixel_sum / total_pixels > 200:
        if np.sum(np.array(gray) > 200) / total_pixels > 0.15:
            stat = ImageStat.Stat(gray)
            if stat.stddev[0] < 12.0:
                return True
    return False


def _rank_from_template(img):
    """Determina o rank da carta por template matching."""
    if not TEMPLATES:
        return "?"
    if isinstance(img, np.ndarray):
        gray = img
    else:
        gray = np.array(img.convert("L"))
    _, crop_np = cv2.threshold(np.array(Image.fromarray(gray).convert("L")), 150, 255, cv2.THRESH_BINARY)
    best_s = -1
    best_r = "?"
    for rank, t_list in TEMPLATES.items():
        for t_img in t_list:
            t_h, t_w = t_img.shape
            if t_h == 0 or t_w == 0:
                continue
            try:
                resized = cv2.resize(crop_np, (t_w, t_h))
                res = cv2.matchTemplate(resized, t_img, cv2.TM_CCOEFF_NORMED)
                _, mv, _, _ = cv2.minMaxLoc(res)
                if mv > best_s:
                    best_s = mv
                    best_r = rank
            except Exception:
                continue
    if best_s < 0.65:
        return "?"
    return best_r


def _average_rgb_nonwhite(img):
    """Retorna cor media dos pixels nao-brancos (para deteccao de naipe)."""
    w, h = img.size
    left = int(w * 0.15)
    right = int(w * 0.85)
    top = int(h * 0.15)
    bottom = int(h * 0.85)
    data = list(img.crop((left, top, right, bottom)).convert("RGB").getdata())
    total = (0, 0, 0)
    count = 0
    for t in data:
        r, g, b = t[0], t[1], t[2]
        if r < 240 or g < 240 or b < 240:
            total = (total[0] + r, total[1] + g, total[2] + b)
            count += 1
    if count == 0:
        return (255, 255, 255)
    return tuple(int(v / count) for v in total)


def _map_color_to_suit(r, g, b):
    """Mapeia cor RGB para naipe de carta."""
    dr = max(0, r - max(g, b))
    dg = max(0, g - max(r, b))
    db = max(0, b - max(r, g))
    if dr > 40:
        return "h"
    if dg > 25:
        return "c"
    if db > 25:
        return "d"
    return "s"


def read_cards(img, coords_key, profile_name, anc_data):
    """Le cartas da imagem dado o mapa de coordenadas e ancora."""
    prof = LOADED_PROFILES.get(profile_name)
    if prof is None:
        return []
    results = []
    coords = prof.get(coords_key, [])
    for coord in coords:
        box = get_projected_box(coord, anc_data, profile_name)
        try:
            crop = img.crop((box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"]))
            r, g, b = _average_rgb_nonwhite(crop)
            suit = _map_color_to_suit(r, g, b)
            ocr_crop = _preprocess_card_image(crop)
            ocr_crop = _remove_yellow_border(ocr_crop)
            try:
                is_empty = _is_empty_slot(ocr_crop)
            except Exception as e:
                print(f"[CARD_READER] Error in _is_empty_slot: {e} | Type: {type(ocr_crop)}")
                is_empty = False
            if is_empty:
                rank = ""
                suit = ""
            else:
                rank = _rank_from_template(ocr_crop)
            results.append({
                "card_str": f"{rank}{suit}" if rank else "",
                "rank": rank,
                "suit": suit,
                "image": crop,
            })
        except Exception as e:
            results.append({"card_str": "", "rank": "", "suit": "", "image": None})
    return results


def read_hand_from_client_area(img, profile_name, known_anchor):
    return read_cards(img, "hand_coords", profile_name, known_anchor)


def read_board_from_client_area(img, profile_name, known_anchor):
    return read_cards(img, "board_coords", profile_name, known_anchor)


def check_cards_presence(img, coords_key, profile_name, anc_data):
    """Retorna lista de booleans indicando presenca de cada carta."""
    prof = LOADED_PROFILES.get(profile_name)
    if prof is None:
        return []
    results = []
    coords = prof.get(coords_key, [])
    for coord in coords:
        box = get_projected_box(coord, anc_data, profile_name)
        crop = img.crop((box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"]))
        ocr_crop = _preprocess_card_image(crop)
        ocr_crop = _remove_yellow_border(ocr_crop)
        is_empty = _is_empty_slot(ocr_crop)
        results.append(0 if is_empty else 1)
    return results


def check_board_state(img, profile_name, known_anchor):
    return check_cards_presence(img, "board_coords", profile_name, known_anchor)


def check_hand_state(img, profile_name, known_anchor):
    return check_cards_presence(img, "hand_coords", profile_name, known_anchor)


def _get_expanded_state(img, coords, anchor, profile_name):
    """
    Analisa uma regiao de carta expandindo 2x na largura para deteccao robusta.
    Retorna: "ACTIVE", "FOLD", ou "EMPTY".
    """
    box_orig = get_projected_box(coords, anchor, profile_name)
    x1 = box_orig["x"]
    y1 = box_orig["y"]
    x2 = x1 + box_orig["w"]
    y2 = y1 + box_orig["h"]
    w = x2 - x1
    expansion = w
    exp_x1 = max(0, x1 - expansion)
    exp_x2 = min(img.size[0], x2 + expansion)
    crop_exp = img.crop((exp_x1, y1, exp_x2, y2))
    gray = np.array(crop_exp.convert("L"))
    white_mask = gray > 160
    gray_mask = gray > 50
    total_pixels = gray.size
    if total_pixels == 0:
        return "EMPTY"
    white_ratio = np.sum(white_mask) / total_pixels
    mass_ratio = np.sum(gray_mask) / total_pixels
    if white_ratio > 0.15:
        return "ACTIVE"
    if mass_ratio > 0.15:
        return "FOLD"
    return "EMPTY"


def detectar_estado_6a_carta(img, profile_name, known_anchor):
    """Detecta o estado da 6a carta da mao (ACTIVE/FOLD/EMPTY)."""
    prof = LOADED_PROFILES.get(profile_name, LOADED_PROFILES.get(DEFAULT_PROFILE_NAME))
    if not prof:
        return "EMPTY"
    hand_coords = prof.get("hand_coords", [])
    if len(hand_coords) < 6:
        return "EMPTY"
    return _get_expanded_state(img, hand_coords[5], known_anchor, profile_name)


def check_board_cleared_with_expansion(img, profile_name, known_anchor):
    """
    Verifica se o bordo esta limpo checando os slots criticos (3, 4, 5) com expansao.
    Retorna True se TODOS os slots criticos NAO tiverem pixels brancos (ACTIVE).
    Ignora 'FOLD' (cinza) pois pode ser sujeira ou background.
    """
    prof = LOADED_PROFILES.get(profile_name, LOADED_PROFILES.get(DEFAULT_PROFILE_NAME))
    if not prof:
        return True
    board_coords = prof.get("board_coords", [])
    critical_indices = (2, 3, 4)
    for idx in critical_indices:
        if idx >= len(board_coords):
            continue
        state = _get_expanded_state(img, board_coords[idx], known_anchor, profile_name)
        if state == "ACTIVE":
            return False
    return True


def get_opponents_states(img, profile_name, known_anchor):
    """Retorna lista de booleans indicando se cada oponente esta ativo."""
    prof = LOADED_PROFILES.get(profile_name)
    if not prof:
        return []
    states = []
    for i, coords in enumerate(prof.get("opp_coords", [])):
        box = get_projected_box(coords, known_anchor, profile_name)
        data = np.array(img.crop((box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"])))
        if data.size == 0:
            states.append(False)
            continue
        pixels_claros = np.sum(data > 100)
        ativo = bool(pixels_claros > (data.size // 3) * 1)
        states.append(int(ativo))
    return states


def save_window_positions(main_pos, board_offset, hand_offset, strength_offset, advice_offset, vivas_pos):
    """Salva posicoes das janelas no config.ini."""
    config = configparser.ConfigParser()
    config.read(CONFIG_PATH, encoding="utf-8")

    def fmt(t):
        if t is None:
            return "0,0"
        return f"{t[0]},{t[1]}"

    sec_win = "GlobalPositions"
    if not config.has_section(sec_win):
        config.add_section(sec_win)
    config.set(sec_win, "window_positions_saved", "1")
    config.set(sec_win, "main_window_pos", str(main_pos) if main_pos else "0,0")
    config.set(sec_win, "vivas_window_pos", str(vivas_pos) if vivas_pos else "0,0")

    sec_ov = "Overlays"
    if not config.has_section(sec_ov):
        config.add_section(sec_ov)
    config.set(sec_ov, "board_offset", fmt(board_offset))
    config.set(sec_ov, "hand_offset", fmt(hand_offset))
    config.set(sec_ov, "strength_offset", fmt(strength_offset))
    config.set(sec_ov, "advice_offset", fmt(advice_offset))

    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        config.write(f)


def save_template(pil_img, rank_str):
    """
    Salva a imagem fornecida como um novo template para o rank especificado.
    """
    if not os.path.exists(EXTERNAL_TEMPLATE_DIR):
        try:
            os.makedirs(EXTERNAL_TEMPLATE_DIR)
        except OSError as e:
            print(f"[CARD_READER] Erro ao criar diretorio de templates: {e}")
            return False
    try:
        filename = f"{int(time.time())}_{rank_str}.png"
        filepath = os.path.join(EXTERNAL_TEMPLATE_DIR, filename)
        to_save = pil_img.convert("L")
        to_save.save(filepath)
        print(f"[CARD_READER] Novo template salvo: {filepath}")
        load_templates()
        return True
    except Exception as e:
        print(f"[CARD_READER] Erro ao salvar template: {e}")
        return False


# --- Initialize on import ---
load_config_values()
load_templates()
