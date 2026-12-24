"""Prove the closed rules scope of a demonstrated return-and-recast interval."""

from .color_set_mana_abilities import COLOR_SET_MANA_HANDLER_ID
from .loop_rule_closure import fixed_loop_activation
from .permissions import current_turn_controller
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD


def certify_bounce_recast(host, seat, outcome, mode) -> bool:
    state = host.state
    if (state.active_player != seat or state.step != "main" or state.stack or state.annotations
            or state.continuous_effects or state.delayed_triggers or state.pending_trigger_batches or state.soulbond_pairs
            or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())
            or state.players[seat].stats.get("reversible_mana_activations")):
        return False
    cards = {card.ref: card for card in state.cards.values()}
    source, alternate, trigger = (cards.get(ref) for ref in (outcome.source, outcome.alternate, outcome.trigger_source))
    if (source is None or alternate is None or trigger is None or source.tapped
            or (source.zone, alternate.zone, trigger.zone) != ("battlefield", "hand", "battlefield")
            or any(card.owner != seat or card.controller != seat for card in (source, alternate, trigger))):
        return False
    cast_types = set()
    for card in (source, alternate):
        record = host.card_record(card)
        if record is None or record.faces or record.mana_cost != "{0}" or card.is_commander:
            return False
        effective = host._effective_card_data(card)
        types = set(host._type_parts(effective["type_line"])[0])
        if "artifact" not in types or types & {"instant", "sorcery", "land"}:
            return False
        cast_types.update(types)

    found = set()
    for card in state.cards.values():
        if card.zone in {"outside", "library"}:
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.is_token
                or card.attachments or card.attached_to
                or any(
                    key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                    for key, value in card.annotations.items()
                    if key != CAST_COST_PROVENANCE_FIELD
                )
                or card.permanent_composition is not None
                or card.shared_type_doors is not None or card.temporary_keywords or card.marked_damage or card.counters
                or card.deathtouch_damage or card.object_kind != "card"):
            return False
        recurrent = card is source or card is alternate
        zones = {card.zone, "all", *({"hand", "battlefield", "playable", "stack"} if recurrent else ())}
        for program in host.semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone not in zones or program.event == "step.begin":
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if not recurrent and fixed_loop_activation(program):
                continue
            if card is source and _known_mana_program(program, outcome.mana_ability):
                found.add("mana")
                continue
            if card is trigger and program.key == outcome.trigger_program:
                if not _known_bounce_program(program, mode):
                    return False
                found.add("bounce")
                continue
            if program.event == "spell.cast" and _excludes_types(program.event_condition, cast_types):
                continue
            return False
    return found == {"mana", "bounce"}


def _known_mana_program(program, ability_id) -> bool:
    if (program.event != "activate" or program.active_zone != "battlefield" or program.effects
            or program.event_condition or program.target_schema
            or {row.get("handler_id") for row in program.handlers} != {COLOR_SET_MANA_HANDLER_ID, "activation.catalog.pinned.v1"}
            or len(program.handlers) != 2):
        return False
    catalog = next(row["ability"] for row in program.handlers if row["handler_id"] == "activation.catalog.pinned.v1")
    cost = program.cost_schema or {}
    return (cost.get("tap_source") is True and cost.get("mana") == catalog.get("mana")
            and not any(value for key, value in cost.items() if key not in {"text", "tap_source", "mana"})
            and catalog.get("ability_id") == ability_id and catalog.get("tap_source") is True
            and catalog.get("mana_ability") is True and not any(catalog.get("mana", {}).values())
            and not any(catalog.get(key) for key in (
                "mana_spend_restriction", "activation_conditions", "activation_limit", "choices",
                "life_payment", "energy_payment", "sacrifice_source", "exile_source", "discard_source",
                "target_schema", "mana_cost_options", "uncompiled_costs",
            )))


def _known_bounce_program(program, mode) -> bool:
    schema = program.target_schema or {}
    selected = schema.get("modes", {}).get(mode, {})
    groups = selected.get("groups", ())
    return (program.event == "spell.cast" and not program.effects and not program.handlers and not program.cost_schema
            and program.event_condition == {"field": "controller", "op": "eq", "value": "$source.controller"}
            and selected.get("effects") == [{"op": "bounce", "card": "$target.0"}]
            and len(groups) == 1 and {key: value for key, value in groups[0].items() if key != "id"} == {
                "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_none": ["land"],
            })


def _excludes_types(condition, cast_types) -> bool:
    if not isinstance(condition, dict):
        return False
    clauses = condition.get("all", (condition,))
    return any(isinstance(clause, dict) and clause.get("field") == "types" and clause.get("op") == "contains_any"
               and isinstance(clause.get("value"), list) and bool(clause["value"])
               and cast_types.isdisjoint(clause["value"]) for clause in clauses)
