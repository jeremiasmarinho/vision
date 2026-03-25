"""
equity_threading.py - PLO6 equity calculation threading module.
Adaptado do bytecode original para usar equity_calc.py interno.
"""
import threading
import time
import queue
import traceback
import datetime
from itertools import combinations

from equity_calc import calculate_equity
import advice_engine

DEFAULT_SIMULACOES = 1000

ABREV_MAP = {
    "High Card": "Alta",
    "Pair": "Par",
    "Two Pair": "2Pares",
    "Three of a Kind": "Trinca",
    "Straight": "Seq",
    "Flush": "Flush",
    "Full House": "Full",
    "Four of a Kind": "Quadra",
    "Straight Flush": "StFl",
    "Royal Flush": "Royal",
}

_CLASS_ORDER = [
    "High Card", "Pair", "Two Pair", "Three of a Kind", "Straight",
    "Flush", "Full House", "Four of a Kind", "Straight Flush", "Royal Flush",
]

_RANK_STR  = "23456789TJQKA"
_RANK_IDX  = {r: i for i, r in enumerate(_RANK_STR)}


def _log(msg):
    t = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[EQUITY_THREAD] [{t}] {msg}")


def _traduzir_e_abreviar_perdas(perdas_str):
    if not perdas_str:
        return "N/A"
    order = ("Pair","Two Pair","Three of a Kind","Straight","Flush","Full House","Four of a Kind","Straight Flush")
    found = []
    perdas_lower = perdas_str.lower()
    for eng in order:
        if eng.lower() in perdas_lower:
            found.append(ABREV_MAP.get(eng, eng))
    return "/".join(found) if found else ""


def _analisar_flush_draw(hero_hand, board):
    """Analisa se o hero tem flush draw e sua qualidade."""
    if not board:
        return (False, "", False, None)
    hero_suits  = [c[-1] for c in hero_hand]
    board_suits = [c[-1] for c in board]
    target_suit = None
    for s in "shdc":
        if hero_suits.count(s) >= 2 and (hero_suits.count(s) + board_suits.count(s)) >= 4:
            target_suit = s
            break
    if target_suit is None:
        return (False, "", False, None)
    hero_flush_cards = [c for c in hero_hand if c[-1] == target_suit]
    max_val, max_char = -1, ""
    for c in hero_flush_cards:
        r = c[0]
        v = _RANK_IDX.get(r, -1)
        if v > max_val:
            max_val, max_char = v, r
    is_nut  = max_char == "A"
    rank_str_map = {"A": "Nut", "K": "Rei", "Q": "Dama", "J": "Medio", "T": "Medio"}
    rank_str = rank_str_map.get(max_char, "Baixo")
    return (True, rank_str, is_nut, target_suit)


def _classify_5card(cards: list[str]) -> str:
    """Classifica 5 cartas numa mão (PLO: 2 da mão + 3 do board)."""
    ranks  = sorted([_RANK_IDX.get(c[0], 0) for c in cards], reverse=True)
    suits  = [c[-1] for c in cards]
    r_cnt: dict[int, int] = {}
    for r in ranks:
        r_cnt[r] = r_cnt.get(r, 0) + 1
    counts = sorted(r_cnt.values(), reverse=True)

    is_flush    = len(set(suits)) == 1
    sorted_uniq = sorted(r_cnt.keys())
    is_straight = len(r_cnt) == 5 and (sorted_uniq[-1] - sorted_uniq[0] == 4)
    if set(r_cnt.keys()) == {0, 1, 2, 3, 12}:   # A-2-3-4-5
        is_straight = True

    if is_flush and is_straight:
        return "Royal Flush" if max(r_cnt.keys()) == 12 else "Straight Flush"
    if counts[0] == 4:  return "Four of a Kind"
    if counts == [3, 2]: return "Full House"
    if is_flush:         return "Flush"
    if is_straight:      return "Straight"
    if counts[0] == 3:  return "Three of a Kind"
    if counts[:2] == [2, 2]: return "Two Pair"
    if counts[0] == 2:  return "Pair"
    return "High Card"


def _obter_nome_mao_atual(hero_hand: list[str], board: list[str]) -> str:
    """Retorna o nome da melhor mão do hero com o board (regra PLO: 2+3)."""
    if len(board) < 3:
        return "High Card"
    best_rank = 0
    best_cls  = "High Card"
    for h2 in combinations(hero_hand, 2):
        for b3 in combinations(board, 3):
            cls  = _classify_5card(list(h2) + list(b3))
            rank = _CLASS_ORDER.index(cls)
            if rank > best_rank:
                best_rank, best_cls = rank, cls
    return best_cls


def _descrever_mao_preflop(hero_hand: list[str]) -> str:
    """Descreve a mão preflop em texto curto."""
    ranks = [c[0] for c in hero_hand]
    suits = [c[-1] for c in hero_hand]
    r_cnt: dict[str, int] = {}
    for r in ranks:
        r_cnt[r] = r_cnt.get(r, 0) + 1
    s_cnt: dict[str, int] = {}
    for s in suits:
        s_cnt[s] = s_cnt.get(s, 0) + 1

    desc = []
    quads = [r for r, c in r_cnt.items() if c >= 4]
    trips = [r for r, c in r_cnt.items() if c >= 3]
    pairs = [r for r, c in r_cnt.items() if c >= 2]
    if quads:
        desc.append(f"Quadra {quads[0]}")
    elif trips:
        desc.append(f"Trinca {trips[0]}")
    elif pairs:
        for p in sorted(pairs, key=lambda x: _RANK_IDX.get(x, 0), reverse=True):
            desc.append(f"Par {p}")
    if any(c >= 4 for c in s_cnt.values()):
        desc.append("Quad-S")
    elif any(c >= 2 for c in s_cnt.values()):
        desc.append("Double-S")
    if not desc:
        desc.append("Cartas Altas" if any(r in "AKQ" for r in ranks) else "Mao Fraca")
    return ", ".join(desc)


def _build_advice_context(hero_hand, known_hands, board, street, mao_feita_eng,
                           perdas, equity, total_equity, fair_share, total_players):
    ctx = {
        "street": street, "hero_equity": int(equity),
        "total_hero_equity": int(total_equity),
        "fair_share": fair_share, "total_players": total_players,
        "hero_hand": hero_hand, "board": board,
    }
    board_ranks = [c[0] for c in board]
    r_cnt: dict[str, int] = {}
    for r in board_ranks:
        r_cnt[r] = r_cnt.get(r, 0) + 1
    ctx["is_paired_board"] = any(c >= 2 for c in r_cnt.values()) if len(board) >= 3 else False

    if street == "Preflop":
        ctx["mao_feita"]       = _descrever_mao_preflop(hero_hand)
        ctx["mao_feita_broad"] = "N/A"
    else:
        ctx["mao_feita"]       = ABREV_MAP.get(mao_feita_eng, mao_feita_eng)
        broad = ("Pair","Two Pair","Three","Straight","Flush","Full","Four")
        ctx["mao_feita_broad"] = mao_feita_eng if any(x in mao_feita_eng for x in broad) else "High Card"

    perdas_str = _traduzir_e_abreviar_perdas(perdas) if perdas else ""
    ctx["perde_para"] = perdas_str
    ctx["is_nuts"]    = int(equity) == 100
    ctx["empata"]     = perdas_str == "" and int(equity) < 100

    has_fd, fd_rank, is_nut_fd, target_suit = _analisar_flush_draw(hero_hand, board)
    ctx["has_flush_draw"]    = has_fd
    ctx["flush_draw_rank"]   = fd_rank
    ctx["is_nut_flush_draw"] = is_nut_fd

    cartas_parceiros = [c for hand in known_hands for c in hand]
    suits_p = [c[-1] for c in cartas_parceiros]
    s_cnt_p: dict[str, int] = {}
    for s in suits_p:
        s_cnt_p[s] = s_cnt_p.get(s, 0) + 1
    ctx["partner_dead_outs"] = s_cnt_p.get(target_suit, 0) if target_suit else 0
    ctx["is_quad_suited"]    = any(c >= 4 for c in s_cnt_p.values())
    ctx["is_multiway"]       = total_equity > 0
    return ctx


def _generate_hand_tip(hero_hand, known_hands, board, street, mf, pp,
                        equity, fair_share, total_equity, total_players):
    """Gera dica de jogo via AdviceEngine."""
    try:
        ctx = _build_advice_context(
            hero_hand, known_hands, board, street, mf, pp,
            int(equity), int(total_equity), fair_share, total_players
        )
        advice_engine.engine.reload_rules()
        msg, color = advice_engine.engine.get_advice(ctx)
        _log(f"Dica: '{msg}' [color={color}]")
        return (msg, color)
    except Exception as e:
        _log(f"Erro Engine: {e}")
        if int(equity) == 100: return ("NUTS! (100%)", "nuts")
        if int(equity) == 0:   return ("Check/Fold (0%)", "trash")
        return (f"{mf} ({equity}%)", "medium")


def _start_equity_calc_thread(app, maos, ids, n_opp, st, bd, dead,
                               range_perfil=None, cartas_forcadas=None):
    """Inicia thread de cálculo de equidade."""
    app.after(0, app.update_text, "strength_overlay", ".../...", "#E0E0E0", "black")
    app.after(0, app.update_tip,  "advice_overlay",   "...", 2)

    t = getattr(app, "calc_thread", None)
    if t is not None and t.is_alive():
        return

    n_sims = DEFAULT_SIMULACOES
    if hasattr(app, "sim_var"):
        try:
            v = int(app.sim_var.get())
            if 100 <= v <= 100_000:
                n_sims = v
        except Exception:
            pass

    _log(f"Iniciando: {len(maos)} mãos, Board={bd}, Street={st}, Sims={n_sims}")
    new_t = threading.Thread(
        target=_equity_calc_worker,
        args=(app, maos, ids, n_opp, st, bd, n_sims, dead),
        daemon=True
    )
    app.calc_thread = new_t
    new_t.start()


def _equity_calc_worker(app, maos, ids, n_opp, st, bd, n_sim, dead):
    """Worker thread — usa calculate_equity() interno."""
    t0 = time.time()
    try:
        if not maos:
            app.calc_queue.put({"success": False, "error": "Sem mãos"})
            return

        hero_hand = maos[0]
        dead_all  = list(dead or [])

        result = calculate_equity(
            hero_hand,
            bd,
            n_opponents    = max(1, n_opp),
            n_simulations  = n_sim,
            known_dead_cards = dead_all,
        )
        dt = time.time() - t0
        _log(f"Cálculo OK ({dt:.2f}s). Equity={result.get('equity_pct')}%")

        total_players = n_opp + len(maos)
        fair_share    = round(100.0 / total_players, 2) if total_players > 0 else 16.6
        equity        = result.get("equity_pct", 0)

        street_full = {"p": "Preflop", "f": "Flop", "t": "Turn", "r": "River",
                       "Preflop": "Preflop", "Flop": "Flop",
                       "Turn": "Turn", "River": "River"}.get(st, st)

        analise = {}
        for idx, mao in enumerate(maos):
            if len(bd) >= 3:
                mf  = _obter_nome_mao_atual(mao, bd)
                pp  = ""
            else:
                mf  = _descrever_mao_preflop(mao)
                pp  = ""
            analise[idx] = {"mao_feita": mf, "perde_para": pp}

        q = {
            "success":           True,
            "equidades":         [equity],
            "active_hwnds":      ids,
            "street":            street_full,
            "bordo":             bd,
            "maos_conhecidas":   maos,
            "total_players":     total_players,
            "fair_share":        fair_share,
            "analise_postflop":  analise,
            "wins":              result.get("wins", 0),
            "ties":              result.get("ties", 0),
            "total":             result.get("total", n_sim),
            "_obter_nome_mao_atual":   _obter_nome_mao_atual,
            "_descrever_mao_preflop":  _descrever_mao_preflop,
        }
        app.calc_queue.put(q)

    except Exception as e:
        traceback.print_exc()
        app.calc_queue.put({"success": False, "error": str(e)})


def process_calc_queue(app):
    """Processa resultados da fila de cálculo."""
    try:
        q = getattr(app, "calc_queue", None)
        if q is None:
            return
        msg = q.get_nowait()
        if msg.get("success"):
            if hasattr(app, "handle_calc_success"):
                app.handle_calc_success(msg)
    except queue.Empty:
        pass
    finally:
        if getattr(app, "is_monitoring", False):
            app._queue_after_id = app.after(100, process_calc_queue, app)
