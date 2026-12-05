from __future__ import annotations

"""Typed ordinary Storm trigger discovery and immutable copy specification."""

import copy
from typing import Any, Mapping, Protocol

from .ability_fragments import (
    AbilityFragmentError,
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
)
from .model import CardInstance, StackItem
from .native_rules import native
from .replacement.immutable import thaw_value
from .semantic_runtime.ability_fragments import fragments_from_descriptors
from .errors import StateInvariantError


STORM_SEMANTIC_KEY = "builtin:storm"
from .replicate_model import REPLICATE_SEMANTIC_KEY
from .conspire_model import CONSPIRE_SEMANTIC_KEY
from .declared_cast_cost_model import declared_cost_copy_fields
from .casualty_model import CASUALTY_SEMANTIC_KEY
from .semantic_runtime.commander_cast_copies import COMMANDER_CAST_COPY_KEY
from .rules.paid_sacrifice_copy import SEMANTIC_KEY as PAID_SACRIFICE_COPY_KEY
SPELL_COPY_TRIGGER_KEYS = frozenset({STORM_SEMANTIC_KEY, REPLICATE_SEMANTIC_KEY, CONSPIRE_SEMANTIC_KEY, CASUALTY_SEMANTIC_KEY, COMMANDER_CAST_COPY_KEY, PAID_SACRIFICE_COPY_KEY})


class StormHost(Protocol):
    state: Any
    semantics: Any
    seats: list[str]

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _current_turn_history(self, kind: str) -> tuple[Any, ...]: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...

    def _stack_target_schema(
        self, item: StackItem, program: Any
    ) -> Mapping[str, Any] | None: ...


def _selected_face_id(record: Any, card: CardInstance) -> str:
    if card.active_face:
        return str(card.active_face)
    if record.faces:
        return str(record.faces[0].get("name") or "front")
    return "front"


def compiled_storm_specs(
    host: StormHost,
    card: CardInstance,
) -> tuple[SpellCastKeywordTriggerSpec, ...]:
    """Return every trusted ordinary Storm instance on the cast face."""

    record = host.card_record(card)
    if record is None:
        return ()
    expected_face = _selected_face_id(record, card)
    result: list[SpellCastKeywordTriggerSpec] = []
    for program in host.semantics.programs_for_oracle(
        record.oracle_id,
        active_zone="stack",
    ):
        if not host.semantic_program_is_current_trusted(program):
            continue
        if str(program.provenance.get("face_id") or "") != expected_face:
            continue
        result.extend(
            fragment
            for fragment in fragments_from_descriptors(program.handlers)
            if isinstance(fragment, SpellCastKeywordTriggerSpec)
            and fragment.kind is SpellCastKeywordTriggerKind.STORM
        )
    return tuple(result)


def prior_storm_spell_count(host: StormHost) -> int:
    """Snapshot spells cast before the current cast becomes observable."""

    if host.state.turn_history is not None:
        return len(host._current_turn_history("spell_cast"))
    return sum(
        event.code == "stack.cast"
        and event.turn_sequence == host.state.turn_sequence
        for event in host.state.events
    )


def spell_copy_template(host, spell, program, *, retained_source=None):
    """Lock the source spell and choices for a represented copy-on-cast trigger."""

    target_groups = copy.deepcopy(dict(spell.context.get("target_groups") or {}))
    target_snapshots = copy.deepcopy(
        dict(spell.context.get("target_snapshots") or {})
    )
    from .rules.casting.spell_text import CAST_TEXT_COPY_CHARACTERISTICS, cast_text_copy_fields
    text = cast_text_copy_fields(spell.context)
    if retained_source is not None:
        text[CAST_TEXT_COPY_CHARACTERISTICS] = thaw_value(retained_source.characteristics)
    elif text:
        card = host.state.cards.get(spell.card_object_id)
        if card is None or card.zone != "stack":
            raise StateInvariantError("Composed spell copy lost its original casting characteristics")
        text[CAST_TEXT_COPY_CHARACTERISTICS] = host._spell_copy_characteristics(card)
    return {
        "label": spell.label,
        **declared_cost_copy_fields(spell.context),
        **text,
        "source_spell_ref": spell.ref,
        "controller": spell.controller,
        "card_object_id": spell.card_object_id,
        "semantic_key": spell.semantic_key,
        "targets": copy.deepcopy(spell.targets),
        "modes": copy.deepcopy(spell.modes),
        "x_value": spell.x_value,
        "default_destination": spell.default_destination,
        "referred_object_ids": copy.deepcopy(spell.referred_object_ids),
        "target_groups": target_groups,
        "target_snapshots": target_snapshots,
        "target_schema": copy.deepcopy(
            thaw_value(retained_source.target_schema) if retained_source is not None
            else host._stack_target_schema(spell, program)
        ),
    }


def sacrifice_cast_copy_trigger_items(host, *, spell, card, program, committed_costs):
    """Collect the copy triggers produced by committed creature sacrifice costs."""
    from .casualty import casualty_trigger_items
    from .rules.paid_sacrifice_copy import paid_sacrifice_copy_trigger_items

    return (
        *casualty_trigger_items(host, spell=spell, card=card, program=program),
        *paid_sacrifice_copy_trigger_items(
            host, spell=spell, card=card, program=program, committed_costs=committed_costs,
        ),
    )


def _command_storm_specs(host, spell, card):
    from .emblem_program_model import EMBLEM_PROGRAM_ANNOTATION, command_storm_program_dependencies
    from .emblem_programs import command_emblem_programs
    from .semantic_runtime.command_storm_grants import COMMAND_STORM_CAPABILITY, command_storm_fragment

    player = getattr(host.state, "players", {}).get(spell.controller)
    if player is None:
        return ()
    providers = []
    for object_id in player.zones.get("command", ()):
        source = host.state.cards.get(object_id)
        if (source is None or source.object_kind != "emblem" or EMBLEM_PROGRAM_ANNOTATION not in source.annotations
                or source.controller != spell.controller):
            continue
        declared = source.annotations[EMBLEM_PROGRAM_ANNOTATION].get("abilities", ())
        if any(COMMAND_STORM_CAPABILITY in ability.get("capabilities", ()) for ability in declared):
            providers.append(source)
    if not providers:
        return ()
    types, _subtypes, _supertypes = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if not native.qualifies_for_command_storm(sorted(types)):
        return ()
    return tuple(command_storm_fragment() for source in providers
                 for program in command_emblem_programs(host.semantics, source, program_is_trusted=host.semantic_program_is_current_trusted)
                 if COMMAND_STORM_CAPABILITY in command_storm_program_dependencies(program))


def storm_trigger_items(
    host: StormHost,
    *,
    spell: StackItem,
    card: CardInstance,
    program: Any,
    prior_spell_count: int,
) -> tuple[StackItem, ...]:
    """Create one APNAP-placeable occurrence per typed Storm instance."""

    if type(prior_spell_count) is not int or prior_spell_count < 0:
        raise StateInvariantError("Storm prior-spell count is malformed")
    specs = (*compiled_storm_specs(host, card), *_command_storm_specs(host, spell, card))
    if not specs:
        return ()
    template = spell_copy_template(host, spell, program)
    result = []
    for index, spec in enumerate(specs, start=1):
        ref = host._next_ref("S")
        result.append(
            StackItem(
                stack_id=host._stable_runtime_id("stack", ref),
                ref=ref,
                kind="triggered_ability",
                controller=spell.controller,
                label=f"{spell.label} — Storm",
                source_object_id=card.object_id,
                semantic_key=STORM_SEMANTIC_KEY,
                visibility=list(host.seats),
                context={
                    "copy_count": prior_spell_count,
                    "copy_template": copy.deepcopy(template),
                    "storm_instance": index,
                    "storm_spec": spec.to_dict(),
                },
            )
        )
    return tuple(result)


def validated_storm_trigger(
    item: StackItem,
) -> tuple[int, dict[str, Any]]:
    """Validate a current typed Storm occurrence or its exact legacy shape."""

    if item.semantic_key != STORM_SEMANTIC_KEY:
        raise StateInvariantError("Storm owner received another stack item")
    count = item.context.get("copy_count")
    template = item.context.get("copy_template")
    if type(count) is not int or count < 0:
        raise StateInvariantError("Storm copy count is malformed")
    if not isinstance(template, Mapping):
        raise StateInvariantError("Storm copy template is malformed")

    has_spec = "storm_spec" in item.context
    has_instance = "storm_instance" in item.context
    if has_spec != has_instance:
        raise StateInvariantError("Storm trigger version is malformed")
    if has_spec:
        try:
            spec = SpellCastKeywordTriggerSpec.from_dict(
                item.context.get("storm_spec") or {}
            )
        except (AbilityFragmentError, TypeError, ValueError) as exc:
            raise StateInvariantError(
                "Storm trigger descriptor is malformed"
            ) from exc
        if spec.kind is not SpellCastKeywordTriggerKind.STORM:
            raise StateInvariantError("Storm trigger descriptor changed kind")
        instance = item.context.get("storm_instance")
        if type(instance) is not int or instance <= 0:
            raise StateInvariantError("Storm trigger instance is malformed")
    return count, copy.deepcopy(dict(template))


def validated_spell_copy_trigger(item, host=None):
    if item.semantic_key == PAID_SACRIFICE_COPY_KEY:
        from .rules.paid_sacrifice_copy import validated_paid_sacrifice_copy_trigger
        return validated_paid_sacrifice_copy_trigger(item)
    if item.semantic_key == COMMANDER_CAST_COPY_KEY:
        from .commander_cast_copies import validated_commander_cast_copy_trigger
        if host is None:
            raise StateInvariantError('Commander-cast copy resolution requires authoritative state')
        return validated_commander_cast_copy_trigger(host, item)
    if item.semantic_key == CASUALTY_SEMANTIC_KEY:
        from .casualty import validated_casualty_trigger
        return validated_casualty_trigger(item)
    if item.semantic_key == CONSPIRE_SEMANTIC_KEY:
        from .conspire import validated_conspire_trigger
        return validated_conspire_trigger(item)
    if item.semantic_key == REPLICATE_SEMANTIC_KEY:
        from .replicate import validated_replicate_trigger
        return validated_replicate_trigger(item)
    return validated_storm_trigger(item)


__all__ = [
    "STORM_SEMANTIC_KEY",
    "compiled_storm_specs",
    "prior_storm_spell_count",
    "storm_trigger_items",
    "validated_storm_trigger",
]
