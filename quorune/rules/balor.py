"""Balor: attacks-or-dies modal trigger with distinct-opponent targets."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..util import stable_json
from .random_selection import sample_identity_rows


CAPABILITY = "trigger.modal.distinct_opponents_attacks_or_dies"
MODE_1_CAPABILITY = "effect.target_opponent_draw_discard_random"
MODE_2_CAPABILITY = "effect.target_opponent_sacrifice_nontoken_artifact"
MODE_3_CAPABILITY = "effect.source_damage_target_opponent_hand_size"
MARKER_FIELD = "balor_modal_trigger_version"
MECHANIC = "balor-attacks-or-dies-distinct-opponent-modes"
TEMPLATE = "source-attacks-or-dies-distinct-opponent-modes-v2"
MODE_2_OPERATION = "balor_sacrifice_nontoken_artifact"
MODE_2_HANDLER_ID = "choice.trigger.balor-nontoken-artifact-sacrifice.v1"

DEPENDENCIES = (
    CAPABILITY,
    MODE_1_CAPABILITY,
    MODE_2_CAPABILITY,
    MODE_3_CAPABILITY,
    "choice.modal.fixed_nonrepeating",
    "target.revalidate_resolution",
    "zone.draw.library_to_hand",
    "zone.discard.fixed_random",
    "damage.source.stack_current_or_lki",
    "damage.amount.positive",
    "damage.result.player_life",
    "trigger.subscription.fixed_multi_event",
    "trigger.event.normalized_public_action",
    "trigger.event.normalized_self_attack",
    "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def source_condition():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    return fixed_event_subscription_condition(tuple(
        FixedEventSubscription(event, {"field": "card", "op": "eq", "value": "$source.ref"})
        for event in ("creature.attacks", "creature.dies")
    ))


def _opponent_mode(mode, *instructions):
    return {
        "groups": [{"id": f"{mode}_target_1", "zones": ["player"], "categories": ["player"],
                    "count": 1, "player_relation": "opponent"}],
        "effects": [{MARKER_FIELD: 2, **instruction} for instruction in instructions],
        "mechanics": [MECHANIC, "cr-115-targets"],
    }


def mode_effect_spec(mode_id: str) -> dict[str, object]:
    return {
        "op": "move_if_in_zone",
        MARKER_FIELD: 1,
        "mode": mode_id,
    }


def target_schema() -> dict[str, object]:
    return {
        "mode_count": 1,
        "min_modes": 1,
        "max_modes": 3,
        "globally_distinct": True,
        "modes": {
            "mode_1": _opponent_mode(
                "mode_1",
                {"op": "draw", "player": "$target.0", "count": 3, "private": True},
                {"op": "discard_random_cards", "actor": "$controller", "players": ["$target.0"], "count": 3},
            ),
            "mode_2": _opponent_mode(
                "mode_2",
                {"op": MODE_2_OPERATION, "schema_version": 1, "player": "$target.0", "stage": "choose"},
            ),
            "mode_3": _opponent_mode(
                "mode_3",
                {"op": "damage", "source": "$source", "target": "$target.0",
                 "amount": {"hand_size_of": "$target.0"}},
            ),
        },
    }


def distinct_opponent_modes_match(schema):
    """This is the sole supported globally distinct, nonrepeating modal shape."""
    if not isinstance(schema, Mapping) or schema.get("globally_distinct") is not True:
        return False
    modes = schema.get("modes")
    return (isinstance(modes, Mapping) and tuple(modes) == ("mode_1", "mode_2", "mode_3")
            and stable_json(thaw_value(schema)) == stable_json(target_schema()))


def distinct_opponent_program_dependencies(program):
    """Require the whole event pair, source and ordered results even without annotations."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    schema = program.target_schema
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    marked = (MECHANIC in program.coverage or program.provenance.get("template_id") == TEMPLATE
              or any(capability in program.capability_dependencies for capability in DEPENDENCIES[:4]))
    if not marked and isinstance(modes, Mapping):
        marked = any(
            isinstance(mode, Mapping) and isinstance(mode.get("effects"), (tuple, list))
            and any(isinstance(effect, Mapping) and (MARKER_FIELD in effect or effect.get("op") == MODE_2_OPERATION)
                    for effect in mode["effects"]) for mode in modes.values()
        )
    if not marked:
        return ()
    required_coverage = {MECHANIC, "fixed-nonrepeating-modal", "fixed_multi_event_subscription",
                         CURRENT_ABILITY_FRAGMENT_COVERAGE}
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or not program.ability_id.startswith("trigger:")
            or stable_json(thaw_value(program.event_condition)) != stable_json(source_condition())
            or not required_coverage.issubset(program.coverage)
            or not distinct_opponent_modes_match(schema)
            or program.effects or program.handlers or program.trigger_limit is not None
            or program.cost_schema is not None):
        raise ValueError("Distinct opponent modes require both source events and every printed branch")
    return DEPENDENCIES


def validate_mode_targets(
    host,
    controller: str,
    selected_modes: Sequence[str],
    targets_by_mode: Mapping[str, str],
) -> tuple[tuple[str, str], ...]:
    """Validate Balor's CR 115.3 distinct-opponent modal target contract."""
    if not selected_modes:
        raise ValueError("Balor requires at least one chosen mode")
    valid_modes = ("mode_1", "mode_2", "mode_3")
    seen_modes: set[str] = set()
    seen_players: set[str] = set()
    from ..team import TeamLedger

    ledger = TeamLedger.read(host.state)
    ordered: list[tuple[str, str]] = []
    for mode_id in selected_modes:
        if mode_id not in valid_modes:
            raise ValueError(f"Unknown Balor mode: {mode_id}")
        if mode_id in seen_modes:
            raise ValueError(f"Duplicate Balor mode: {mode_id}")
        seen_modes.add(mode_id)
        opp = targets_by_mode.get(mode_id)
        if type(opp) is not str or opp not in host.active_seats or not ledger.are_opponents(controller, opp):
            raise ValueError(f"Balor mode {mode_id} must target an active opponent")
        if opp in seen_players:
            raise ValueError(f"Each Balor mode must target a different player (duplicate: {opp})")
        seen_players.add(opp)
        ordered.append((mode_id, opp))
    # Preserve printed mode order (CR 608.2c).
    order_index = {m: i for i, m in enumerate(valid_modes)}
    ordered.sort(key=lambda pair: order_index[pair[0]])
    return tuple(ordered)


def execute_balor_mode_1(host, opponent: str, *, seed_tag: str, source_ref: str | None = None) -> dict[str, Any]:
    """Target opponent draws three cards, then discards three cards at random."""
    if opponent not in host.active_seats:
        return {"drawn": (), "discarded": ()}
    before_hand = list(host.state.players[opponent].zones["hand"])
    host.draw(opponent, 3, reason="Balor")
    after_hand = list(host.state.players[opponent].zones["hand"])
    drawn = tuple(
        host.state.cards[oid].ref for oid in after_hand
        if oid not in set(before_hand) and oid in host.state.cards
    )
    if not after_hand:
        return {"drawn": drawn, "discarded": ()}
    rows = [
        {"object_id": oid, "logical_object_id": host.state.cards[oid].logical_object_id, "ref": host.state.cards[oid].ref}
        for oid in after_hand
        if oid in host.state.cards
    ]
    discard_count = min(3, len(rows))
    chosen_rows = sample_identity_rows(
        rows,
        discard_count,
        seed=int(getattr(host.state, "seed", 0) or 0),
        instruction_key=seed_tag,
        namespace="balor-random-discard",
        seat=opponent,
    )
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_cards_simultaneously(
        [(row["object_id"], "graveyard") for row in chosen_rows],
        reason="discard at random (Balor)",
    )
    discarded = tuple(row["ref"] for row in chosen_rows)
    return {"drawn": drawn, "discarded": discarded}


def nontoken_artifacts_for(host, opponent: str) -> tuple[str, ...]:
    refs: list[str] = []
    for oid in sorted(host.state.players[opponent].zones["battlefield"]):
        card = host.state.cards.get(oid)
        if card is None or card.zone != "battlefield" or card.phased_out or card.controller != opponent:
            continue
        if getattr(card, "is_token", False):
            continue
        effective = host._effective_card_data(card)
        types = host._type_parts(str(effective.get("type_line") or ""))[0]
        if "artifact" in types:
            refs.append(card.ref)
    return tuple(refs)


def execute_balor_mode_2(host, opponent: str, chosen_ref: str | None) -> str | None:
    """Target opponent sacrifices a nontoken artifact of their choice."""
    if opponent not in host.active_seats:
        return None
    legal = nontoken_artifacts_for(host, opponent)
    if not legal:
        return None
    if type(chosen_ref) is not str or chosen_ref not in set(legal):
        raise GameRuleError(f"Chosen card is not a nontoken artifact controlled by {opponent}: {chosen_ref}")
    target_card = next(
        c for c in host.state.cards.values()
        if c.ref == chosen_ref and c.zone == "battlefield" and c.controller == opponent
    )
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_card(
        target_card.object_id,
        "graveyard",
        reason="sacrifice nontoken artifact (Balor)",
    )
    return chosen_ref


def execute_balor_mode_3(host, item, opponent: str) -> int:
    """Balor deals damage to target opponent equal to the number of cards in their hand."""
    if opponent not in host.active_seats:
        return 0
    amount = len(host.state.players[opponent].zones["hand"])
    if amount <= 0:
        return 0
    source_ref = getattr(item, "source_ref", None) or ""
    if not source_ref and getattr(item, "card_object_id", None) in host.state.cards:
        source_ref = host.state.cards[item.card_object_id].ref
    from ..effect_runtime.damage_life_and_turns import _apply_damage

    return _apply_damage(
        host,
        {
            "op": "damage",
            "source": source_ref,
            "target": opponent,
            "amount": amount,
        },
        actor=item.controller,
        operation="damage",
        reason="Balor",
    )


def _bind_opponent_instruction(host, item, data):
    """Bind one announced slot after revalidation, before normal typed dispatch."""
    from ..discard_effect_origin import bind_discard_effect_origin
    from ..targets import mode_effects

    # Each chosen mode has one mandatory target. CR 608.2b keeps an illegal
    # slot empty, so neither a subsequent mode nor the controller inherits it.
    if (len(item.targets) != len(item.modes)
            or all(stable_json(data) != stable_json(expected)
                   for expected in mode_effects(target_schema(), item.modes))):
        raise GameRuleError("Invalid distinct-opponent mode instruction or announcement")
    del data[MARKER_FIELD]
    if data["op"] == "discard_random_cards":
        reference, = data["players"]
    else:
        reference = data.get("target") or data["player"]
    opponent = host._semantic_value(reference, item)
    if opponent is None or opponent not in host.active_seats:
        return None
    if data["op"] == "damage":
        data["amount"] = len(host.state.players[opponent].zones["hand"])
        if not data["amount"]:
            return None
    effect = host._semantic_value(data, item)
    return bind_discard_effect_origin(host.state, item, effect)


def execute_balor_mode(host, item, raw_effect: Mapping[str, object], *, instruction_pointer: int):
    data = thaw_value(raw_effect)
    if data.get(MARKER_FIELD) == 2:
        return _bind_opponent_instruction(host, item, data)
    # Retain the v1 reader for already serialized single-target instructions.
    if type(data.get(MARKER_FIELD)) is not int or data.get(MARKER_FIELD) != 1 or data.get("op") != "move_if_in_zone":
        raise GameRuleError("Malformed Balor mode instruction")
    mode_id = data.get("mode")
    if len(item.targets) != 1 or type(item.targets[0]) is not str:
        return None
    opponent = item.targets[0]
    if mode_id == "mode_1":
        seed_tag = f"balor:{item.ref}:{instruction_pointer}:{opponent}"
        execute_balor_mode_1(host, opponent, seed_tag=seed_tag, source_ref=getattr(item, "source_ref", None))
        return None
    if mode_id == "mode_3":
        execute_balor_mode_3(host, item, opponent)
        return None
    raise GameRuleError(f"Unsupported Balor direct mode: {mode_id}")
