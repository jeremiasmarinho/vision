"""
advice_engine.py - Rule-based strategic advice engine.
Reconstructed from Python 3.11 bytecode.
"""
import json
import os
import sys
import datetime
from typing import Dict, List, Any, Optional


def get_strategy_path(filename):
    """
    Busca o arquivo de estrategia na seguinte ordem:
    1. Ao lado do executavel/script (Pasta externa - Editavel)
    2. Dentro do executavel (Pasta temporaria - Padrao embutido)
    """
    if getattr(sys, "frozen", False):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    external_path = os.path.join(base_path, filename)
    if os.path.exists(external_path):
        return external_path
    if hasattr(sys, "_MEIPASS"):
        internal_path = os.path.join(sys._MEIPASS, filename)
        return internal_path
    return external_path


class AdviceEngine:
    """
    Motor de conselhos estrategicos baseado em regras hierarquicas.
    Prioriza: Seguranca > Nutbilidade > Equidade > Posicao
    """

    def __init__(self, strategies_file="strategies.json"):
        self.file_path = get_strategy_path(strategies_file)
        self.rules: List[Dict] = []
        self.last_reload = None
        self.reload_rules()

    def _log(self, msg, level="INFO"):
        t = datetime.datetime.now().strftime("%H:%M:%S")
        print(f"[ADVICE_ENGINE] [{t}] [{level}] {msg}")

    def reload_rules(self):
        """Carrega e valida regras do arquivo JSON."""
        if not os.path.exists(self.file_path):
            self._log(f"Arquivo de regras nao encontrado: {self.file_path}")
            return
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.rules = []
            for i, rule in enumerate(data):
                if "id" not in rule:
                    rule["id"] = f"rule_{i}"
                if "priority" not in rule:
                    rule["priority"] = 0
                if "conditions" not in rule:
                    rule["conditions"] = {}
                if "message" not in rule:
                    self._log(f"AVISO: Regra {rule['id']} sem mensagem", "WARN")
                    continue
                self.rules.append(rule)
            self.rules.sort(key=lambda x: x.get("priority", 0), reverse=True)
            self.last_reload = datetime.datetime.now()
            self._log(f"OK {len(self.rules)} regras carregadas com sucesso")
        except json.JSONDecodeError as e:
            self._log(f"ERRO ao parsear JSON: {e}", "ERROR")
        except Exception as e:
            self._log(f"ERRO ao carregar regras: {e}", "ERROR")

    def get_advice(self, context: Dict[str, Any]):
        """
        Retorna tupla (mensagem, color_level) baseado no contexto da mao.
        """
        self._log(
            f"Buscando conselho para: Street={context.get('street')}, "
            f"Eq={context.get('hero_equity')}%, Nuts={context.get('is_nuts')}"
        )
        self._log(
            f"[EQUITY_RATIO] ER={context.get('equity_ratio')} | "
            f"TeamER={context.get('team_equity_ratio')} | "
            f"FairShare={context.get('fair_share')} | "
            f"Dominance={context.get('multiway_dominance')}"
        )
        context = self._enrich_context(context)
        for rule in self.rules:
            try:
                if self._evaluate_rule(rule, context):
                    msg = rule["message"].format(**context)
                    cl = rule.get("color_level", "medium")
                    self._log(f"REGRA APLICADA: {rule['id']} -> '{msg}' [color={cl}]")
                    return (msg, cl)
            except KeyError as e:
                self._log(f"Chave faltando na regra {rule.get('id', '?')}: {e}", "WARN")
                continue
            except Exception as e:
                self._log(f"Erro ao formatar regra {rule.get('id', '?')}: {e}", "ERROR")
                continue
        self._log("Nenhuma regra aplicavel. Usando fallback.")
        return self._get_fallback_message(context)

    def obter_decisao_proporcional(self, ctx: Dict[str, Any]):
        total_jogadores = ctx.get("total_players", 6)
        if total_jogadores <= 0:
            total_jogadores = 6
        fair_share_individual = round(100.0 / total_jogadores, 2) if total_jogadores > 0 else 16.6
        hero_equity = ctx.get("hero_equity", 0)
        total_equity_equipe = ctx.get("total_hero_equity", 0)
        ctx["fair_share"] = fair_share_individual
        ctx["equity_ratio"] = round(hero_equity / fair_share_individual, 2) if fair_share_individual > 0 else 0
        ctx["team_equity_ratio"] = round(total_equity_equipe / fair_share_individual, 2) if fair_share_individual > 0 else 0
        ctx["multiway_dominance"] = round(total_equity_equipe / 1.3, 2)
        return ctx

    def _enrich_context(self, ctx: Dict[str, Any]):
        """Adiciona metricas calculadas ao contexto."""
        hero_eq = ctx.get("hero_equity", 0)
        total_equity = ctx.get("total_hero_equity", 0)
        ctx["has_losses"] = bool(ctx.get("perde_para", "") not in ("", "N/A"))
        ctx["loses_to_monsters"] = any(
            x in ctx.get("perde_para", "")
            for x in ("Quadra", "StFl", "Royal")
        )
        ctx["is_paired_board"] = False
        ctx["paired_board_danger"] = False
        ctx["has_flush_draw"] = False
        ctx["is_nut_flush_draw"] = False
        ctx["draw_quality"] = "NONE"
        flush_draw_rank = ctx.get("flush_draw_rank", "")
        if ctx.get("has_flush_draw"):
            if ctx.get("is_nut_flush_draw"):
                ctx["draw_quality"] = "NUT"
            elif flush_draw_rank in ("Rei", "Dama"):
                ctx["draw_quality"] = "STRONG"
            else:
                ctx["draw_quality"] = "WEAK"
        ctx["is_multiway"] = total_equity > 0
        return ctx

    def _evaluate_rule(self, rule: Dict, ctx: Dict[str, Any]) -> bool:
        """Avalia se uma regra e aplicavel ao contexto atual."""
        conditions = rule.get("conditions", {})
        for key, expected_value in conditions.items():
            actual = ctx.get(key)
            if key == "street":
                if isinstance(expected_value, list):
                    if actual not in expected_value:
                        return False
                elif actual != expected_value:
                    return False
            elif key.endswith("_min"):
                field = key[:-4]
                val = ctx.get(field, 0)
                if val < expected_value:
                    return False
            elif key.endswith("_max"):
                field = key[:-4]
                val = ctx.get(field, 0)
                if val > expected_value:
                    return False
            else:
                if isinstance(expected_value, list):
                    if actual not in expected_value:
                        return False
                elif actual != expected_value:
                    return False
        return True

    def _get_fallback_message(self, ctx: Dict[str, Any]):
        """Fallback inteligente. Retorna (mensagem, color_level)."""
        eq = ctx.get("hero_equity", 0)
        mao = ctx.get("mao_feita", "N/A")
        if eq >= 80:
            return (f"Mao FORTE: {mao} ({eq}%)", "top")
        elif eq >= 50:
            return (f"Mao Jogavel: {mao} ({eq}%)", "strong")
        elif eq >= 30:
            return (f"Mao Marginal: {mao} ({eq}%)", "medium")
        else:
            return (f"Mao Fraca: {mao} ({eq}%)", "weak")


engine = AdviceEngine()


def build_advice_context(hero_hand: list, board_cards: list, street: str,
                          hero_equity: float, n_opponents: int = 2,
                          hand_name: str = "N/A") -> dict:
    """Constrói o contexto para o AdviceEngine a partir dos dados da mão."""
    pct = int(round(hero_equity * 100)) if hero_equity <= 1.0 else int(hero_equity)
    total_players = n_opponents + 1
    fair_share    = round(100.0 / total_players, 2) if total_players > 0 else 16.6
    return {
        "street":             street,
        "hero_equity":        pct,
        "total_hero_equity":  pct,
        "fair_share":         fair_share,
        "total_players":      total_players,
        "hero_hand":          hero_hand,
        "board":              board_cards,
        "mao_feita":          hand_name,
        "mao_feita_broad":    hand_name,
        "perde_para":         "N/A",
        "is_nuts":            pct >= 99,
        "empata":             False,
        "has_flush_draw":     False,
        "flush_draw_rank":    "",
        "is_nut_flush_draw":  False,
    }


def get_rich_advice(ctx: dict) -> dict:
    """Executa o AdviceEngine e retorna dict padronizado para o HUD."""
    msg, color = engine.get_advice(ctx)
    action_map  = {"top": "RAISE", "nuts": "RAISE", "strong": "RAISE",
                   "medium": "CALL", "caution": "CALL",
                   "weak": "FOLD", "trash": "FOLD"}
    pct    = ctx.get("hero_equity", 0)
    action = action_map.get(color, "CALL" if pct >= 33 else "FOLD")
    speak  = f"{pct} por cento. {action}. {msg}"
    return {"action": action, "label": msg, "speak_text": speak,
            "equity_pct": pct, "color_level": color}


def get_advice(equity: float, street: str) -> dict:
    """Compatibilidade com a interface antiga: retorna dict com action/label/speak_text."""
    ctx = {
        "street": street,
        "hero_equity": int(equity),
        "total_hero_equity": int(equity),
        "fair_share": 16.6,
        "total_players": 6,
        "hero_hand": [],
        "board": [],
        "mao_feita": "N/A",
        "perde_para": "N/A",
        "is_nuts": equity >= 99,
        "empata": False,
        "has_flush_draw": False,
        "flush_draw_rank": "",
        "is_nut_flush_draw": False,
    }
    msg, color = engine.get_advice(ctx)
    # Map color_level to action
    action_map = {"top": "RAISE", "nuts": "RAISE", "strong": "RAISE",
                  "medium": "CALL", "caution": "CALL",
                  "weak": "FOLD", "trash": "FOLD"}
    action = action_map.get(color, "CALL" if equity >= 33 else "FOLD")
    speak = f"{int(equity)} por cento. {action}. {msg}"
    return {"action": action, "label": msg, "speak_text": speak,
            "equity_pct": int(equity), "color_level": color}
