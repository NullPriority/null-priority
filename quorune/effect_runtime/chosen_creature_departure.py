"""Commit a selected creature link and the fixed resolution stat effect."""

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource, matching_battlefield_objects
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.chosen_creature_departure import (
    CHOSEN_CREATURE_DEBUFF,
    ChosenCreatureDepartureLink,
    LINKED_CREATURE_ANNOTATION,
    LINKED_CREATURE_CAPABILITY,
    linked_creature_choice_instruction,
    linked_creature_debuff_result,
    read_chosen_creature_departure_links,
)


def _identity(card):
    return ContinuousObjectIdentity(card.object_id, card.logical_object_id)


def _resolve_instruction(host, effect, actor):
    stack_ref = effect.get("stack_ref")
    if type(stack_ref) is not str or not stack_ref:
        raise ValueError("The linked creature result requires an original resolving ability")
    raw = effect.get("selected")
    selected = ContinuousObjectIdentity.from_dict(raw) if raw is not None else None
    public = {k: v for k, v in effect.items() if k not in {"_runtime_source", "reason"}}
    if (type(effect.get(CHOSEN_CREATURE_DEBUFF)) is not int
            or FrozenMap(public) != FrozenMap(linked_creature_debuff_result(selected, stack_ref))):
        raise ValueError("The linked creature result changed its exact shape")
    item = next((item for item in host.state.stack if item.ref == stack_ref), None)
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or not item.semantic_key):
        raise ValueError("The chosen creature lost its original resolving trigger")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or tuple(program.effects) != (linked_creature_choice_instruction(),)
            or LINKED_CREATURE_CAPABILITY not in program.capability_dependencies):
        raise ValueError("The creature choice lacks its current trusted ability")
    source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    return stack_ref, source, selected


def apply_chosen_creature_debuff(host, effect, *, actor, commit_stats):
    try:
        stack_ref, source, selected = _resolve_instruction(host, effect, actor)
        current = host.state.cards.get(source.object_id)
        creatures = matching_battlefield_objects(
            host, ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        )
        opposing = {
            _identity(card) for card in creatures
            if card.controller != actor and card.controller in host.active_seats
        }
        if (selected is None and opposing) or (selected is not None and selected not in opposing):
            raise ValueError("The chosen creature does not match the current opposing cohort")
        affected = tuple(card for card in creatures if _identity(card) not in {source, selected})
        links = ()
        if current is not None and current.zone == "battlefield" and _identity(current) == source:
            links = read_chosen_creature_departure_links(current)
        else:
            current = None
        bound_source = ResolutionEffectSource(stack_ref, source.object_id, source.logical_object_id)
        with host.transaction():
            if affected:
                commit_stats(host, {**effect, "_runtime_source": bound_source.to_dict()}, affected,
                             actor=actor, power_delta=-2, toughness_delta=-2)
            if current is not None and selected is not None:
                link = ChosenCreatureDepartureLink(source, selected)
                if link not in links:
                    current.annotations[LINKED_CREATURE_ANNOTATION] = [row.to_dict() for row in (*links, link)]
        return [card.object_id for card in affected]
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
