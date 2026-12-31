"""Conditional sequencing and action valuation for Navigator."""
from __future__ import annotations

from .local_ai_cast_outcomes import cast_outcome
from .local_ai_branches import alternatives
from .local_ai_combinations import burn_line, consumes_last_source, ritual_value
from .local_ai_features import description
from .local_ai_group import group_color, group_effect
from .local_ai_hand import select_discard
from .local_ai_clock import hold_for_haste, mistimed_boost, next_burn
from .local_ai_damage import damage_engine
from .local_ai_development import can_cash_attachment, deploy_value, land_timing, resource_value
from .local_ai_disruption import bounce_value
from .local_ai_objectives import finish_choice, objective
from .local_ai_race import covers_return, preserve_life
from .local_ai_losses import follow_damage, sacrifice_finish
from .local_ai_recycle import recycle
from .local_ai_reserve import compensation_cost, spare_response
from .local_ai_resources import choose_land_pair, designate
from .local_ai_response import tactical_value
from .local_ai_interactions import interaction
from .local_ai_outlook import combat_change
from .local_ai_dynamics import (BOARD_GAIN, DESTROY, EXILE, LIFT, RAMP,
                                ValueEstimate, operations, source, targets)
from .local_ai_forecast import visible_ops
from .local_ai_next_choices import card_selection, mulligan, target_alternative, useful_benefit
from .local_ai_observation import keywords, number, power
from .local_ai_intent import (growth, protection, protection_choice, punishable_cast,
                              reserve_flexible_damage, result_reward, spends_critical_guard, target_value, wait_on_stack)
from .local_ai_planning import strategic_score
from .local_ai_scoring import COUNTERS, PROTECTION, REMOVAL, Candidate, UtilityScorer, activation_key
from .local_ai_strategy import goals
from .local_ai_survival import flexibility_cost, life_delta
from .local_ai_value import FEATURES
from .local_ai_weights import WEIGHTS

# Heuristic relative pressure, not calibrated win probabilities. Favor near
# clocks and repeated resources over the size of an unthreatening board.
_PRESSURE = dict(life=.28, poison_margin=.5, commander_margin=.38, hand=.7,
                 land=.28, evasive=.45, durable=.18, engines=.45, power=.35,
                 blockers=.26, lifelink=.2, clock=.7, incoming=.75)
MULTIPLAYER_PRESSURE = tuple(_PRESSURE.get(key, 0.) for key in FEATURES)


def _threats(board, estimate):
    result = {}
    total = sum(board.threat[s] for s in board.players if s != board.seat)
    for s in board.players:
        if s != board.seat:
            pressure = board.threat[s] / max(1, total)
            learned = estimate.start.get(s, 0) / max(.001, 1 - estimate.start.get(board.seat, 0))
            result[s] = .55 * pressure + .45 * learned
    return result


def _tap_price(candidate):
    costs = candidate.action.get("cost_summary") or {}
    mana = costs.get("m", {})
    return (sum(number(n) for n in mana.values()) if isinstance(mana, dict) else 0) + bool(costs.get("tap"))


def _immediate(board, refs):
    return (any(ref in row.get("targets", ()) for row in board.stack for ref in refs)
            or any(board.combat.get("atk", {}).get(ref) == board.seat for ref in refs))


def _remove(board, ops, refs, threats):
    victims = [r for r in refs if r in board.cards and board.controller.get(r) != board.seat]
    if not victims:
        return 0
    kill = DESTROY | EXILE | LIFT
    if "creature_power_damage" in ops:
        force = max((number(board.cards[r].get("p")) for r in refs
                     if r in board.cards and board.controller.get(r) == board.seat), default=0)
        if any("deathtouch" in keywords(board.cards.get(r, {})) for r in refs if board.controller.get(r) == board.seat):
            force = 100
        if all(force < number(board.cards[r].get("q")) - number(board.cards[r].get("dmg")) for r in victims):
            return -60
    gain = 0
    for r in victims:
        owner = board.controller.get(r)
        victim = board.cards[r]
        if "indestructible" in keywords(victim) and DESTROY.intersection(ops):
            return -60
        if any(r in item.get("targets", ()) and set(visible_ops(board.cards.get(item["id"], {}))) & kill
               for item in board.stack):
            return -60
        if victim.get("at") or victim.get("cmd"):
            gain += 2
        if board.future_damage.get(owner, 0) >= board.me["life"]:
            gain += 6
        if len(board.players) > 2:
            gain += 15 * (threats.get(owner, 0) - .5)
        if "create_token" in ops:
            # Exchanging a small creature for a token may strengthen the opponent.
            if (not victim.get("cmd") and "p" in victim and power(victim) <= 2
                    and not visible_ops(victim).get("_engine") and board.me["life"] > 5):
                return -60
            gain -= 7
        if LIFT.intersection(ops):
            gain += bounce_value(board, victim)
        elif victim.get("tok") and not _immediate(board, (r,)):
            gain -= 6
    return gain


def _schedule(board, candidate, ops, card, refs):
    """Respect the timing of opportunities that expire at end of turn."""
    turn = board.turn
    own = turn.get("active") == board.seat
    active_attack = board.combat.get("atk") or {}
    before_main = turn.get("phase") in {"beginning", "beginning_phase"} or turn.get("step") in (
        "draw", "upkeep", "untap", "draw_step",
    )
    activation = candidate.kind == "activate"
    if COUNTERS.intersection(ops) or _immediate(board, refs) or _immediate(board, (card.get("id"),)):
        return 0
    if own and before_main and not board.stack and (activation or candidate.kind == "cast"):
        return -80  # Re-evaluate once we have drawn and can play a land.
    if "unblockable" in ops:
        if not own or turn.get("phase") == "postcombat_main" or turn.get("step") in (
            "end_step", "declare_blockers", "combat_damage", "end_combat"
        ):
            return -90
        if not any("p" in c and not c.get("tap") for s in board.players if s != board.seat for c in board.boards[s]):
            return -90
    if "pump_controlled_creatures" in ops or "modify_all_matching_permanents_until_end_of_turn" in ops:
        if (activation or "Instant" in card.get("t", "")) and not active_attack:
            return -75
    if activation and not board.stack and not active_attack and _tap_price(candidate):
        if not own and turn.get("step") not in ("end_step", "end"):
            return -50
        if own and board.turn.get("phase") == "precombat_main" and not refs and not RAMP.intersection(ops):
            return -4
    if not own and not active_attack and not board.stack and "Instant" in card.get("t", ""):
        if turn.get("step") not in ("end_step", "end") and not REMOVAL.intersection(ops):
            return -35
    return 0


def _activation_window(board, candidate, card, info, ops, refs, aimed):
    cost = candidate.action.get("cost_summary") or {}
    deploy = deploy_value(board, info, candidate)
    if deploy is not None:
        return deploy
    if spends_critical_guard(board, card, cost, info, ops, refs):
        return -5., "Retain a blocker until after declarations"
    removed = set(info.get("removed", ()))
    if removed and not refs and not any(removed.intersection(keywords(c))
                                         for s, cards in board.boards.items()
                                         if s != board.seat for c in cards):
        return -5., "Keep mana when there are no relevant abilities to remove"
    if (cost.get("sac_self") and not aimed and "damage" in ops and refs
            and all(r in board.players for r in refs)
            and "p" in card and number(card.get("p")) > 0
            and card.get("id") not in board.combat.get("atk", {})):
        return -5., "Keep a potential attacker until the damage matters"
    if "regenerate" in ops and not aimed:
        blockers = board.combat.get("blk", {})
        ref = card.get("id")
        if (board.turn.get("step") != "declare_blockers" or not
                (blockers.get(ref) or any(ref in group for group in blockers.values()))):
            return -3, "Keep regeneration available for a threat"
    if (cost.get("sac_self") and "draw" in ops and board.lands < 6 and not aimed
            and len(board.hand) > 1 and (card.get("id") in board.mana_sources or board.lands < 4)):
        return -5, "Keep a usable mana source"
    if cost.get("remove_source_counter") and "search" in ops and board.lands >= 5 and not aimed:
        return -4, "Keep the body once mana is established"
    if "unblockable" in ops and not aimed:
        if not any(not (board.cards.get(r, {}).get("tap") or board.cards.get(r, {}).get("summoning_sick"))
                   and power(board.cards.get(r, {})) > 0 for r in refs):
            return -5, "Save evasion for an available attacker"
        if not board.combat.get("atk") and board.turn.get("phase") != "combat":
            return -2, "Develop the board before granting evasion"
    if "attach" in ops and not board.combat.get("atk"):
        if all(board.cards.get(r, {}).get("tap") for r in refs) and board.turn.get("phase") == "precombat_main":
            return -2, "Keep equipment mana for a ready attacker"
    return None


class Evaluation:
    """One seat and decision. Reset before the next projection is accepted."""

    def __init__(self, use_model=True, width=12):
        self.width = width
        self.enable_model = use_model
        self.standard = UtilityScorer(assess_responses=False)
        self.reset()

    def reset(self):
        self.use_model = False
        self.board = None
        self.estimate = None
        self.threats = {}
        self.simulated = 0
        self.branches = 0
        self.best = None
        self.passing = None
        self.casts = []
        self.mana_actions = []
        self.finish = None
        self.combinations = []
        self.refine = None
        self.history = None

    def bind(self, board):
        if self.board is board:
            return
        self.board = board
        board.reserve_prices = {}
        # Validation supported this small outcome model with two remaining
        # players only. Keep multiplayer estimates based on visible pressure.
        self.use_model = self.enable_model and len(board.players) == 2
        weights = WEIGHTS if self.use_model else (0.,) * len(WEIGHTS)
        self.estimate = ValueEstimate(board, MULTIPLAYER_PRESSURE if len(board.players) > 2 else weights)
        self.threats = _threats(board, self.estimate)

    def score(self, board, candidate):
        if self.board is not board:
            self.bind(board)
        action = candidate.kind
        if action == "activate":
            previous = board.activations[activation_key(candidate.action)]
            costs = candidate.action.get("cost_summary") or {}
            sacrificing = any(row.get("k") == "sacrifice_one" for row in costs.get("choose_cost", ()))
            recurrent = (previous and previous < 4 and not board.stack and
                         description(source(board, candidate), candidate.action.get("ability")).get("return_price"))
            if candidate.action.get("mana_ability") and not previous:
                self.mana_actions.append(candidate)
            if candidate.action.get("mana_ability") or (previous and not recurrent and not (previous < 7 and sacrificing)):
                return self.standard.score(board, candidate)
        # Complete at least one full answer per action before allocating optional
        # target, mode or payment branches from the separate refinement allowance.
        refine = (self.refine and self.refine.limit and not self.refine.exhausted
                  and self.history and not self.history.rejected)
        if refine:
            card_selection(board, candidate, self.refine)
            select_discard(board, candidate, self.refine)
            if board.kind == "replacement.order":
                designate(board, candidate)
            if board.kind == "semantic.choice":
                protection_choice(board, candidate)
                group_color(board, candidate, self.history)
                finish_choice(board, candidate)
            if action in ("cast", "activate") or board.kind == "semantic.target":
                target_alternative(board, candidate, self.threats, self.refine)
            if board.kind == "semantic.target":
                follow_damage(board, candidate, self.history)
        if board.kind == "semantic.search":
            choose_land_pair(board, candidate)
        plan = (sacrifice_finish(board, candidate, self.history, self.refine)
                if refine and action == "activate" and board.kind == "priority" else None)
        if plan:
            chosen = 370., candidate, "Convert sacrifices into enough damage to finish the game"
            if not self.best or self.best[0] < chosen[0]:
                self.finish = candidate.action["id"], plan
        else:
            chosen = self._rated(board, candidate)
        if (action in ("cast", "activate") and board.kind == "priority"
                and refine and self.branches < 64 and chosen[0] < 340):
            for option in alternatives(board, candidate, self.threats, self.refine):
                self.branches += 1
                row = self._rated(board, option)
                if row[0] > chosen[0]:
                    chosen = row
                if self.branches >= 64 or chosen[0] >= 340:
                    break
        score, move, reason = chosen
        if move.choices is not candidate.choices:
            candidate.choices.clear()
            candidate.choices.update(move.choices)
        if board.kind == "priority":
            if action == "pass":
                self.passing = move
            if not self.best or score > self.best[0]:
                self.best = chosen
            linked_activation = (action == "activate" and "attach" in move.effects
                                 and "Equipment" in source(board, move).get("t", "")
                                 and not move.choices.get("cost_cards"))
            # A valid offer may have an opaque source. Keep its complete
            # single-action score but do not infer future effects for it.
            if (action == "cast" or linked_activation) and score > 0 and source(board, move).get("id"):
                self.casts.append(chosen)
                self.casts.sort(key=lambda row: -row[0])
                del self.casts[self.width:]
        return score, reason

    def _rated(self, board, candidate):
        if candidate.kind not in ("activate", "cast"):
            score, reason = self._single(board, candidate)
            return score, candidate, reason
        option = Candidate(candidate.action, dict(candidate.choices), operations(board, candidate))
        score, reason = self._single(board, option)
        if (board.kind == "priority" and not board.stack and len(self.combinations) < 48
                and option.kind == "cast" and score > -50 and source(board, option).get("id")
                and option.effects.keys() & {"damage", "damage_fixed_set", "creature_power_damage",
                                             "modify_stats_until_end_of_turn", "lose_life"}):
            self.combinations.append(option)
        score, reason = strategic_score(board, option, score, reason)
        return score, option, reason

    def _single(self, board, candidate):
        action = candidate.kind
        ops = candidate.effects
        base, reason = self.standard.score(board, candidate)
        if board.kind == "mulligan.declare" and action in ("keep", "mulligan"):
            redraw = mulligan(board)
            if redraw is not None:
                return (15 if redraw == (action == "mulligan") else 1), "Check early plays and usable colors"
        if action == "play_land":
            return base + land_timing(board, candidate), reason
        if action not in ("activate", "cast"):
            return base, reason
        card = source(board, candidate)
        refs = targets(candidate)
        if consumes_last_source(board, candidate):
            return -10., "Keep a separate mana source for the payment"
        info = description(card, candidate.action.get("ability"), candidate.choices.get("modes", ()))
        penalty = punishable_cast(board, card) if action == "cast" else 0
        life_change = life_delta(board, candidate, refs, ops, info) - penalty
        if life_change <= -board.me["life"] or penalty >= board.me["life"]:
            return -90., "Avoid a lethal life payment or cast trigger"
        result = cast_outcome(board, candidate, card, ops, info, life_change)
        if result is not None:
            return result
        if action == "cast" and "mana" in ops and info.get("produce"):
            return ritual_value(board, candidate, info)
        if action == "activate" and "attach" in ops and len(refs) == 1:
            exchange = can_cash_attachment(board, card, refs[0])
            if exchange is not None:
                return exchange
        support = (recycle(board, candidate, card, info) or interaction(board, candidate, card, refs, ops, info)
                   or objective(board, candidate, card, refs, ops))
        if support is not None:
            return support
        if action == "activate" or "Instant" in card.get("t", ""):
            guard = protection(board, card, info, refs, ops)
            if guard is not None:
                return guard
        team = group_effect(board, candidate, card, info)
        if team is not None:
            return team
        if mistimed_boost(board, card, refs, ops):
            return -7., "Save the boost for an attacker that can still deal damage"
        if wait_on_stack(board, card, ops, refs):
            return -4., "Resolve our previous action before committing another"
        answer = tactical_value(board, candidate, ops)
        if answer is not None:
            return answer
        resources, hold = resource_value(board, candidate, card, ops)
        if hold:
            return resources, hold
        if board.turn.get("step") not in ("untap", "upkeep", "draw"):
            combat = combat_change(board, candidate, card, refs, ops, info, life_change)
            if (action == "activate" and "attach" in ops and len(refs) == 1
                    and (not combat or combat[0] < 300) and covers_return(board, card, refs[0])):
                return 136., "Equip a defender that can stop the return attack"
            if combat is not None:
                if (combat[0] >= 300 and len(board.players) == 2 and len(refs) == 1
                        and info.get("life_to_target_controller") and board.controller.get(refs[0]) != board.seat):
                    rival = board.controller.get(refs[0])
                    gift = max(0, number(board.cards[refs[0]].get("p"))) * number(info["life_to_target_controller"])
                    if rival in board.players and board.players[rival]["life"] + gift <= next_burn(board):
                        return combat[0] + 18, "Survive without giving the defender enough life to escape the next spell"
                return combat
        if base >= 100:
            return base, reason
        if base > 0:
            survival = preserve_life(board, candidate, card, refs, ops, life_change)
            if survival is not None:
                return survival
        if info.get("reward_for"):
            reward = result_reward(board, info, refs)
            if reward is not None:
                return reward
        benefit = useful_benefit(board, ops, refs)
        if benefit is not None:
            base, reason = benefit
        if base < 0:
            return base, reason
        timing = _schedule(board, candidate, ops, card, refs) + resources
        if timing < -30:
            return -5, "Keep options until a more informative window"
        aimed = _immediate(board, refs) or _immediate(board, (card.get("id"),))
        if (board.stack and not aimed and not (COUNTERS | PROTECTION).intersection(ops)
                and not board.combat.get("atk") and not any(r in board.players for r in refs)):
            return -5, "Wait for the stack to settle before investing mana"
        if action == "activate":
            decision = _activation_window(board, candidate, card, info, ops, refs, aimed)
            if decision is not None:
                return decision
        if REMOVAL.intersection(ops):
            if hold_for_haste(board, candidate, card, refs, ops) or reserve_flexible_damage(board, candidate, card, refs, ops):
                return -3., "Keep damage available for the visible commander"
            if info.get("compensation") and not aimed:
                p, q = info["compensation"]
                for ref in refs:
                    target = board.cards.get(ref, {})
                    timing -= compensation_cost(board, target, (p, q))
                    if (board.controller.get(ref) != board.seat and "p" in target and not target.get("cmd")
                            and number(target.get("p")) <= p and number(target.get("q")) <= q
                            and not keywords(target).intersection({"flying", "trample", "lifelink", "infect", "double strike"})
                            and not visible_ops(target).get("_engine")):
                        return -3., "Avoid replacing a small threat with a larger body"
            timing += _remove(board, ops, refs, self.threats) - flexibility_cost(candidate, ops, refs)
            timing += min(0, life_change) * (1.5 if board.me["life"] <= 7 else .65)
            timing += sum(target_value(board, r, ops) for r in refs)
            if timing < -30:
                return -5, "Preserve an answer that cannot remove its target now"
        if action == "cast" and not board.stack:
            intent = goals(board)
            if intent.ahead_of_land(card):
                return 86., "Establish a payoff before spending the land drop"
            timing += growth(board, card) - min(12, penalty * 3)
            timing += intent.value(card) + damage_engine(board, card)
            # A one-shot entry trigger has already been valued once. Reserve
            # recurring engine credit for repeatable triggers.
            entries = [k for k, e in card.get("effects", {}).items() if e.get("_engine")]
            if entries and all(card.get("forecast", {}).get(k, {}).get("trigger") == "permanent.enter.self"
                               for k in entries):
                timing -= 4
            if "Creature" in card.get("t", "") and not REMOVAL.intersection(ops):
                timing += 3 + bool(card.get("cmd")) * 2 + spare_response(board, candidate, card)
                if keywords(card) & {"haste", "flying", "double strike"}:
                    timing += 2
            if "search" in ops and board.lands <= 4:
                timing += 4
            if "draw" in ops:
                timing += min(6, ops["draw"] * 1.8)
        if not board.stack and not board.combat.get("atk") and not _immediate(board, refs):
            if len(board.players) >= 3 and REMOVAL.intersection(ops) and refs:
                if all(r in board.players for r in refs) and not BOARD_GAIN.intersection(ops):
                    need = min((board.players[r]["life"] for r in refs if r != board.seat), default=1000)
                    if (board.turn.get("step") not in ("end_step", "end")
                            and not (action == "cast" and goals(board).productive_cast(card))
                            and card.get("id") not in burn_line(board, needed=need)):
                        return -1, "Save damage for a threat or a finishing line"
        score = base + timing
        if (self.use_model or len(board.players) > 2) and not COUNTERS.intersection(ops) and self.simulated < 48:
            self.simulated += 1
            gain = self.estimate.improvement(board, [candidate])
            if gain <= -100:
                return -20, "Avoid a visible loss"
            score += max(-5, min(10, 9 * gain))
        if score > 0 and action == "cast" and "Creature" in card.get("t", ""):
            return score, "Build pressure with a useful permanent"
        return score, reason
