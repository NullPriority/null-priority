"""Apply player attack restrictions through the declaration and effect owners."""

from ..continuous_effect_state import commit_continuous_effect
from ..maximum_hand_size import collect_game_rule_effects
from ..next_turn_attack_restriction_model import (
    ATTACK_RESTRICTION_CAPABILITY, ATTACK_RESTRICTION_OPERATION,
    DIRECTIONAL_ATTACK_CAPABILITY, DIRECTIONAL_ATTACK_VERSION,
    NextTurnAttackRestrictionIntent, ResolvedDirectionalAttackRestriction, ResolvedNextTurnAttackRestriction,
)
from ..replacement.immutable import FrozenMap
from .directional_control import DIRECTIONS
from .effect_shape_walkers import nested_effects
from .rdup_5_common import is_closed_native_program


DIRECTIONAL_ATTACK_MECHANIC = "directional-attack-restriction"


def _directional_attack_choice():
    return {
        "op": "choose_option", "player": "$controller", "prompt": "Choose left or right.",
        "options": [{"id": direction, "label": direction.title()} for direction in DIRECTIONS],
        "then_by_choice": {direction: [{"op": ATTACK_RESTRICTION_OPERATION,
            "schema_version": DIRECTIONAL_ATTACK_VERSION, "direction": direction}] for direction in DIRECTIONS},
    }


def directional_attack_template(text):
    normalized = " ".join(text.casefold().split()).replace("’", "'")
    if normalized != (
        "choose left or right. until your next turn, each player may attack only the nearest opponent "
        "in the last chosen direction and planeswalkers controlled by that opponent."
    ):
        return None
    return ("nearest-opponent-directional-attack-until-next-turn-v1", (_directional_attack_choice(),), None,
            (DIRECTIONAL_ATTACK_MECHANIC,))


def directional_attack_node_capabilities(effects, target_schema, mechanics):
    if (target_schema is not None or DIRECTIONAL_ATTACK_MECHANIC not in mechanics or len(effects) != 1
            or FrozenMap(effects[0]) != FrozenMap(_directional_attack_choice())):
        return ()
    return DIRECTIONAL_ATTACK_CAPABILITY, ATTACK_RESTRICTION_CAPABILITY


def directional_attack_runtime_dependencies(program):
    if (DIRECTIONAL_ATTACK_MECHANIC not in program.coverage
            and DIRECTIONAL_ATTACK_CAPABILITY not in program.capability_dependencies
            and not any(effect.get("op") == ATTACK_RESTRICTION_OPERATION
                        and effect.get("schema_version") == DIRECTIONAL_ATTACK_VERSION
                        for effect in nested_effects(program.effects))):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = directional_attack_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or program.trigger_limit is not None
            or program.cost_schema is None or len(program.handlers) != 1):
        raise ValueError("Directional attacks require the complete loyalty activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.loyalty_delta != -2
            or ability.mana_ability or ability.target_schema is not None
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema)):
        raise ValueError("Directional attacks require their original two-loyalty payment")
    return required


def is_closed_directional_attack_program(program):
    return is_closed_native_program(directional_attack_runtime_dependencies, program)


def _apply_directional_attack_restriction(host, intent):
    item = next((item for item in host.state.stack if item.ref == intent.source_id), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind != "activated_ability" or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not is_closed_directional_attack_program(program)):
        raise ValueError("Directional attacks require the original resolving activation")
    host._require_seat(intent.actor, in_game=True)
    effect = ResolvedDirectionalAttackRestriction(
        host._next_ref("CE"), item.source_object_id, item.context.get("source_logical_object_id"),
        host._next_zone_timestamp(), intent.actor, intent.direction,
    )
    commit_continuous_effect(host.state, effect)
    host._log(intent.actor, "combat.declaration_restriction",
              f"Attacks are restricted to the nearest opponent on the {intent.direction} and their planeswalkers.",
              {"direction":intent.direction,"source":item.ref,"continuous_effect":effect.effect_id},
              importance=1, changed_players=list(host.active_seats))
    return (effect.effect_id,)


def apply_next_turn_attack_restriction(host, intent: NextTurnAttackRestrictionIntent) -> tuple[str, ...]:
    if intent.direction is not None:
        return _apply_directional_attack_restriction(host, intent)
    players = host.state.players
    host._require_seat(intent.actor, in_game=True)
    if any(seat not in players for seat in intent.opponents):
        raise ValueError("A next-turn attack restriction names an unknown opponent")
    result = []
    for seat in intent.opponents:
        player = players[seat]
        if not player.in_game:
            continue
        effect = ResolvedNextTurnAttackRestriction(
            host._next_ref("CE"), intent.source_id, host._next_zone_timestamp(),
            seat, intent.actor, player.turns_begun + 1,
        )
        commit_continuous_effect(host.state, effect)
        result.append(effect.effect_id)
        host._log(
            intent.actor, "combat.declaration_restriction",
            f"{seat} can't attack {intent.actor} or permanents they control during {seat}'s next turn.",
            {"player": seat, "protected_player": intent.actor, "own_turn": effect.own_turn,
             "continuous_effect": effect.effect_id},
            importance=1, changed_players=[seat, intent.actor],
        )
    return tuple(result)


def apply_until_protected_turn_attack_restrictions(host, *, source_id, protected_player, accepting_players, player_only=False):
    accepting_players = tuple(accepting_players)
    if any(seat not in host.state.players for seat in (protected_player, *accepting_players)):
        raise ValueError("Unknown attack restriction participant")
    if protected_player not in host.active_seats:
        return
    for player in accepting_players:
        if player == protected_player or player not in host.active_seats:
            continue
        effect = commit_continuous_effect(host.state, ResolvedNextTurnAttackRestriction(
            host._next_ref("CE"), source_id, host._next_zone_timestamp(), player, protected_player, None,
            player_only=player_only,
        ))
        host._log(
            protected_player, "combat.declaration_restriction",
            (f"{player} can't attack {protected_player} until {protected_player}'s next turn." if player_only else
             f"{player} can't attack {protected_player} or their planeswalkers until {protected_player}'s next turn."),
            {"player": player, "protected_player": protected_player, "continuous_effect": effect.effect_id},
            importance=1, changed_players=[player, protected_player],
        )


def attack_declaration_targets(host, attacker, planeswalkers, battles) -> list[str]:
    from .equipped_planeswalker import equipped_planeswalker_cannot_be_attacked
    from .influence_snapshot import influence_snapshot
    from ..team import TeamLedger

    queue = collect_game_rule_effects(host.state.continuous_effects or ())
    restrictions = tuple(
        entry.spec for entry in queue
        if entry.kind == "next_turn_attack_restriction"
        and entry.spec.applies(host.state, attacker)
    )
    protected = {effect.protected_player for effect in restrictions}
    protected_walkers = {effect.protected_player for effect in restrictions if not effect.player_only}
    legacy_protected = {effect.protected_player for effect in restrictions if effect.own_turn is not None}
    # The same sealed rows establish identity and supply recipients.
    planeswalkers = tuple(planeswalkers)
    walker_ids = {walker["id"] for walker in planeswalkers}
    directions = {
        entry.spec.direction for entry in queue
        if entry.kind == "directional_attack_restriction"
    }
    seats = tuple(host.active_seats)
    if attacker not in seats:
        return []
    from .variant_spec import Variant, VariantSpec

    ledger = TeamLedger.read(host.state)
    ring = influence_snapshot(host.state)
    spec = getattr(getattr(host.state, "config", None), "multiplayer", None)
    if spec is None and ring is not None and ring.grand_melee:
        # Only this legacy path synthesizes a spec after snapshot validation.
        spec = VariantSpec.resolve(Variant.GRAND_MELEE, ring.seats)
        if spec.turn_start(ring.seats).influence.radii != ring.radii:
            raise ValueError("Multiplayer turn range disagrees with setup")
    enemies = allowed = seats
    if spec is not None:
        # influence_snapshot validated the configured spec and frozen
        # radii. Adjacency alone uses the current live roster here.
        roster = spec.turn_start(seats)
        seats = roster.seats
        enemies = roster.opponents(attacker)
        allowed = roster.attack_seats(attacker)
    opponents = tuple(seat for seat in seats if ledger.are_opponents(attacker, seat)
                      and seat in enemies)
    if not opponents:
        return []
    defenders = tuple(seat for seat in allowed if seat in opponents)
    if ring is not None:
        defenders = ring.participants(attacker, defenders)
    directed_opponent = None
    if directions:
        # Find the nearest opponent before intersecting attack restrictions.
        index = seats.index(attacker)
        left = seats[index + 1:] + seats[:index]
        nearest = {
            next(seat for seat in (left if direction == "left" else reversed(left))
                 if seat in opponents)
            for direction in directions
        }
        if len(nearest) != 1:
            return []
        directed_opponent, = nearest
    recipients = [
        *((seat, seat, seat) for seat in defenders),
        *((walker["id"], walker["controller"], walker["controller"]) for walker in planeswalkers),
        *((battle["id"], battle["protector"], battle["controller"]) for battle in battles if battle["id"] not in walker_ids),
    ]
    from .monarch_combat_hand_tax import (
        active_combat_hand_tax_restrictions,
        can_declare_attack_against_recipient,
    )

    hand_tax_rules = active_combat_hand_tax_restrictions(host.state)
    return [
        reference for reference, defender, controller in recipients
        if defender in defenders and (directed_opponent is None
            or defender == directed_opponent and (reference in seats or reference in walker_ids))
        and (defender not in protected if reference in seats else
             defender not in protected_walkers if reference in walker_ids else controller not in legacy_protected)
        and (reference in seats or not equipped_planeswalker_cannot_be_attacked(host, reference))
        and (
            not hand_tax_rules
            or can_declare_attack_against_recipient(
                restrictions=hand_tax_rules,
                attacking_player=attacker,
                recipient_kind="player" if reference in seats else ("planeswalker" if reference in walker_ids else "battle"),
                recipient_ref=reference,
                defending_player=defender,
            )
        )
    ]
