"""Utility estimates over complete, projected options. No card text or deck identity."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .local_ai_forecast import counter_value, land_utility, pump_value
from .local_ai_observation import Position, keywords, number, power, value
from .local_ai_roles import response_window


@dataclass(frozen=True)
class Candidate:
    action: dict
    choices: dict
    effects: dict

    @property
    def kind(self):
        return self.action.get("kind") or self.action.get("action") or self.action["id"]


class Scorer(Protocol):
    def score(self, board: Position, candidate: Candidate) -> tuple[float, str]: ...


REMOVAL = {"restrict_attached", "destroy", "destroy_targets", "exile", "exile_permanent", "bounce", "gain_control",
           "destroy_selected_and_reward_source", "damage", "creature_power_damage", "lose_life"}
PROTECTION = {"grant_keyword_until_end_of_turn", "grant_uncounterable_hexproof_from_colors_until_end",
              "protection_from_everything_until_next_turn"}
FRIENDLY = PROTECTION | {"unblockable", "attach", "place_counters", "modify_stats_until_end_of_turn", "untap",
                         "reanimate", "reanimate_targets", "return_graveyard_card_to_owner_hand"}
COUNTERS = {"counter_stack", "counter_stack_target", "counter_unless_pay"}
_TRICKS = PROTECTION | {"modify_stats_until_end_of_turn"}


def benefits_target(effects, friendly=FRIENDLY):
    """A fixed attachment can help or harm a different player than its entry trigger."""
    if "_hostile_attachment" in effects or "restrict_attached" in effects:
        return False
    if "attached_mana" in effects:
        return True
    return (not REMOVAL.intersection(effects) and effects.get("modify_stats_until_end_of_turn", 0) >= 0
            and bool(friendly.intersection(effects)))


def opposing_aim(board, refs):
    """Our spell may also target our own creature as a damage source or beneficiary."""
    return (row for row in board.stack if row.get("ctl") not in (None, board.seat)
            and any(ref in row.get("targets", ()) for ref in refs))


def _target_window(board, card, targets, effects):
    if "Aura" in card.get("t", ""):
        if all(target_score(board, effects, ref) < 0 for ref in targets):
            return -6, "Wait for a suitable permanent to enchant"
        if "attached_mana" in effects:
            ready = any(not board.cards.get(ref, {}).get("tap") for ref in targets)
            return 12 + max(0, 6 - board.lands) + 4 * ready, "Develop mana on a permanent we control"
    if ("Instant" in card.get("t", "") and not board.combat.get("atk")
            and effects and effects.keys() <= _TRICKS and benefits_target(effects)):
        ours = tuple(ref for ref in targets if board.controller.get(ref, ref) == board.seat)
        if not any(opposing_aim(board, ours)):
            return -2, "Save the combat trick for a threat or an attack"
    return None


def mode_effects(effects, mode):
    catalogue = effects.get("_modes", {})
    return catalogue.get(mode, catalogue.get(mode.partition("_repeat_")[0], effects))


def selected_effects(effects, choices):
    if "_modes" not in effects:
        return effects
    result = {key: v for key, v in effects.items() if key != "_modes"}
    for mode in choices.get("modes", ()):
        result.update(mode_effects(effects, mode))
    return result


def immediate_attack(board):
    # Combat map already belongs to this principal. Consider only attackers
    # declared at us. An attacker at a different seat is not our emergency.
    incoming = {}
    blocked = board.combat.get("blk", {})
    for ref, target in board.combat.get("atk", {}).items():
        if target != board.seat:
            continue
        card = board.cards.get(ref, {})
        if blocked.get(ref) and "trample" not in keywords(card):
            continue
        incoming[ref] = power(card)
    return incoming


def target_score(board, effects, ref):
    card = board.cards.get(ref, {})
    owner = board.controller.get(ref, ref)
    own = owner == board.seat
    helpful = benefits_target(effects)
    if "creature_power_damage" in effects and own and ref not in board.players:
        helpful = True
    if board.difficulty == 4 and COUNTERS.intersection(effects) and not own:
        impact = counter_value(board, ref)
        if impact is not None:
            if impact < 0 or (impact == 0 and card.get("targets")):
                return -25
            if impact > 100:
                return 260
            if impact:
                return 8 + min(70, impact)
    if ref in board.players:
        amount = effects.get("damage", 0) + effects.get("lose_life", 0)
        lethal = amount >= board.players[ref]["life"]
        weight = 120 if lethal else 2 + board.pressure(ref)
        if board.difficulty == 4 and lethal:
            incoming = immediate_attack(board)
            if sum(incoming.values()) >= board.me["life"] and any(board.controller.get(a) == ref for a in incoming):
                weight = 220
        if "draw" in effects and not REMOVAL.intersection(effects):
            if board.difficulty >= 2 and effects["draw"] > board.players[ref].get("lib_n", 999):
                return -250 if own else 210
            helpful = True
    else:
        weight = 4 + value(card)
        if helpful and own and "attached_mana" in effects and not card.get("tap"):
            weight += 4
        if (board.stack and helpful and own and not board.combat.get("atk")
                and effects.keys() <= _TRICKS and not any(opposing_aim(board, (ref,)))):
            return -1
        if board.difficulty >= 2:
            if "destroy" in effects and "indestructible" in keywords(card):
                return -55
            if effects.get("damage", 0) > 0 and number(card.get("q")) - card.get("dmg", 0) > effects["damage"]:
                weight *= .15
        if board.enhanced:
            if ref in board.combat.get("atk", {}):
                weight += 5
                if own and helpful:
                    weight += pump_value(board, ref, effects.get("modify_stats_until_end_of_turn", 0))
            if (board.stack and board.stack[0].get("ctl") != board.seat
                    and ref in board.stack[0].get("targets", ())):
                weight += 8 if helpful else -4
            if not own:
                weight += board.pressure(owner) * .3
                incoming = immediate_attack(board)
                if ref in incoming and sum(incoming.values()) >= board.me["life"]:
                    damage = effects.get("damage", 0)
                    if not damage or number(card.get("q")) - card.get("dmg", 0) <= damage:
                        weight += 165
                if board.difficulty == 4:
                    if any(ops.get("_engine") for ops in card.get("effects", {}).values()):
                        weight += 5
                    if effects.get("damage", 0) > 0:
                        if "indestructible" in keywords(card):
                            return -50
                        if number(card.get("q")) - card.get("dmg", 0) <= effects["damage"]:
                            weight += 6
    return weight if helpful == own else -weight


def activation_key(action):
    return action.get("source"), action.get("ability") or action["id"]


def _mulligan(board):
    signals = board.context.get("signals", {})
    lands = signals.get("lands", sum("Land" in c.get("t", "") for c in board.hand))
    if board.context.get("mulligan_reason_required", True) and signals.get("functional_baseline"):
        return False
    return (board.context.get("mulligans_taken", 0) < 3 and
            (lands < 2 and not signals.get("functional_baseline") or lands > 5))


class UtilityScorer:
    def __init__(self, *, assess_responses=True):
        # Navigator applies the same check after pricing its selected modes and costs.
        self.assess_responses = assess_responses

    def score(self, board, candidate):
        kind, action, choices = candidate.kind, candidate.action, candidate.choices
        if kind in {"keep", "mulligan"}:
            return (10 if (kind == "mulligan") == _mulligan(board) else 0), "Check opening mana and early plays"
        if kind == "pass":
            return 0, "Preserve priority stops for the next opportunity"
        ref = action.get("card") or action.get("source")
        card = board.cards.get(ref, {})
        if kind == "play_land":
            colors = card.get("produced_mana", ())
            future = land_utility(board, card) if board.difficulty == 4 else 0
            return 65 + future + sum(board.color_need(c) for c in colors), "Develop available mana and missing colors"
        if action["id"] == "command":
            return 20, "Keep the commander available to cast"
        if kind in ("attack", "block", "assign_damage"):
            return 10, "Apply combat pressure" if kind == "attack" else "Resolve combat and protect life"
        if board.kind == "cast.assist" and action.get("assist_finish_mana"):
            return 9, "Complete the assistance window"
        if kind in ("activate", "cast"):
            return self._play(board, candidate, card)
        if action["id"] in {"decline", "skip", "remain"}:
            return 0, "Decline an optional effect"
        return 4, "Complete the current rules choice"

    def _play(self, board, candidate, card):
        action, choices, effects = candidate.action, candidate.choices, candidate.effects
        effects = selected_effects(effects, choices)
        activated = candidate.kind == "activate"
        cost = action.get("cost_summary") or {}
        if activated:
            if action.get("mana_ability"):
                return -10, "Leave mana sources available for automatic payment"
            if board.activations[activation_key(action)]:
                return -20, "Avoid repeating an activation this turn"
            if (action.get("choice_schema") or {}).get("resolution_time"):
                return 31, "Develop a usable mana source"
        if choices.get("x") == 0 and "create_token" in effects and not choices.get("targets"):
            return -2, "Wait until a positive token payment is available"
        targets = [r for refs in choices.get("targets", {}).values() for r in refs]
        if self.assess_responses and (activated or "Instant" in card.get("t", "")):
            from .local_ai_features import description
            info = description(card, action.get("ability"), choices.get("modes", ()))
            window = response_window(board, card, targets, effects, info, activated=activated)
            if window is not None:
                return window
        if targets and not activated:
            window = _target_window(board, card, targets, effects)
            if window is not None:
                return window
        base = 6 + value(card) * (.1 if activated else .65) + number(choices.get("x"))
        if board.difficulty == 1:
            if activated:
                return 1, "Use an available ability"
            return 4 + int("Creature" in card.get("t", "")), "Play a spell from the available menu"
        if activated and card.get("at") in targets:
            return -5, "Avoid an unchanged attachment"
        if not activated and targets and any(r in board.players and r != board.seat for r in targets):
            # Rate direct damage by output per available mana instead of treating
            # the more expensive instant as a larger permanent on the board.
            damage = effects.get("damage", 0) + effects.get("lose_life", 0)
            if damage > 0:
                base = 7 + 4 * damage / max(1, number(card.get("mv"), 1))
        if not board.enhanced:
            if targets and all(target_score(board, effects, ref) < 0 for ref in targets):
                return -1, "Avoid an adverse target"
            return base, "Deploy an affordable resource"
        if targets:
            scores = [target_score(board, effects, r) for r in targets]
            if max(scores) < 0:
                return -10, "Avoid an adverse target"
            if max(scores) >= 160:
                return 280, "Protect a winning line or prevent a visible loss"
            if max(scores) >= 100:
                return 200, "Take a visible finishing opportunity"
            base += sum(scores) * .65
        elif action.get("target_schema") and action["target_schema"].get("groups") and not choices.get("modes"):
            return -5, "Save interaction for a useful target"
        if any(row.get("k") == "sacrifice_one" for row in cost.get("choose_cost", ())):
            paid = [board.cards.get(r, {}) for r in choices.get("cost_cards", ())]
            threatened = any(opposing_aim(board, tuple(c.get("id") for c in paid)))
            if not threatened and any(not c.get("tok") and value(c) >= 3 for c in paid):
                return -6, "Preserve valuable permanents"
            base -= sum(value(c) for c in paid)
        if COUNTERS.intersection(effects) and targets:
            return base + 22, "Interrupt an opposing stack action"
        if PROTECTION.intersection(effects) and targets:
            if any(opposing_aim(board, targets)):
                return base + 24, "Protect a threatened permanent"
            if not board.combat.get("atk") and "Creature" not in card.get("t", ""):
                return -2, "Reserve protection for a threat"
        if REMOVAL.intersection(effects) and targets:
            return base + 7, "Answer a visible threat"
        if activated and cost.get("sac_self") and not ({"search", "draw", "create_token"} & effects.keys()):
            if not targets and not any(card.get("id") in item.get("targets", ()) for item in board.stack):
                return -1, "Preserve a permanent without an immediate payoff"
            base -= value(card)
        if activated and card.get("at") and "Equipment" in card.get("t", ""):
            old = board.cards.get(card["at"], {})
            if not targets or value(old) >= max(value(board.cards.get(r, {})) for r in targets):
                return -2, "Keep equipment on a stronger creature"
        if "draw" in effects and board.me.get("lib_n", 99) < max(1, effects["draw"]):
            return -50, "Avoid drawing from an empty library"
        if "unblockable" in effects and board.turn.get("active") != board.seat:
            return -5, "Save evasion for an attack"
        if "modify_stats_until_end_of_turn" in effects and effects["modify_stats_until_end_of_turn"] > 0:
            if not board.combat.get("atk") and not board.stack and "Instant" in card.get("t", ""):
                return -2, "Save the combat trick until attackers are declared"
        if "search" in effects or "put_land_from_hand" in effects:
            base += max(0, 7 - board.lands)
        if "draw" in effects:
            base += max(0, 6 - len(board.hand))
        if card.get("cmd"):
            base += 3
        if activated and not effects and not targets and not cost:
            return -1, "Avoid unpriced repeated actions"
        return base, "Develop the board and future plays"
