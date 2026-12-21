"""Command the Dreadhorde: self-damage equal to total MV of graveyard targets, return under your control."""

from __future__ import annotations

from collections.abc import Mapping

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY, AnnouncedTargetCardinality


CAPABILITY = "zone.return.mass_graveyard_targets_with_self_damage"
MECHANIC = "command-the-dreadhorde-reanimate-damage"
MARKER_FIELD = "command_the_dreadhorde_version"
DEPENDENCIES = (
    CAPABILITY,
    ANY_NUMBER_TARGET_CAPABILITY,
    "target.revalidate_resolution",
    "damage.source.stack_current_or_lki",
    "damage.amount.positive",
    "damage.result.player_life",
    "zone.change.destination_replacement",
)


def target_schema() -> dict[str, object]:
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "types_any": ["creature", "planeswalker"],
        "count_parameter": AnnouncedTargetCardinality(
            selection="up_to", parameter="any_number", schema_version=2,
        ).to_dict(),
    }


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def mass_return_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers, program.target_schema), MARKER_FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.cost_schema is not None
            or program.event_condition is not None or program.handlers or MECHANIC not in program.coverage
            or thaw_value(program.target_schema) != target_schema()
            or type(program.target_schema["count_parameter"]["schema_version"]) is not int
            or thaw_value(program.effects) != [effect_spec()]
            or type(program.effects[0][MARKER_FIELD]) is not int):
        raise ValueError("Mass return requires the complete any-number creature or planeswalker graveyard spell")
    return DEPENDENCIES


def _card_mana_value(host, card) -> int:
    data = host._effective_card_data(card)
    mv = data.get("mana_value")
    if mv is None:
        mv = data.get("cmc")
    if mv is None:
        record = host.card_record(card)
        mv = getattr(record, "mana_value", 0) or 0
    return max(0, int(mv))


def _legal_graveyard_targets(host, item) -> list:
    legal = []
    seen: set[str] = set()
    for ref in item.targets:
        if not isinstance(ref, str) or not ref or ref in seen:
            continue
        card = next(
            (c for c in host.state.cards.values() if c.ref == ref),
            None,
        )
        if card is None or card.zone != "graveyard":
            continue
        data = host._effective_card_data(card)
        types = host._type_parts(str(data.get("type_line") or ""))[0]
        if not ({"creature", "planeswalker"} & types):
            continue
        seen.add(ref)
        legal.append(card)
    return legal


def execute_command_the_dreadhorde(host, item, raw_effect: Mapping[str, object], *, instruction_pointer: int):
    data = thaw_value(raw_effect)
    if data != effect_spec() or type(data[MARKER_FIELD]) is not int:
        raise GameRuleError("Malformed Command the Dreadhorde instruction")
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Command the Dreadhorde requires its resolving spell")
    controller = item.controller
    if controller not in host.active_seats:
        return None
    legal = _legal_graveyard_targets(host, item)
    if not legal:
        return None
    total_mv = sum(_card_mana_value(host, card) for card in legal)
    # Step 1: deal damage equal to total mana value to controller (CR 120.3a).
    if total_mv > 0:
        from ..effect_runtime.registry import dispatch_effect

        source_card = host.state.cards.get(item.card_object_id) if item.card_object_id else None
        source_ref = source_card.ref if source_card is not None else item.ref
        dispatch_effect(
            host,
            {
                "op": "damage",
                "source": source_ref,
                "target": controller,
                "amount": total_mv,
            },
            actor=controller,
            operation="damage",
            reason="Command the Dreadhorde",
        )
    # Step 2: put all still-legal cards onto the battlefield under your control simultaneously.
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "battlefield") for card in legal if card.zone == "graveyard"],
        reason="Command the Dreadhorde",
        destination_controllers={card.object_id: controller for card in legal if card.zone == "graveyard"},
    )
    return None
