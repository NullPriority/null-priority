from __future__ import annotations

"""Proof of the small public characteristic domain used by a death-return loop."""

from dataclasses import dataclass, replace
from copy import copy
from typing import Any

from .ability_fragments import (
    GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec, StaticComponentSpec, ability_fragment_from_dict,
    canonical_ability_fragments,
)
from .characteristic_read_frames import CharacteristicReadHost, characteristic_read_frame
from .continuous_effects import ContinuousEffect, ContinuousEffectDuration, Layer
from .enchant_spec import LinkedGraveyardCreatureEnchantSpec
from .entry_copy import copiable_oracle_id
from .fixed_mana_abilities import FIXED_MANA_HANDLER_ID
from .rules.nonhuman_undying_anthem import (
    _nonhuman_undying_anthem_fragment, nonhuman_undying_anthem_linkage_blockers,
    nonhuman_undying_anthem_runtime_dependencies,
)
from .rules.saga_chapter_grants import validate_saga_chapter_grant
from .semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID
from .semantic_runtime.attached_continuous import AttachedFixedCharacteristicsHandler
from .semantic_runtime.continuous_components import AddBasicLandTypeHandler, FixedQueryKeywordGrantHandler


@dataclass(frozen=True, slots=True)
class LoopUndyingGrant:
    provider_object_id: str
    trigger_key: str


def _validate_stationary_effect(host: Any, effect: Any, moving: str, *, fixed_statistics: bool = False) -> None:
    if (not isinstance(effect, ContinuousEffect)
            or effect.duration is not ContinuousEffectDuration.ZONE_OBJECT
            or not effect.locked_objects or effect.source_id == moving
            or any(identity.object_id == moving for identity in effect.locked_objects)):
        raise ValueError("A durable characteristic effect could change with the loop incarnation.")
    if effect.layer is Layer.TYPE and all(operation.op in {"add_types", "remove_types"} for operation in effect.operations):
        return
    if fixed_statistics and effect.layer is Layer.POWER_TOUGHNESS and all(
        operation.op == "set_power_toughness" for operation in effect.operations
    ):
        return
    if effect.layer is Layer.ABILITY:
        for operation in effect.operations:
            if operation.op == "add_ability" and operation.value.casefold() == "haste":
                continue
            if operation.op == "add_ability_fragment":
                fragment = ability_fragment_from_dict(operation.value)
                if isinstance(fragment, LinkedGraveyardCreatureEnchantSpec):
                    continue
                if isinstance(fragment, StaticComponentSpec) and host.semantics.get(fragment.semantic_key) is None:
                    # Native characteristic lookup ignores an unbound component.
                    # The segment's rules registry must remain fixed.
                    continue
            raise ValueError("A durable ability grant is outside the proved loop domain.")
        return
    raise ValueError("A durable characteristic effect is outside the proved loop domain.")


def _validate_other_program(program: Any, *, source: Any, moving: str) -> None:
    keyword = FixedQueryKeywordGrantHandler()
    lands = AddBasicLandTypeHandler()
    attached = AttachedFixedCharacteristicsHandler()
    for descriptor in program.handlers:
        handler = descriptor.get("handler_id")
        if handler == keyword.handler_id:
            node = keyword.validate(descriptor)
            if node.abilities == ("Hexproof",) and not node.fragments:
                continue
        elif handler == lands.handler_id:
            lands.validate(descriptor)
            continue
        elif handler == attached.handler_id:
            node = attached.validate(descriptor)
            # The handler has no recipient, and this segment never attaches anything.
            if source.attached_to is None and source.object_id != moving:
                continue
            if (source.attached_to != moving
                    and not (node.add_abilities or node.remove_abilities or node.remove_all_abilities
                             or node.add_rules_text or node.add_ability_fragments or node.quantity is not None)):
                continue
        raise ValueError("A potential characteristic program is outside the proved loop domain.")


def _stationary_mana_grant(host: Any, source: Any, raw: Any) -> bool:
    """A granted tap for mana cannot run during the two mana-free activations."""
    if not isinstance(raw, list) or len(raw) != 1:
        return False
    grant = ability_fragment_from_dict(raw[0])
    if not isinstance(grant, GrantedActivatedAbilitySpec) or not grant.mana_ability or not grant.fixed_mana_outputs:
        return False
    child = host.semantics.get(grant.semantic_key)
    if (child is None or child.oracle_id != source.oracle_id or child.ability_id != grant.ability_id
            or child.event != "activate" or child.active_zone != "battlefield" or child.effects
            or child.provenance.get("granted_only") is not True or not host.semantic_program_is_current_trusted(child)
            or tuple(row.get("handler_id") for row in child.handlers)
            != (FIXED_MANA_HANDLER_ID, ACTIVATED_ABILITY_CATALOG_HANDLER_ID)):
        return False
    return any(
        program.event.startswith("saga.chapter.") and len(program.effects) == 1
        and program.effects[0].get("op") == "grant_ability_fragment"
        and validate_saga_chapter_grant(program.effects[0]) == grant
        and host.semantic_program_is_current_trusted(program)
        for program in host.semantics.programs_for_oracle(source.oracle_id, active_zone="battlefield")
    )


def certify_loop_undying_grant(
    host: Any, ballista: Any, *, counters: int = 1, fixed_statistics: bool = False,
) -> LoopUndyingGrant:
    """Check that the physical source survives its cost and retains one native Undying grant.

    This proof is valid only within a segment that keeps providers, attachments,
    resolved effects, and the compiled registry fixed except for the known zone
    round trip. Native trigger/zone preflight still owns the actual departure
    and return. The caller rechecks all sources after a player leaves.
    """
    state = host.state
    if (not ballista.is_card_object or ballista.is_commander or ballista.owner != ballista.controller
            or ballista.face_down or ballista.phased_out or ballista.attached_to or ballista.attachments
            or ballista.annotations or ballista.temporary_keywords or ballista.counters != {"+1/+1": counters}):
        raise ValueError("The moving loop source has an unsupported physical or characteristic state.")
    record = host.card_record(ballista)
    if record is None or record.layout != "normal" or record.faces or any(
        keyword.casefold() in {"infect", "lifelink", "persist", "undying"} for keyword in record.keywords
    ):
        raise ValueError("The printed damage source is outside the proved loop domain.")
    for effect in state.continuous_effects or ():
        _validate_stationary_effect(host, effect, ballista.object_id, fixed_statistics=fixed_statistics)

    grant: LoopUndyingGrant | None = None
    seen: set[tuple[str, str]] = set()
    for card in state.cards.values():
        if card.zone != "battlefield" or card.controller not in host.active_seats:
            continue
        grants = card.annotations.get("granted_ability_fragments")
        if (card.permanent_composition is not None or card.face_down
                or (grants and not _stationary_mana_grant(host, card, grants))):
            raise ValueError("A battlefield source can introduce an unsealed characteristic program.")
        for oracle in dict.fromkeys((card.oracle_id, copiable_oracle_id(card))):
            for program in host.semantics.runtime_handler_programs_for_oracle(
                oracle, active_zone="battlefield", event="characteristics.evaluate",
            ):
                seen.add((card.object_id, program.key))
                if not nonhuman_undying_anthem_runtime_dependencies(program):
                    _validate_other_program(program, source=card, moving=ballista.object_id)
                    continue
                fragment = _nonhuman_undying_anthem_fragment(program)
                child = host.semantics.get(fragment.semantic_key)
                if (grant is not None or card.controller != ballista.controller or card.phased_out
                        or card.object_id == ballista.object_id or child is None
                        or not host.semantic_program_is_current_trusted(program)
                        or not host.semantic_program_is_current_trusted(child)
                        or nonhuman_undying_anthem_linkage_blockers((program, child))):
                    raise ValueError("The Undying grant has a different source or executable child.")
                grant = LoopUndyingGrant(card.object_id, child.key)

    if grant is None or any(
        (object_id, key) not in seen
        for object_id, keys in host._effective_static_component_key_map().items()
        for key in keys
        if (program := host.semantics.get(key)) is not None and program.event == "characteristics.evaluate"
    ):
        raise ValueError("The loop has a missing grant or unsealed characteristic source.")

    counter_paid = replace(ballista, counters={}, keyword_counter_timestamps={})
    variant = copy(state)
    variant.cards = {**state.cards, ballista.object_id: counter_paid}
    detached = CharacteristicReadHost(host, variant)
    with characteristic_read_frame(detached):
        characteristics = detached._effective_card_data(counter_paid)
    keywords = {str(keyword).casefold() for keyword in characteristics.get("keywords", ())}
    current_grants = [
        fragment.semantic_key
        for fragment in canonical_ability_fragments(characteristics.get("ability_fragments", ()))
        if isinstance(fragment, GrantedTriggeredAbilitySpec) and fragment.event == "permanent.graveyard.self"
    ]
    toughness = characteristics.get("toughness")
    if (type(toughness) not in {int, str} or not str(toughness).lstrip("+-").isdigit()
            or int(toughness) <= counter_paid.marked_damage or counter_paid.deathtouch_damage
            or {"infect", "lifelink", "persist"} & keywords or current_grants != [grant.trigger_key]):
        raise ValueError("The paid source would die early or has a changed death/damage characteristic.")
    return grant
