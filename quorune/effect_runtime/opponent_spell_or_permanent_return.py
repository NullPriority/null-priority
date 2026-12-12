"""Adapt the revalidated target to the canonical owner-hand transition."""

from ..continuous_effect_state import ContinuousEffectStateError, ResolutionEffectSource
from ..errors import GameRuleError
from ..rules.opponent_spell_or_permanent_return import (
    COPY_RETURN_FIELD,
    ENTRY_FIELD,
    FIELD,
    MIXED_ORDINAL_FIELD,
    OPPOSING_SPELL_FIELD,
    OWNER_HAND_RETURN_FIELDS,
    SPELL_FIELD,
    mixed_ordinal_effect,
    mixed_ordinal_program_dependencies,
    modal_spell_or_creature_group,
    opponent_spell_or_permanent_return_runtime_dependencies,
)
from ..zone_transition_model import ZoneTransitionKind
from .linked_zone_movement import commit_resolved_zone_movement


def _target_card(host, ref, actor, *, opponent_only, spell_only=False, stack_only=False, nonland_only=False):
    target_item = next((item for item in host.state.stack if item.ref == ref), None)
    if target_item is not None:
        card = host.state.cards.get(target_item.card_object_id)
        if (target_item.kind not in {"spell", "spell_copy"} or opponent_only and target_item.controller == actor
                or card is None or card.zone != "stack"):
            raise GameRuleError("Owner-hand stack movement needs its current legal spell card")
        return card
    if spell_only:
        raise GameRuleError("Owner-hand stack movement requires its revalidated spell")
    if stack_only:
        raise GameRuleError("Copy and return needs the original live stack object")
    card = host._resolve_object(actor, ref, zones={"battlefield"})
    types, _, _ = host._type_parts(host._effective_card_data(card).get("type_line", ""))
    if nonland_only and "land" in types:
        raise GameRuleError("Mixed ordinal movement requires a nonland battlefield permanent")
    if card.ref != ref or card.phased_out or opponent_only and (card.controller == actor or "land" in types):
        raise GameRuleError("Owner-hand battlefield movement needs its current opposing nonland permanent")
    return card


def apply_mixed_ordinal_owner_move(host, effect, *, actor, reason):
    expected = mixed_ordinal_effect()
    ref = effect.get("card")
    resolved = {key: value for key, value in effect.items()
                if key not in {"reason", "_runtime_source", "_replacement_selections"}}
    if (
        type(ref) is not str
        or type(resolved.get(MIXED_ORDINAL_FIELD)) is not int
        or type(resolved.get("position")) is not int
        or resolved != {**expected, "card": ref}
    ):
        raise GameRuleError("Mixed ordinal movement requires its closed move fields")
    try:
        source = ResolutionEffectSource.from_effect(effect)
        item = next((candidate for candidate in host.state.stack if candidate.ref == source.stack_ref), None)
        if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
                or item.context.get("currently_resolving") is not True
                or item.context.get("targets_revalidated") is not True
                or ref == source.stack_ref or tuple(item.targets) != (ref,)):
            raise ValueError("Mixed ordinal movement lost its original revalidated target")
        program = host.semantics.get(item.semantic_key) if item.semantic_key else None
        required = mixed_ordinal_program_dependencies(program) if program else ()
        if (not required or not host.semantic_program_is_current_trusted(program)
                or not set(required).issubset(program.capability_dependencies)):
            raise ValueError("Mixed ordinal movement lost its original trusted spell program")
    except (KeyError, TypeError, ValueError, ContinuousEffectStateError) as exc:
        raise GameRuleError(str(exc)) from exc
    card = _target_card(host, ref, actor, opponent_only=False, nonland_only=True)
    return commit_resolved_zone_movement(host, card, effect, destination="library", reason=reason,
                                        transition_kind=ZoneTransitionKind.ORDINARY)


def apply_opponent_spell_or_permanent_return(host, effect, *, actor, reason):
    variants = OWNER_HAND_RETURN_FIELDS.intersection(effect)
    if len(variants) != 1:
        raise GameRuleError("Owner-hand return requires exactly one move scope")
    field, = variants
    from_entry = field == ENTRY_FIELD
    from_cast = field == OPPOSING_SPELL_FIELD
    after_copy = field == COPY_RETURN_FIELD
    creature_or_spell = field == SPELL_FIELD and effect[field] == 2
    fields = {"op", "card", "destination", field}
    if (set(effect) - {"reason", "_runtime_source", "_replacement_selections"} != fields
            or type(effect[field]) is not int or (effect[field] != 1 and not creature_or_spell)
            or effect["destination"] != "hand"):
        raise GameRuleError("Opponent spell-or-permanent return has closed move fields")
    try:
        source = ResolutionEffectSource.from_effect(effect)
    except (ValueError, ContinuousEffectStateError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    ref = effect["card"]
    kinds = {"triggered_ability"} if from_entry or from_cast else {"spell", "spell_copy"}
    if (item is None or item.kind not in kinds or item.controller != actor
            or from_entry and item.context.get("event") != "permanent.enter"
            or from_cast and item.context.get("event") != "spell.cast"
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or type(ref) is not str or ref == source.stack_ref or ref not in item.targets):
        raise GameRuleError("Opponent spell-or-permanent return lost its revalidated target")
    try:
        program = host.semantics.get(item.semantic_key)
        if program is None or not opponent_spell_or_permanent_return_runtime_dependencies(program):
            raise ValueError("Owner-hand return lost its original program")
        if creature_or_spell and not program.effects:
            selection = modal_spell_or_creature_group(program.target_schema)
            if (selection is None or selection[0] not in item.modes
                    or item.context.get("target_groups_current", {}).get(selection[1]) != [ref]):
                raise ValueError("Spell or creature return lost its selected mode target")
        elif tuple(item.targets) != (ref,):
            raise ValueError("Owner-hand return requires a single revalidated target")
        elif field == SPELL_FIELD and (not program.effects or program.effects[0].get(SPELL_FIELD) != effect[field]):
            raise ValueError("Owner-hand return changed its original target scope")
        if from_cast:
            modes = program.target_schema["modes"]
            if len(item.modes) != 1 or OPPOSING_SPELL_FIELD not in modes[item.modes[0]]["effects"][0]:
                raise ValueError("Owner-hand spell return lost its chosen mode")
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    card = _target_card(host, ref, actor, opponent_only=field in {FIELD, OPPOSING_SPELL_FIELD},
                        spell_only=field in {SPELL_FIELD, OPPOSING_SPELL_FIELD} and not creature_or_spell, stack_only=after_copy)
    if creature_or_spell and card.zone == "battlefield":
        types, _, _ = host._type_parts(host._effective_card_data(card).get("type_line", ""))
        if "creature" not in types:
            raise GameRuleError("The revalidated battlefield target must be a creature")
    return commit_resolved_zone_movement(host, card, effect, destination="hand", reason=reason,
                                        transition_kind=ZoneTransitionKind.ORDINARY)
