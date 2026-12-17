from __future__ import annotations

from .private_opponent_library_cast_model import PrivateLibrarySearchPlaySource

"""Object-local state reset for CR 400.7 zone transitions."""

from collections.abc import Mapping
import copy
from typing import Sequence
from .paid_entry_copy_model import PAID_ENTRY_COPY_FIELD, validate_paid_entry_copy_fact
from .declared_cast_cost_model import DECLARED_CAST_COSTS_FIELD, DeclaredCastCostFacts

from .errors import GameRuleError
from .model import CardInstance, GameState, StackItem
from .kicker import KICKER_ANNOTATION
from .impending_model import PAID_IMPENDING_FIELD
from .stack_resolution_authority_model import COPIED_SPELL_ENTRY_AUTHORITY_VERSION
from .multikicker_model import MULTIKICKER_FIELD, validate_multikicker_fact
from .flashback import FLASHBACK_CAST_ANNOTATION
from .harmonize import ANNOTATION as HARMONIZE_ANNOTATION
from .cast_lifecycles import (
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    FixedZoneCastDesignation,
    FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
    FIXED_ZONE_CAST_DESIGNATION_FIELD,
)
from .morph import (
    face_down_characteristics,
    FixedManaMorphSpec,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    morph_face_down_annotation,
)
from .nonmana_morph_model import FixedNonmanaMorphSpec
from .rules.graveyard_copy_cast_model import GRAVEYARD_COPY_PARENT_FIELD


NAMED_COPY_CAST_PARENT_FIELD = "cast_named_outside_copy_parent_v1"


class ZoneObjectStateError(ValueError):
    """A zone-object reset request is malformed."""


def mark_cast_grant_rider(card: CardInstance, binding) -> None:
    from .rules.cast_grant_riders import CAST_GRANT_RIDER_FIELD, CastGrantRiderBinding
    if (not isinstance(binding, CastGrantRiderBinding) or card.zone != 'stack' or not card.is_card_object
            or binding.logical_object_id != card.logical_object_id or (binding.owner or binding.caster) != card.owner
            or binding.owner is not None and binding.caster != card.controller):
        raise ZoneObjectStateError('Casting follow-up requires its original owned spell incarnation')
    card.annotations[CAST_GRANT_RIDER_FIELD] = binding.to_dict()


def mark_resolving_graveyard_copy(card: CardInstance, parent_ref: str, *, zone: str = "exile") -> None:
    if (zone not in {"exile", "stack"} or not card.is_card_copy or card.zone != zone
            or type(parent_ref) is not str or not parent_ref):
        raise ZoneObjectStateError("A resolving copy requires its expected zone and parent")
    card.annotations[GRAVEYARD_COPY_PARENT_FIELD] = parent_ref


def mark_resolving_linked_exile_copy(card: CardInstance, receipt) -> None:
    from .rules.linked_exile_copy_cast import LINKED_EXILE_COPY_AUTHORITY, LinkedCopyReceipt

    if (not isinstance(receipt, LinkedCopyReceipt) or not card.is_card_copy
            or card.owner != receipt.resolution.actor or not receipt.copy.matches_exiled_card(card)
            or LINKED_EXILE_COPY_AUTHORITY in card.annotations):
        raise GameRuleError("Linked cast authority requires the newly created copy incarnation")
    card.annotations[LINKED_EXILE_COPY_AUTHORITY] = receipt.to_dict()


def mark_cast_named_outside_copy(card: CardInstance, parent_ref: str) -> None:
    if (not card.is_card_copy or card.zone != "stack"
            or type(parent_ref) is not str or not parent_ref):
        raise ZoneObjectStateError("A cast named copy requires its actual stack incarnation and parent")
    card.annotations[NAMED_COPY_CAST_PARENT_FIELD] = parent_ref


def mark_resolving_paid_entry_copy(card: CardInstance, context) -> None:
    value = context.get(PAID_ENTRY_COPY_FIELD)
    if value is None:
        return
    if card.zone != 'stack':
        raise ZoneObjectStateError('Paid entry copy facts require the resolving spell incarnation')
    card.annotations[PAID_ENTRY_COPY_FIELD] = validate_paid_entry_copy_fact(value)


def mark_resolving_cast_facts(card: CardInstance, item) -> None:
    mark_resolving_paid_entry_copy(card, item.context)
    mark_multikicker_paid(card, item.context)
    mark_declared_cast_costs(card, item.context)
    mark_resolving_impending(card, item)


def mark_resolving_impending(card: CardInstance, item) -> None:
    from .rules.impending import resolving_impending_spec

    spec = resolving_impending_spec(item, card)
    if spec is not None:
        card.annotations[PAID_IMPENDING_FIELD] = spec.to_dict()


def mark_multikicker_paid(card: CardInstance, context) -> None:
    """Commit a cast decision to this spell incarnation, including a spell copy."""
    value = context.get(MULTIKICKER_FIELD)
    if value is None:
        return
    if not isinstance(card, CardInstance) or card.zone != 'stack':
        raise ZoneObjectStateError('Multikicker facts require a stack incarnation')
    fact = validate_multikicker_fact(value)
    previous = card.annotations.get(MULTIKICKER_FIELD)
    if previous is not None and validate_multikicker_fact(previous) != fact:
        raise ZoneObjectStateError('Multikicker payment history changed')
    card.annotations[MULTIKICKER_FIELD] = fact
    card.annotations[KICKER_ANNOTATION] = True


def stack_entry_cast_facts(card: CardInstance, *, include_multikicker_result=False):
    from .beheld_exile_state import PAID_BEHELD_EXILE_FIELD, PaidBeheldExile

    value = card.annotations.get(PAID_ENTRY_COPY_FIELD)
    return {'cast_option': 'kicked' if card.annotations.get(KICKER_ANNOTATION) is True else None,
        **({'paid_beheld_exile': PaidBeheldExile.from_dict(card.annotations[PAID_BEHELD_EXILE_FIELD])}
           if card.zone == 'stack' and PAID_BEHELD_EXILE_FIELD in card.annotations else {}),
        **({MULTIKICKER_FIELD: validate_multikicker_fact(card.annotations[MULTIKICKER_FIELD])}
           if include_multikicker_result and card.zone == 'stack' and MULTIKICKER_FIELD in card.annotations else {}),
        **({'declared_cast_costs': DeclaredCastCostFacts.from_dict(card.annotations[DECLARED_CAST_COSTS_FIELD]).to_dict()}
           if card.zone == 'stack' and DECLARED_CAST_COSTS_FIELD in card.annotations else {}),
        'paid_entry_copy': validate_paid_entry_copy_fact(value)
        if card.zone == 'stack' and value is not None else None}


def mark_declared_cast_costs(card: CardInstance, context) -> None:
    value = context.get(DECLARED_CAST_COSTS_FIELD)
    if value is None:return
    if not isinstance(card, CardInstance) or card.zone != 'stack':
        raise ZoneObjectStateError('Declared casting facts require a current stack incarnation')
    facts = DeclaredCastCostFacts.from_dict(value)
    prior = card.annotations.get(DECLARED_CAST_COSTS_FIELD)
    if prior is not None and DeclaredCastCostFacts.from_dict(prior) != facts:
        raise ZoneObjectStateError('Declared casting facts changed before entry')
    card.annotations[DECLARED_CAST_COSTS_FIELD] = facts.to_dict()


def mark_card_kicked(card: CardInstance) -> None:
    """Record one paid Kicker cost on the current spell object."""

    _mark_stack_kicked(card, object_kind="card")


def inherit_copied_entry_kicker(
    card: CardInstance, context: Mapping[str, object], authority_version: int | None,
) -> None:
    """Carry a copied choice into entry without committing another payment."""

    if (
        authority_version != COPIED_SPELL_ENTRY_AUTHORITY_VERSION
        or context.get("kicked") is not True
        or MULTIKICKER_FIELD in context
    ):
        return
    _mark_stack_kicked(card, object_kind="spell_copy")


def _mark_stack_kicked(card: CardInstance, *, object_kind: str) -> None:
    if (
        not isinstance(card, CardInstance)
        or card.zone != "stack"
        or card.object_kind != object_kind
        or card.annotations.get(KICKER_ANNOTATION) is not None
    ):
        raise ZoneObjectStateError("Paid Kicker spell state is malformed")
    card.annotations[KICKER_ANNOTATION] = True


def mark_card_unearthed(card: CardInstance) -> None:
    """Commit CR 702.84a's noncopiable designation to one incarnation."""

    if (
        not isinstance(card, CardInstance)
        or card.zone != "battlefield"
        or card.object_kind != "card"
        or card.phased_out
        or card.unearthed
    ):
        raise ZoneObjectStateError("Unearthed designation is malformed")
    card.unearthed = True


def mark_card_flashed_back(card: CardInstance) -> None:
    """Record Flashback's noncopiable designation on one stack incarnation."""

    if (
        not isinstance(card, CardInstance)
        or card.zone != "stack"
        or card.object_kind != "card"
        or card.annotations.get(FLASHBACK_CAST_ANNOTATION) is not None
    ):
        raise ZoneObjectStateError("Flashed-back spell state is malformed")
    card.annotations[FLASHBACK_CAST_ANNOTATION] = True


def mark_card_harmonized(card: CardInstance) -> None:
    if (
        not isinstance(card, CardInstance) or card.zone != "stack" or card.object_kind != "card"
        or card.annotations.get(HARMONIZE_ANNOTATION) is not None
    ):
        raise ZoneObjectStateError("The physical harmonized spell designation is malformed")
    card.annotations[HARMONIZE_ANNOTATION] = True


def mark_card_fixed_cast_lifecycle(
    card: CardInstance,
    spec: FixedCastLifecycleSpec,
) -> None:
    """Record an intrinsic cast lifecycle on one stack incarnation."""

    if (
        not isinstance(card, CardInstance)
        or card.zone != "stack"
        or card.object_kind != "card"
        or not isinstance(spec, FixedCastLifecycleSpec)
        or spec.kind
        not in {
            FixedCastLifecycleKind.ESCAPE,
            FixedCastLifecycleKind.JUMP_START,
            FixedCastLifecycleKind.AFTERMATH,
            FixedCastLifecycleKind.REBOUND,
        }
        or card.annotations.get(FIXED_CAST_LIFECYCLE_STACK_ANNOTATION)
        is not None
    ):
        raise ZoneObjectStateError("Fixed cast-lifecycle stack state is malformed")
    card.annotations[FIXED_CAST_LIFECYCLE_STACK_ANNOTATION] = spec.to_dict()


def mark_airbend_exile_permission(card: CardInstance) -> None:
    from .rules.airbend import AirbendCastPermission, PERMISSION_FIELD

    if card.zone != "exile" or not card.is_card_object or card.face_down or PERMISSION_FIELD in card.annotations:
        raise ZoneObjectStateError("Airbend cast permission requires one face-up arriving card")
    card.annotations[PERMISSION_FIELD] = AirbendCastPermission(card.owner, card.logical_object_id).to_dict()


def mark_fixed_zone_cast_designation(
    card: CardInstance,
    *,
    spec: FixedCastLifecycleSpec,
    turn_sequence: int,
    viewers: Sequence[str],
) -> None:
    """Commit one rules-created Foretell or Plot exile designation."""

    if (
        card.zone != "exile"
        or card.object_kind != "card"
        or card.owner not in viewers
        or spec.kind
        not in {FixedCastLifecycleKind.FORETELL, FixedCastLifecycleKind.PLOT}
    ):
        raise ZoneObjectStateError("Fixed zone-cast designation is malformed")
    designation = FixedZoneCastDesignation(
        lifecycle=spec,
        logical_object_id=card.logical_object_id,
        created_turn_sequence=turn_sequence,
    )
    card.annotations[FIXED_ZONE_CAST_DESIGNATION_FIELD] = designation.to_dict()
    if spec.kind is FixedCastLifecycleKind.FORETELL:
        card.face_down = True
        card.known_to = [card.owner]
        card.revealed_to = []
    else:
        card.face_down = False
        card.known_to = list(viewers)
        card.revealed_to = list(viewers)


def validate_face_down_library_entry(
    card: CardInstance, destination: str, manifest_entry: bool, cloak_entry: bool,
) -> None:
    """Validate the represented source zones for a face-down entry."""
    from .manifest import face_down_entry_source_zone

    if (
        type(manifest_entry) is not bool or type(cloak_entry) is not bool
        or manifest_entry and cloak_entry
        or (manifest_entry or cloak_entry)
        and (not face_down_entry_source_zone(card.zone, cloaked=cloak_entry)
             or destination != "battlefield" or card.object_kind != "card")
    ):
        raise GameRuleError("Face-down entry requires a card from an authorized source zone")


def validate_library_face_down_exile_move(
    card: CardInstance,
    *,
    destination: str,
    reveal_to: Sequence[str] | None,
    unviewed_library_exile: bool,
    private_library_exile_viewer: str | None,
    private_library_cast_source: str | PrivateLibrarySearchPlaySource | None,
    active_seats: Sequence[str],
    stack: Sequence[StackItem],
    private_replacement_journal: bool = False,
) -> None:
    """Validate either the unviewed move or its exact live library-exile grant."""
    if type(unviewed_library_exile) is not bool or (
        unviewed_library_exile and private_library_exile_viewer is not None
    ):
        raise GameRuleError("Unviewed library exile cannot have a viewer")
    if unviewed_library_exile or private_library_exile_viewer is not None:
        if (card.zone != "library" or card.object_kind != "card"
                or destination != "exile" or reveal_to is not None):
            raise GameRuleError("Face-down library exile requires one physical library card")
        if private_library_exile_viewer is not None and (
            type(private_library_exile_viewer) is not str or (private_library_cast_source is None and private_library_exile_viewer != card.owner)
            or private_library_exile_viewer not in active_seats
        ):
            raise GameRuleError("Viewed library exile requires its actual owner")
    search_play = isinstance(private_library_cast_source, PrivateLibrarySearchPlaySource)
    if search_play:
        if not private_library_cast_source.permits_move(card=card, viewer=private_library_exile_viewer, stack=stack):
            raise GameRuleError("Private library play requires the selected card and its resolving opponent search")
    elif private_library_cast_source is not None:
        from .rules.private_damage_library_cast import damage_library_exile_move_is_bound

        source = next((item for item in stack if item.ref == private_library_cast_source), None)
        if (type(private_library_cast_source) is not str or not private_library_cast_source
                or private_library_exile_viewer is None or private_library_exile_viewer == card.owner
                or source is None or source.kind != "triggered_ability" or source.controller != private_library_exile_viewer
                or source.context.get("currently_resolving") is not True
                or tuple(source.targets) != (card.owner,) and not damage_library_exile_move_is_bound(source, card, private_library_exile_viewer)):
            raise GameRuleError("Private library cast access requires its resolving controller and opponent supplier")

    if type(private_replacement_journal) is not bool or (
        private_replacement_journal and (
            private_library_exile_viewer is None or (private_library_cast_source is not None and not search_play)
        )
    ):
        raise GameRuleError("A private replacement journal requires private library exile")


def mark_library_card_exiled_face_down(
    card: CardInstance, *, viewer: str | None, cast_source: str | PrivateLibrarySearchPlaySource | None = None,
) -> None:
    """Keep the authorized viewer on the actual face-down exile incarnation."""
    if card.zone != "exile" or card.object_kind != "card" or cast_source is None and viewer not in (None, card.owner):
        raise ZoneObjectStateError("Face-down library exile requires its actual card and authorized viewer")
    if cast_source is not None:
        from .private_opponent_library_cast_model import private_opponent_library_cast_permission

        normal_play = isinstance(cast_source, PrivateLibrarySearchPlaySource)
        card.annotations["temporary_play_permission"] = private_opponent_library_cast_permission(
            card, actor=viewer, source_stack_ref=cast_source.stack_ref if normal_play else cast_source,
            normal_play=normal_play,
            spend_as_any_color=normal_play and cast_source.spend_as_any_color,
        )
    card.face_down = True
    card.known_to = [viewer] if viewer is not None else []
    card.revealed_to = []


def apply_library_exile_visibility(
    card: CardInstance, destination: str, *, viewer: str | None, unviewed: bool,
    cast_source: str | PrivateLibrarySearchPlaySource | None,
) -> None:
    if destination == "exile" and (unviewed or viewer is not None):
        mark_library_card_exiled_face_down(card, viewer=viewer, cast_source=cast_source)


def reveal_exiled_card(card: CardInstance, *, viewers: Sequence[str]) -> bool:
    """Turn the current exiled card face up without creating a new object."""
    if (card.zone != "exile" or card.object_kind != "card" or not viewers
            or any(type(viewer) is not str or not viewer for viewer in viewers)
            or len(set(viewers)) != len(viewers)):
        raise ZoneObjectStateError("An exile reveal requires its current card and public viewers")
    if not card.face_down:
        return False
    card.face_down = False
    card.known_to = list(viewers)
    card.revealed_to = list(viewers)
    return True


def face_down_exile_viewers(state: GameState, card: CardInstance) -> frozenset[str]:
    """Return only the seats with look permission for this face-down exile."""
    from .private_opponent_library_cast_model import (
        has_private_opponent_library_cast_designation,
        private_opponent_library_exile_viewer,
    )

    if has_private_opponent_library_cast_designation(card):
        viewer = private_opponent_library_exile_viewer(state, card)
        return frozenset((viewer,)) if viewer is not None else frozenset()
    from .rules.private_opponent_top_exile import has_private_top_exile_designation, private_top_exile_viewer

    if has_private_top_exile_designation(card):
        viewer = private_top_exile_viewer(state, card)
        return frozenset((viewer,)) if viewer is not None else frozenset()
    return frozenset(card.known_to).union(card.revealed_to)


def mark_card_face_down_for_morph(
    card: CardInstance,
    *,
    controller: str,
    spec: FixedManaMorphSpec,
) -> None:
    """Commit one represented layer-1b face-down method to a stack object."""

    if (
        not isinstance(card, CardInstance)
        or card.zone != "stack"
        or card.object_kind != "card"
        or type(controller) is not str
        or not controller
        or not isinstance(spec, (FixedManaMorphSpec, FixedNonmanaMorphSpec))
    ):
        raise ZoneObjectStateError("Face-down casting state is malformed")
    card.face_down = True
    card.annotations[MORPH_FACE_DOWN_ANNOTATION] = copy.deepcopy(
        face_down_characteristics(spec.method)
    )
    card.annotations[MORPH_METHOD_ANNOTATION] = morph_face_down_annotation(spec)
    card.known_to = sorted({card.owner, controller, *card.known_to})
    card.revealed_to = []


def mark_card_manifested(card: CardInstance, *, controller: str, cloaked: bool = False) -> None:
    from .manifest import library_face_down_annotations

    if card.zone != 'battlefield' or card.object_kind != 'card' or not controller or type(cloaked) is not bool:
        raise ZoneObjectStateError('Library face-down state requires one entering physical card')
    card.face_down = True
    card.annotations.update(library_face_down_annotations(cloaked=cloaked))
    card.known_to = [controller]
    card.revealed_to = []


def turn_card_face_up(
    card: CardInstance,
    *,
    viewers: tuple[str, ...],
    timestamp: int | None = None,
) -> None:
    """End one represented face-down effect without changing incarnation."""

    if (
        not isinstance(card, CardInstance)
        or card.zone != "battlefield"
        or not card.face_down
        or card.phased_out
        or any(type(viewer) is not str or not viewer for viewer in viewers)
        or len(set(viewers)) != len(viewers)
        or timestamp is not None and (type(timestamp) is not int or timestamp<=0 or timestamp<=card.zone_timestamp)
    ):
        raise ZoneObjectStateError("Turn-face-up state is malformed")
    card.face_down = False
    if timestamp is not None:card.zone_timestamp=timestamp
    card.annotations.pop('manifested_card', None)
    card.annotations.pop('cloaked_card', None)
    card.annotations.pop(MORPH_FACE_DOWN_ANNOTATION, None)
    card.annotations.pop(MORPH_METHOD_ANNOTATION, None)
    from .morph import EFFECT_FACE_DOWN_ANNOTATION
    card.annotations.pop(EFFECT_FACE_DOWN_ANNOTATION, None)
    card.known_to = list(viewers)
    card.revealed_to = list(viewers)


def turn_card_face_down(card: CardInstance, *, timestamp: int | None = None) -> None:
    from .entry_results import expire_copy_scope
    from .morph import EFFECT_FACE_DOWN_ANNOTATION
    from .replacement.face_status_copy import CopyExpiry

    if (not isinstance(card, CardInstance) or card.zone != "battlefield" or card.face_down or card.phased_out
            or timestamp is not None and (type(timestamp) is not int or timestamp <= card.zone_timestamp)):
        raise ZoneObjectStateError("Turn-face-down state is malformed")
    expire_copy_scope(card, CopyExpiry.FACE_DOWN)
    card.face_down = True
    if timestamp is not None:
        card.zone_timestamp = timestamp
    card.annotations.pop("manifested_card", None)
    card.annotations.pop("cloaked_card", None)
    card.annotations.pop(MORPH_METHOD_ANNOTATION, None)
    card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
    card.annotations[EFFECT_FACE_DOWN_ANNOTATION] = {"schema_version": 1}
    card.revealed_to = []


def reset_card_after_zone_change(
    card: CardInstance,
    *,
    destination: str,
    stack_to_battlefield: bool,
) -> None:
    """Reset state that the new zone object cannot retain.

    Zone-list mutation, timestamps, attachment graph cleanup, and event
    dispatch remain with their existing owners.  This boundary owns only the
    state stored on one card object after the host has established that CR
    400.7 creates a new object or applies the spell-to-permanent exception.
    """

    if not isinstance(card, CardInstance):
        raise ZoneObjectStateError("Zone-object reset requires one card")
    if type(destination) is not str or not destination:
        raise ZoneObjectStateError(
            "Zone-object reset requires a destination"
        )
    if type(stack_to_battlefield) is not bool:
        raise ZoneObjectStateError(
            "Zone-object reset requires an exact transition kind"
        )

    card.tapped = False
    from .damage_results import reset_damage_marks
    reset_damage_marks(card)
    card.regeneration_shields = 0
    card.temporary_keywords.clear()
    card.goaded_by.clear()
    card.suspected_at = None
    card.monstrous_value = None
    card.renowned = False
    card.harnessed = False
    card.class_level = None
    card.unearthed = False
    if not stack_to_battlefield:
        card.transform_count = 0
    card.attacking = None
    card.blocking = None
    card.attached_to = None
    card.attachments.clear()
    card.phased_out = False
    card.phasing_record = None
    card.source_continuity = None
    from .entry_results import reset_scoped_copy_on_departure
    reset_scoped_copy_on_departure(card)
    card.shared_type_doors = None
    if not stack_to_battlefield:
        card.battle_protector = None

    if stack_to_battlefield and card.is_card_copy and (
        GRAVEYARD_COPY_PARENT_FIELD in card.annotations or NAMED_COPY_CAST_PARENT_FIELD in card.annotations
    ):
        # CR 608.3f changes this same copy into a token without a creation event.
        card.object_kind = "token"
        card.is_token = True

    # CR 400.7 gives the destination a new logical object. Retain only state
    # covered by an implemented exception or by initial copiable token data.
    retained_annotation_keys = {
        "object_characteristics",
        "token_characteristics",
    }
    from .rules.name_stickers import PLACEMENTS
    from .zone_transition_model import PUBLIC_ZONES

    if card.zone in PUBLIC_ZONES and destination in PUBLIC_ZONES and PLACEMENTS in card.annotations:
        retained_annotation_keys.add(PLACEMENTS)
    if card.is_token or card.object_kind in {
        "spell_copy",
        "card_copy",
    }:
        retained_annotation_keys.update(
            {"copied_from", "copy_overrides"}
        )
        if destination=='stack':retained_annotation_keys.add('prepared_spell_copy')
    if stack_to_battlefield:
        if card.is_token:
            from .defined_token_faces import DEFINED_TOKEN_IDENTITY_FIELD
            from .token_copy_value_model import TOKEN_COPY_VALUE_VERSION_FIELD
            retained_annotation_keys.update({DEFINED_TOKEN_IDENTITY_FIELD,TOKEN_COPY_VALUE_VERSION_FIELD})
        retained_annotation_keys.update(
            {
                "bestowed",
                "chosen_creature_type",
                "chosen_creature_type_adds_subtype",
                "chosen_name",
                "last_noted_mana_type",
                "copy_overrides",
                "evoked",
                "pending_aura_target",
                "pending_aura_zone",
                "face_down_characteristics",
                "face_down_method",
                "prototype_characteristics",
                FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
                DECLARED_CAST_COSTS_FIELD,
                PAID_IMPENDING_FIELD,
            }
        )
    card.annotations = {
        key: value
        for key, value in card.annotations.items()
        if key in retained_annotation_keys
    }
    card.counters.clear()
    if not stack_to_battlefield:
        card.active_face = None
        card.face_down = False
    if destination != "battlefield":
        card.controller = card.owner


__all__ = [
    "mark_card_face_down_for_morph",
    "mark_card_flashed_back",
    "mark_card_fixed_cast_lifecycle",
    "mark_fixed_zone_cast_designation",
    "inherit_copied_entry_kicker",
    "mark_card_kicked",
    "mark_card_unearthed",
    "ZoneObjectStateError",
    "reset_card_after_zone_change",
    "turn_card_face_up",
]
