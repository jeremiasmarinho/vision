"""
hud_logic.py - Core HUD monitoring logic for PLO6.
Reconstructed from Python 3.11 bytecode.
"""
import threading
import time
import os
import datetime
from PIL import Image
import utils_windows
import card_reader
import equity_threading

MONITOR_INTERVAL_MS = 400
STREET_READ_DELAY_SEC = 1.0
CARD_READ_DELAY_SEC = 1.0


def _log(msg):
    t = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[HUD_LOGIC] [{t}] {msg}")


def _get_virtual_window_rect(anchor_data, profile_name):
    """Calcula o retangulo virtual da janela baseado na ancora e escala."""
    prof = card_reader.LOADED_PROFILES.get(profile_name, card_reader.LOADED_PROFILES.get(card_reader.DEFAULT_PROFILE_NAME))
    if not isinstance(anchor_data, dict):
        return None
    anchor_x = anchor_data.get("anc1", {}).get("x", 0) if isinstance(anchor_data.get("anc1"), dict) else 0
    anchor_y = anchor_data.get("anc1", {}).get("y", 0) if isinstance(anchor_data.get("anc1"), dict) else 0
    sx = anchor_data.get("scale_x", anchor_data.get("scale", 1.0))
    sy = anchor_data.get("scale_y", anchor_data.get("scale", 1.0))
    ref_std_x = prof.get("anchor_std_x", 0) if prof else 0
    ref_std_y = prof.get("anchor_std_y", 0) if prof else 0
    scale = anchor_data.get("scale", 1.0)
    bbox = prof.get("bbox_std", {}) if prof else {}
    virtual_left = int(anchor_x - ref_std_x * sx)
    virtual_top = int(anchor_y - ref_std_y * sy)
    virtual_w = int((bbox.get("x_max", 367) - bbox.get("x_min", 0)) * sx)
    virtual_h = int((bbox.get("y_max", 700) - bbox.get("y_min", 0)) * sy)
    return {"top": virtual_top, "left": virtual_left, "width": virtual_w, "height": virtual_h}


def _get_relative_anchor(global_anchor_data, virtual_rect):
    """Converte ancora global para relativa ao rect virtual."""
    if not isinstance(global_anchor_data, dict):
        return None
    rel_data = global_anchor_data.copy()
    gx = global_anchor_data.get("anc1", {}).get("x", 0) if isinstance(global_anchor_data.get("anc1"), dict) else 0
    gy = global_anchor_data.get("anc1", {}).get("y", 0) if isinstance(global_anchor_data.get("anc1"), dict) else 0
    anchor_x = gx - virtual_rect.get("left", 0)
    anchor_y = gy - virtual_rect.get("top", 0)
    scale = global_anchor_data.get("scale", 1.0)
    rel_x = anchor_x
    rel_y = anchor_y
    if isinstance(rel_data.get("anc1"), dict):
        rel_data["anc1"] = dict(rel_data["anc1"])
        rel_data["anc1"]["x"] = rel_x
        rel_data["anc1"]["y"] = rel_y
    return rel_data


def _is_betting_slider_open(img, profile_name):
    """Detecta se o slider de aposta esta aberto na imagem."""
    prof = card_reader.LOADED_PROFILES.get(profile_name)
    if prof is None:
        return False
    bbox = prof.get("bbox_std", {})
    hand_cards = prof.get("hand_coords", [])
    if len(hand_cards) < 6:
        return False
    c6 = hand_cards[5]
    target_x = c6.get("x", 0)
    target_y = c6.get("y", 0)
    target_w = c6.get("w", 0)
    target_h = c6.get("h", 0)
    width, height = img.size
    std_w = bbox.get("x_max", 0) - bbox.get("x_min", 0)
    std_h = bbox.get("y_max", 0) - bbox.get("y_min", 0)
    if std_w <= 0 or std_h <= 0:
        return False
    sx = width / std_w
    sy = height / std_h
    img_x = int(target_x * sx)
    img_y = int(target_y * sy)
    img_w = int(target_w * sx)
    img_h = int(target_h * sy)
    crop = img.crop((img_x, img_y, img_x + img_w, img_y + img_h))
    gray_crop = crop.convert("L")
    pixels = list(gray_crop.getdata())
    dark_pixel_count = sum(1 for p in pixels if p < 50)
    return dark_pixel_count > len(pixels) * 0.7


def _read_all_local_hands(app):
    """Le todas as maos locais de todas as mesas gerenciadas."""
    all_hands_list = []
    for table_id, data in app.managed_tables.items():
        hand_list = data.get("current_hand", [])
        if len(hand_list) < 6:
            continue
        prof = data.get("profile")
        anchor_data = data.get("anchor")
        if not anchor_data:
            continue
        rect = _get_virtual_window_rect(anchor_data, prof)
        if rect is None:
            continue
        rel_anchor = _get_relative_anchor(anchor_data, rect)
        time.sleep(0.1)
        try:
            img_pil = utils_windows.capture_to_pil(rect, app.capture_lock)
            hand_results = card_reader.read_hand_from_client_area(
                img_pil, profile_name=prof, known_anchor=rel_anchor
            )
            res = sorted(hand_results, key=lambda x: x.get("card_str", ""))
            if res:
                all_hands_list.append({"profile_name": prof, "known_anchor": rel_anchor, "card_str": res})
                app.after(0, app.managed_tables[table_id]["hand_overlay"].update_cards, res)
        except Exception as e:
            print(f"Erro leitura mesa {table_id}: {e}")
    return all_hands_list


def _get_fast_opponent_count(img_pil, profile_name, rel_anchor):
    """Retorna contagem rapida de oponentes ativos."""
    states = card_reader.get_opponents_states(
        img_pil, profile_name=profile_name, known_anchor=rel_anchor
    )
    return sum(states[:5])


def _is_any_table_playing(app, primary_id):
    """Verifica se alguma mesa esta com mao ativa."""
    for tid, data in app.managed_tables.items():
        prof = data.get("profile")
        anchor = data.get("anchor")
        if not anchor:
            continue
        rect = _get_virtual_window_rect(anchor, prof)
        if rect is None:
            continue
        rel_anchor = _get_relative_anchor(anchor, rect)
        img = utils_windows.capture_to_pil(rect, app.capture_lock)
        hand_state = card_reader.check_hand_state(
            img, profile_name=prof, known_anchor=rel_anchor
        )
        if sum(hand_state[:3]) > 0:
            return True
    return False


def verificar_fim_de_mao_plo6(card_count, h1_state_str):
    """Retorna True se nao houver bordo e a 6a carta estiver ausente."""
    return card_count == 0 and h1_state_str == "EMPTY"


def monitor_loop(app):
    """Loop principal de monitoramento do HUD."""
    if not app.is_monitoring:
        app.update_status("Nenhuma mesa.", "red")
        app.toggle_monitoring()
        return

    primary_id = list(app.managed_tables.keys())[0] if app.managed_tables else None
    if primary_id is None:
        app._after_id = app.after(MONITOR_INTERVAL_MS, monitor_loop, app)
        return

    primary_data = app.managed_tables[primary_id]
    prof_name = primary_data.get("profile")
    anchor_data = primary_data.get("anchor")

    if not anchor_data:
        app._after_id = app.after(MONITOR_INTERVAL_MS, monitor_loop, app)
        return

    rect = _get_virtual_window_rect(anchor_data, prof_name)
    if rect is None:
        app._after_id = app.after(MONITOR_INTERVAL_MS, monitor_loop, app)
        return

    rel_anchor = _get_relative_anchor(anchor_data, rect)

    try:
        full_img = utils_windows.capture_to_pil(rect, app.capture_lock)

        # Check for betting slider - if open, hold state
        is_betting = _is_betting_slider_open(full_img, prof_name)
        if is_betting:
            _log("[BETTING SLIDER DETECTADO] Mantendo estado anterior")
            app._after_id = app.after(MONITOR_INTERVAL_MS, monitor_loop, app)
            return

        # Read board state
        board_status = card_reader.check_board_state(
            full_img, profile_name=prof_name, known_anchor=rel_anchor
        )
        card_count = sum(board_status)

        # Read hero hand state
        h1_state_str = card_reader.detectar_estado_6a_carta(
            full_img, profile_name=prof_name, known_anchor=rel_anchor
        )
        is_board_cleared = card_reader.check_board_cleared_with_expansion(
            full_img, profile_name=prof_name, known_anchor=rel_anchor
        )

        # Count opponents
        current_opp_count = _get_fast_opponent_count(full_img, prof_name, rel_anchor)

        # Hero 1 active state
        is_h1_active = (h1_state_str == "ACTIVE")

        # Debug state tracking
        current_debug_state = f"H1: {h1_state_str} | BoardCards: {card_count} | BoardClean: {is_board_cleared} | Opponents: {current_opp_count} | AppState: {getattr(app, 'current_hand_state', 'IDLE')}"
        last_debug = getattr(app, "last_debug_state", "")

        if current_debug_state != last_debug:
            _log(f"[DEBUG STATE] {current_debug_state}")
            app.last_debug_state = current_debug_state

        # Check all hands for state changes
        all_hands = _read_all_local_hands(app)

        # Detect end of hand
        for tid, data in app.managed_tables.items():
            backup = data.get("last_hero_states", {})
            current_state = data.get("hero1_active_state", "IDLE")
            t_prof = data.get("profile")
            t_anchor = data.get("anchor")
            if not t_anchor:
                continue
            t_rect = _get_virtual_window_rect(t_anchor, t_prof)
            if t_rect is None:
                continue
            rel_anchor_local = _get_relative_anchor(t_anchor, t_rect)
            status_img = utils_windows.capture_to_pil(t_rect, app.capture_lock)
            is_betting_secondary = _is_betting_slider_open(status_img, t_prof)
            state_str = card_reader.detectar_estado_6a_carta(
                status_img, profile_name=t_prof, known_anchor=rel_anchor_local
            )
            last_state = data.get("hero1_active_state", "IDLE")

            # State machine
            street_map = {
                "WAITING_FOR_FLOP": ("WAITING_FOR_TURN", "FLOP"),
                "WAITING_FOR_TURN": ("WAITING_FOR_RIVER", "TURN"),
                "WAITING_FOR_RIVER": ("HAND_COMPLETE", "RIVER"),
            }
            next_state = None
            street_name = None
            expected_prev = None

            for prev_st, (next_st, sname) in street_map.items():
                if last_state == prev_st:
                    next_state = next_st
                    street_name = sname
                    expected_prev = prev_st
                    break

            # Check if hand ended
            if verificar_fim_de_mao_plo6(card_count, state_str) and last_state not in ("IDLE", "EMPTY"):
                _log(f"FIM DE MAO (Gatilho: H1 {state_str} + Board Clean) - Resetando HUD")
                app.after(0, app.managed_tables[tid]["hand_overlay"].update_cards, [{"rank": "", "suit": ""}] * 6)
                app.after(0, app.managed_tables[tid]["strength_overlay"].update_text, "-/-", "#f0f0f0", "gray")
                app.after(0, app.managed_tables[tid]["advice_overlay"].update_tip, "...", "gray", -1)
                data["current_hand"] = []
                data["hero1_active_state"] = "IDLE"
                data["hand_is_frozen"] = False

            # Detect new hand
            elif state_str == "ACTIVE" and last_state in ("IDLE", "EMPTY"):
                _log(f"NOVA MAO DETECTADA (Gatilho Mestre: H1 ACTIVE) - Aguardando animacoes...")
                data["hero1_active_state"] = "WAITING_FOR_FLOP"
                data["last_hero_states"] = {}

            # State transitions
            elif next_state and state_str in ("WAITING_FOR_TURN", "WAITING_FOR_RIVER", "HAND_COMPLETE"):
                _log(f"Mesa {tid} mudou estado: {last_state} -> {next_state}")
                data["hero1_active_state"] = next_state
                if street_name in ("FLOP", "TURN", "RIVER"):
                    app.after(0, read_full_board, app)

        opp_changed = current_opp_count != getattr(app, "last_known_opponents", -1)
        h1_state_changed = h1_state_str != getattr(app, "last_debug_state", "")
        any_hero_state_changed = False
        if opp_changed or any_hero_state_changed:
            app.last_known_opponents = current_opp_count
            if not getattr(app, "stop_preflop_polling", False):
                app.after(0, _trigger_recalc_on_fold, app, card_count, [])

    except Exception as e:
        _log(f"Erro monitor_loop: {e}")

    app._after_id = app.after(MONITOR_INTERVAL_MS, monitor_loop, app)


def read_full_board(app):
    """Inicia thread para leitura completa do bordo."""
    t = threading.Thread(target=_read_board_thread, args=(app,), daemon=True)
    t.start()


def _trigger_recalc_on_fold(app, board_card_count, known_board_cards):
    """Dispara recalculo quando ha fold ou mudanca de estado."""
    primary_id = list(app.managed_tables.keys())[0] if app.managed_tables else None
    if primary_id is None:
        return

    primary_data = app.managed_tables[primary_id]
    prof_name = primary_data.get("profile")
    anchor_data = primary_data.get("anchor")
    range_perfil = getattr(app, "range_var", None)
    range_perfil = range_perfil.get("Whale 60%+") if hasattr(range_perfil, "get") else range_perfil

    if not anchor_data:
        return

    rect = _get_virtual_window_rect(anchor_data, prof_name)
    if rect is None:
        return

    rel_anchor = _get_relative_anchor(anchor_data, rect)

    # Collect active hands
    active_hands = []
    active_ids = []
    dead_cards = []
    hero_active_count = 0

    for table_id, data in app.managed_tables.items():
        is_active = data.get("hero1_active_state") == "ACTIVE"
        t_prof = data.get("profile")
        t_anchor = data.get("anchor")
        if not t_anchor:
            continue
        t_rect = _get_virtual_window_rect(t_anchor, t_prof)
        if t_rect is None:
            continue
        rel_anchor_local = _get_relative_anchor(t_anchor, t_rect)
        status_img = utils_windows.capture_to_pil(t_rect, app.capture_lock)
        state = card_reader.detectar_estado_6a_carta(
            status_img, profile_name=t_prof, known_anchor=rel_anchor_local
        )
        if is_active:
            board_cards = card_reader.read_board_from_client_area(
                status_img, profile_name=t_prof, known_anchor=rel_anchor_local
            )
            street_char = "p" if board_card_count == 0 else ("f" if board_card_count == 3 else ("t" if board_card_count == 4 else "r"))
            img_pil = utils_windows.capture_to_pil(t_rect, app.capture_lock)
            res = card_reader.read_hand_from_client_area(
                img_pil, profile_name=t_prof, known_anchor=rel_anchor_local
            )
            if res:
                active_hands.append([r.get("card_str", "") for r in res])
                active_ids.append(table_id)
                dead_cards.extend([r.get("card_str", "") for r in res if r.get("card_str")])
                hero_active_count += 1
                s_map = {"p": "Preflop", "f": "Flop", "t": "Turn", "r": "River"}
                app.after(0, app.update_text, "strength_overlay", "FOLD", "gray")

    # Count live opponents
    raw_opponents = app.managed_tables[primary_id].get("last_known_opponents", getattr(app, "last_known_opponents", 5))
    forcar = getattr(app, "forcar_jogadores_var", None)
    total_forcado = int(forcar.get(0)) if hasattr(forcar, "get") else 0
    total_people = max(hero_active_count + (raw_opponents if raw_opponents > 0 else 1), 2)
    final_villains = total_people - hero_active_count
    todas_vistas = dead_cards
    cartas_forcadas = []
    if hasattr(app, "atualizar_vivas") and hasattr(app, "cartas_vivas_selecionadas"):
        app.atualizar_vivas(set(todas_vistas))
        cartas_forcadas = list(app.cartas_vivas_selecionadas)

    if active_hands and board_card_count >= 0:
        known_board = [c.get("card_str", "") for c in known_board_cards]
        _log(f"Disparando calculo: {active_hands} | Board: {known_board} | Range: {range_perfil} | Cartas Forcadas: {cartas_forcadas}")
        equity_threading._start_equity_calc_thread(
            app, active_hands, active_ids,
            final_villains,
            "f" if board_card_count == 3 else ("t" if board_card_count == 4 else ("r" if board_card_count == 5 else "p")),
            known_board,
            todas_vistas,
            range_perfil=range_perfil,
            cartas_forcadas=cartas_forcadas
        )


def _read_board_thread(app):
    """Thread de leitura do bordo apos mudanca de street."""
    primary_id = list(app.managed_tables.keys())[0] if app.managed_tables else None
    if primary_id is None:
        return

    primary_data = app.managed_tables[primary_id]
    prof_name = primary_data.get("profile")
    anchor_data = primary_data.get("anchor")

    if not anchor_data:
        return

    time.sleep(STREET_READ_DELAY_SEC)
    rect = _get_virtual_window_rect(anchor_data, prof_name)
    if rect is None:
        return

    rel_anchor = _get_relative_anchor(anchor_data, rect)

    try:
        img_pil = utils_windows.capture_to_pil(rect, app.capture_lock)
        if _is_betting_slider_open(img_pil, prof_name):
            _log("Thread de bordo detectou aposta. Abortando leitura visual.")
            return

        res = card_reader.read_board_from_client_area(
            img_pil, profile_name=prof_name, known_anchor=rel_anchor
        )
        r = [c for c in res if c.get("card_str")]
        board_str_list = [c.get("card_str", "") for c in r]
        app.after(0, app.managed_tables[primary_id]["board_overlay"].update_cards, r)
        _log(f"Board lido na thread: {board_str_list}")

        opp_count = _get_fast_opponent_count(img_pil, prof_name, rel_anchor)
        app.managed_tables[primary_id]["last_known_opponents"] = opp_count
        _trigger_recalc_on_fold(app, len(board_str_list), r)
    except Exception as e:
        print(f"Erro board: {e}")
