"""Controller-bound instant timing for temporary spell and creature-card play."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from ..cast_timing import CastTimingPermission, type_line_has_card_type
from ..entry_designations import (
    CHOSEN_CREATURE_TYPE_TARGET_PREDICATE, ENTRY_DESIGNATION_CAPABILITY, EntryDesignationKind, validate_designation,
)
from ..maximum_hand_size import collect_game_rule_effects
from ..temporary_cast_rule_model import ResolvedNextTurnSorceryTiming
from ..errors import GameRuleError
from .rdup_5_common import is_closed_node_capabilities_program, single_effect_node_capabilities
from .scope_store_common import decode_enum_scopes, load_turn_scopes, store_turn_scopes


TEMPORARY_CAST_TIMING_OPERATION = "grant_cast_permission"
TEMPORARY_CAST_TIMING_FIELD = "temporary_cast_timing"
TEMPORARY_CAST_TIMING_CAPABILITY = "timing.cast.temporary_controller_permission"
NEXT_CREATURE_CARD_TIMING_CAPABILITY = "timing.play.next_creature_card"
NEXT_TURN_SORCERY_TIMING_CAPABILITY = "timing.cast.sorcery_until_controller_next_turn"
NEXT_TURN_SORCERY_TIMING_VERSION = 2
CHOSEN_TYPE_TIMING_VERSION = 3
TEMPORARY_CAST_TIMING_MECHANIC = "temporary-controller-cast-timing"


class TemporaryCastTimingScope(StrEnum):
    SPELLS = "spells"
    CREATURE_SPELLS = "creature_spells"
    SORCERY_SPELLS = "sorcery_spells"
    NEXT_SORCERY = "next_sorcery"
    NEXT_CREATURE_CARD = "next_creature_card"
    NEXT_CHOSEN_TYPE = "next_chosen_type"

    def matches(self, type_line: str, *, physical_card: bool = True) -> bool:
        if self is self.NEXT_CHOSEN_TYPE:
            raise ValueError("Chosen-type timing requires its resolved creature type")
        if self is self.NEXT_CREATURE_CARD:
            return physical_card and type_line_has_card_type(type_line, "creature")
        if type_line_has_card_type(type_line, "land"):
            return False
        if self is self.SPELLS:
            return True
        card_type = "creature" if self is self.CREATURE_SPELLS else "sorcery"
        return type_line_has_card_type(type_line, card_type)


@dataclass(frozen=True, slots=True)
class ChosenTypeTiming:
    """One turn-bound permission, independent of the source after resolution."""

    subtype: str

    def __post_init__(self):
        validate_designation(EntryDesignationKind.CREATURE_TYPE, self.subtype)

    @property
    def value(self) -> str:
        return f"{TemporaryCastTimingScope.NEXT_CHOSEN_TYPE.value}:{self.subtype}"

    def matches(self, type_line: str, *, physical_card: bool = True) -> bool:
        from ..characteristic_evaluation import type_parts

        types, subtypes, _ = type_parts(type_line)
        return bool("land" not in types and types & {"creature", "kindred"} and self.subtype in subtypes)


def chosen_type_timing_profile_blocker(effects, profile):
    """Restrict the bound subtype permission, preserving the other timing scopes."""
    if profile != "commander_review" and any(
        effect.get("op") == TEMPORARY_CAST_TIMING_OPERATION
        and effect.get(TEMPORARY_CAST_TIMING_FIELD) == TemporaryCastTimingScope.NEXT_CHOSEN_TYPE.value
        for effect in effects
    ):
        return f"profile:chosen_type_timing:{profile}"
    return None


def chosen_type_timing_instruction(actor="$controller"):
    return {"op": TEMPORARY_CAST_TIMING_OPERATION, "schema_version": CHOSEN_TYPE_TIMING_VERSION,
            "player": actor, TEMPORARY_CAST_TIMING_FIELD: TemporaryCastTimingScope.NEXT_CHOSEN_TYPE.value,
            "predicate": CHOSEN_CREATURE_TYPE_TARGET_PREDICATE}


def _reads_chosen_type(program):
    return any(effect.get("op") == TEMPORARY_CAST_TIMING_OPERATION
               and effect.get(TEMPORARY_CAST_TIMING_FIELD) == TemporaryCastTimingScope.NEXT_CHOSEN_TYPE.value
               for effect in program.effects)


def validate_chosen_type_activation(program):
    """The entry-linked timing scope requires the original tap-only activation."""
    if not _reads_chosen_type(program):
        return
    from ..compiler.activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (program.event != "activate" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.trigger_limit is not None
            or program.target_schema is not None or len(program.handlers) != 1
            or len(program.effects) != 1 or program.effects[0] != chosen_type_timing_instruction()
            or not plain_tap_activation_price_is_closed(program.cost_schema)):
        raise ValueError("The chosen type needs one tap-only battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (program.ability_id != f"ability:{ability.ability_id}" or ability.builtin_semantic_key != program.key
            or ability.zones != ("battlefield",) or ability.target_schema is not None
            or not ability.compiled_cost or not ability.tap_source or ability.mana_ability
            or ability.sorcery_speed or ability.activation_conditions or ability.activation_limit is not None
            or not plain_tap_activation_price_is_closed(activated_ability_cost(ability))):
        raise ValueError("Chosen-type timing lost its original activation catalog or tap price")


def chosen_type_pair_blockers(abilities):
    """Require a single writer and reader on each consuming face only."""
    from ..entry_designations import ENTRY_DESIGNATION_HANDLER_ID

    readers = [(p.oracle_id, p.provenance.get("face_id")) for p in abilities if _reads_chosen_type(p)]
    for key in readers:
        writers = [
            p for p in abilities if (p.oracle_id, p.provenance.get("face_id")) == key
            and ENTRY_DESIGNATION_CAPABILITY in p.capability_dependencies
            and len(p.handlers) == 1 and p.handlers[0].get("handler_id") == ENTRY_DESIGNATION_HANDLER_ID
            and p.handlers[0].get("designation") == "creature_type"
        ]
        if not key[0] or not key[1] or readers.count(key) != 1 or len(writers) != 1:
            return ("runtime_chosen_type_timing:incomplete_pair",)
    return ()


def temporary_cast_timing_effect_scope(effect, *, actor="$controller") -> TemporaryCastTimingScope:
    if (isinstance(effect, Mapping) and type(effect.get("schema_version")) is int
            and effect == chosen_type_timing_instruction(actor)):
        return TemporaryCastTimingScope.NEXT_CHOSEN_TYPE
    if (not isinstance(effect, Mapping)
            or set(effect) != {"op", "schema_version", "player", TEMPORARY_CAST_TIMING_FIELD}
            or effect["op"] != TEMPORARY_CAST_TIMING_OPERATION
            or type(effect["schema_version"]) is not int
            or effect["schema_version"] not in {1, NEXT_TURN_SORCERY_TIMING_VERSION}
            or effect["player"] != actor or type(effect[TEMPORARY_CAST_TIMING_FIELD]) is not str):
        raise ValueError("Temporary cast timing requires a closed controller result")
    scope = TemporaryCastTimingScope(effect[TEMPORARY_CAST_TIMING_FIELD])
    if scope is TemporaryCastTimingScope.NEXT_CHOSEN_TYPE:
        raise ValueError("A chosen-type permission requires the source designation predicate")
    if effect["schema_version"] == NEXT_TURN_SORCERY_TIMING_VERSION and scope is not TemporaryCastTimingScope.SORCERY_SPELLS:
        raise ValueError("Next-turn flash timing requires the exact sorcery-only scope")
    return scope


def temporary_cast_timing_payload_dependencies(effect):
    scope = temporary_cast_timing_effect_scope(effect)
    if effect["schema_version"] == NEXT_TURN_SORCERY_TIMING_VERSION:
        from ..next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY

        return (TEMPORARY_CAST_TIMING_CAPABILITY, NEXT_TURN_EFFECT_CAPABILITY, NEXT_TURN_SORCERY_TIMING_CAPABILITY)
    if scope is TemporaryCastTimingScope.NEXT_CHOSEN_TYPE:
        return (TEMPORARY_CAST_TIMING_CAPABILITY, ENTRY_DESIGNATION_CAPABILITY)
    if scope is TemporaryCastTimingScope.NEXT_CREATURE_CARD:
        return (TEMPORARY_CAST_TIMING_CAPABILITY, NEXT_CREATURE_CARD_TIMING_CAPABILITY)
    return (TEMPORARY_CAST_TIMING_CAPABILITY,)


def temporary_cast_timing_node_capabilities(*, effects, target_schema, mechanic_ids, **_unused):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=TEMPORARY_CAST_TIMING_MECHANIC,
        payload_dependencies_fn=temporary_cast_timing_payload_dependencies,
    )


def is_closed_temporary_cast_timing_program(program):
    return is_closed_node_capabilities_program(temporary_cast_timing_node_capabilities, program)


def _decode_timing_scope(key: str) -> TemporaryCastTimingScope | ChosenTypeTiming:
    prefix = TemporaryCastTimingScope.NEXT_CHOSEN_TYPE.value + ":"
    if key.startswith(prefix):
        return ChosenTypeTiming(key.removeprefix(prefix))
    scope = TemporaryCastTimingScope(key)
    if scope is TemporaryCastTimingScope.NEXT_CHOSEN_TYPE:
        raise ValueError("A temporary timing window cannot contain an unbound type")
    return scope


def _decode_timing_scopes(raw) -> tuple[TemporaryCastTimingScope | ChosenTypeTiming, ...]:
    return decode_enum_scopes(raw, _decode_timing_scope,
                              error_message="Temporary cast timing scopes must be canonical",
                              require_sorted=True, require_unique=True)


def _resolved_type_timing(host, effect, actor):
    from ..designation_prevention import source_entry_designation_value
    from .scope_store_common import resolving_stack_item

    source, item = resolving_stack_item(host, effect)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.controller != actor or item.targets or item.context.get("currently_resolving") is not True
            or item.source_object_id != source.object_id or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not is_closed_temporary_cast_timing_program(program)
            or program.effects[0] != chosen_type_timing_instruction()):
        raise ValueError("Chosen-type timing requires the original resolving activation")
    choice = source_entry_designation_value(item, EntryDesignationKind.CREATURE_TYPE)
    return ChosenTypeTiming(choice) if choice is not None else None


def has_next_creature_card_timing(stats, turn_sequence) -> bool:
    return TemporaryCastTimingScope.NEXT_CREATURE_CARD in load_turn_scopes(
        stats, turn_sequence, field=TEMPORARY_CAST_TIMING_FIELD,
        window_error="Temporary cast timing window is malformed", decode_scopes=_decode_timing_scopes,
    )


def expire_temporary_cast_timing(stats):
    stats.pop(TEMPORARY_CAST_TIMING_FIELD, None)


def _grant_next_turn_sorcery_timing(host, effect, actor):
    from ..continuous_effect_state import commit_continuous_effect, resolution_effect_source

    source = resolution_effect_source(host, effect)
    timing = ResolvedNextTurnSorceryTiming(
        host._next_ref("CT"), source.object_id or source.stack_ref, host._next_zone_timestamp(), actor,
    )
    commit_continuous_effect(host.state, timing)


def apply_temporary_cast_timing(host, effect, *, actor, reason):
    if actor not in host.active_seats:
        raise GameRuleError("Temporary cast timing requires the active ability controller")
    stats = host.state.players[actor].stats
    turn_sequence = host.state.turn_sequence
    try:
        scope = temporary_cast_timing_effect_scope(
            {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}, actor=actor,
        )
        if effect["schema_version"] == NEXT_TURN_SORCERY_TIMING_VERSION:
            _grant_next_turn_sorcery_timing(host, effect, actor)
        else:
            if scope is TemporaryCastTimingScope.NEXT_CHOSEN_TYPE:
                scope = _resolved_type_timing(host, effect, actor)
                if scope is None:
                    return True
            active = load_turn_scopes(stats, turn_sequence, field=TEMPORARY_CAST_TIMING_FIELD,
                                      window_error="Temporary cast timing window is malformed",
                                      decode_scopes=_decode_timing_scopes)
            store_turn_scopes(stats, turn_sequence, (*active, scope), field=TEMPORARY_CAST_TIMING_FIELD,
                              deduplicate=True)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(actor, "permission.temporary_cast_timing", f"{actor} gains a temporary casting timing permission.",
              {"player": actor, "scope": scope.value, "reason": reason}, importance=1, changed_players=[actor])
    return True


def temporary_cast_timing_permissions(host, actor, card, *, face=None) -> tuple[CastTimingPermission, ...]:
    scopes = load_turn_scopes(host.state.players[actor].stats, host.state.turn_sequence,
                              field=TEMPORARY_CAST_TIMING_FIELD,
                              window_error="Temporary cast timing window is malformed",
                              decode_scopes=_decode_timing_scopes)
    if any(
        entry.kind == "next_turn_sorcery_timing" and entry.spec.controller == actor
        for entry in collect_game_rule_effects(getattr(host.state, "continuous_effects", None) or ())
    ):
        scopes += (TemporaryCastTimingScope.SORCERY_SPELLS,)
    if not scopes:
        return ()
    data = face if face is not None else host._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    if any(scope.matches(type_line, physical_card=card.object_kind == "card") for scope in scopes):
        return (CastTimingPermission(),)
    return ()


def consume_temporary_play_timing(stats, turn_sequence, *, type_line, object_kind):
    scopes = load_turn_scopes(stats, turn_sequence, field=TEMPORARY_CAST_TIMING_FIELD,
                              window_error="Temporary cast timing window is malformed",
                              decode_scopes=_decode_timing_scopes)
    one_shot = {TemporaryCastTimingScope.NEXT_SORCERY, TemporaryCastTimingScope.NEXT_CREATURE_CARD}
    remaining = tuple(scope for scope in scopes if not (
        (isinstance(scope, ChosenTypeTiming) or scope in one_shot)
        and scope.matches(type_line, physical_card=object_kind == "card")
    ))
    if remaining != scopes:
        store_turn_scopes(stats, turn_sequence, remaining, field=TEMPORARY_CAST_TIMING_FIELD, deduplicate=True)
