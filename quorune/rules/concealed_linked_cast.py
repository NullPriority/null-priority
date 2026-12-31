"""A resolving combat trigger with one private look, linked exile and optional cast."""

from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_exile_return_model import ExiledObjectIdentity
from .private_opponent_top_exile import PrivateTopExileBatch, _two_current_library_top_changes

from ..concealed_linked_cast_model import (
    CONCEALED_CAPABILITY as CAPABILITY, EXILE, OFFER, PAIR, REQUIRED, TEMPLATE, validate_exile, validate_offer,
)


def dependencies(program):
    from .effect_shape_walkers import nested_effects
    from .event_player_targets import is_source_combat_damage_player_binding

    if ((getattr(program, "provenance", None) or {}).get("template_id") != TEMPLATE
            and CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not any(row.get("op") in (EXILE, OFFER)
                        for row in nested_effects((program.effects, program.handlers)))):
        return ()
    if (program.provenance.get("template_id") != TEMPLATE or program.active_zone != "battlefield"
            or not is_source_combat_damage_player_binding(program.event, program.event_condition)
            or program.cost_schema is not None or program.target_schema is not None
            or program.handlers or getattr(program, "trigger_limit", None) is not None
            or len(program.effects) != 2):
        raise ValueError("Linked private casting requires its complete player combat damage trigger")
    validate_exile(program.effects[0])
    validate_offer(program.effects[1], actor="$controller")
    return REQUIRED


def resolving_source(host, item, actor):
    if (item is None or item.controller != actor or actor not in host.active_seats
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or item.context.get("currently_resolving") is not True):
        return None
    program = host.semantics.get(item.semantic_key)
    if program is None or CAPABILITY not in program.capability_dependencies:
        return None
    try:
        if not set(dependencies(program)) <= set(program.capability_dependencies):
            return None
        if not host.semantic_program_is_current_trusted(program):
            return None
        return ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    except (TypeError, ValueError, KeyError):
        return None


@dataclass(frozen=True, slots=True)
class ConcealedBatch(PrivateTopExileBatch):
    def validate(self, host, changes):
        from ..semantic_runtime.context import semantic_source_context

        item = next((row for row in host.state.stack if row.ref == self.source.stack_ref), None)
        source = resolving_source(host, item, self.viewer)
        if (source is None or self.damage_recipient is not None or self.target_opponent is not None
                or self.controller_top is not None or source.logical_object_id != self.source.logical_object_id
                or source.object_id != self.source.object_id
                or semantic_source_context(item, host.state.cards).to_dict() != self.source.to_dict()
                or tuple(changes) != _two_current_library_top_changes(host, self.viewer)):
            raise GameRuleError("Private linked exile lost the original trigger or its current library prefix")
        return source

    def grant_committed(self, card):
        # Retain only the controller's prior look. Never issue a zone play permission.
        if card.zone == "exile":
            if not card.face_down or card.owner != self.viewer or not card.is_card_object:
                raise GameRuleError("Linked exile lost its private arrival")
            card.known_to = [self.viewer]


def apply_exile(host, effect, *, actor, operation, reason):
    from ..linked_ability_exile_state import record_linked_ability_exile
    from ..continuous_effect_state import ResolutionEffectSource
    from ..zone_transitions import ZoneTransitionOwner
    from ..semantic_runtime.intents import RevealLibraryCardsIntent

    try:
        validate_exile({k: v for k, v in effect.items() if k not in {"_runtime_source", "reason"}}, actor=actor)
        batch = ConcealedBatch(actor, ResolutionEffectSource.from_effect(effect))
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    changes = _two_current_library_top_changes(host, actor)
    source = batch.validate(host, changes)
    if not changes:
        return 0
    refs = tuple(host.state.cards[oid].ref for oid, _ in changes)
    host.reveal_library_cards_intent(RevealLibraryCardsIntent(actor, actor, actor, refs, reason))
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(changes, reason=reason, private_top_exile=batch)
    arrivals = tuple(ExiledObjectIdentity(row.object_id, row.ref, row.logical_object_id)
                     for row in moved if row.zone == "exile" and row.face_down)
    if arrivals:
        record_linked_ability_exile(host, source=source, ability_pair=PAIR, objects=arrivals)
    return len(arrivals)


def eligible_face(host, card, face, *, actor):
    from ..continuous_effects import Layer
    from .casting.face_queries import prospective_cast_card
    from .cross_zone_characteristics import prospective_cross_zone_spell_type_line

    # Only a current viewer with this source link may inspect the prospective face.
    from ..zone_object_state import face_down_exile_viewers
    if actor not in face_down_exile_viewers(host.state, card) or host.card_record(card) is None:
        return False
    view = prospective_cast_card(host, card, face)
    current = host._effective_card_data(view, ignore_face_down=True, maximum_layer=Layer.COLOR)
    line = current.get("type_line")
    if line:
        line = prospective_cross_zone_spell_type_line(host, view, actor, line) or line
    if not line:
        return False
    types, subtypes, _ = host._type_parts(line)
    return bool(types) and "land" not in types and ("hero" in subtypes or "creature" not in types)


def authorized(host, item, actor, card):
    from ..linked_ability_exile_state import current_linked_ability_exile
    from ..zone_object_state import face_down_exile_viewers

    source = resolving_source(host, item, actor)
    return (source is not None and card.is_card_object and card.face_down
            and actor in face_down_exile_viewers(host.state, card)
            and any(link.matches_exiled_card(card)
                    for link in current_linked_ability_exile(host, source=source, ability_pair=PAIR)))


def options(host, *, item, actor):
    from ..linked_ability_exile_state import current_linked_ability_exile
    from ..discover_casting import _fixed_top_cast_option_pairs
    from ..discover_model import ExileCastProgress
    from .library_selection import LibrarySelectionObjectIdentity

    source = resolving_source(host, item, actor)
    if source is None:
        raise GameRuleError("Private linked casting requires the original resolving trigger")
    result = []
    for link in current_linked_ability_exile(host, source=source, ability_pair=PAIR):
        card = host.state.cards[link.object_id]
        if not authorized(host, item, actor, card):
            continue
        identity = LibrarySelectionObjectIdentity(link.object_id, link.logical_object_id, link.ref)
        progress = ExileCastProgress(None, (identity,), identity.ref, card.owner, "free")
        result.extend(public for public, _ in _fixed_top_cast_option_pairs(
            host, actor=actor, card=card, progress=progress, authorized_face_down=True, concealed=True,
        ))
    return tuple(result)
