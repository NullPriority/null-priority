"""An exact linked exile incarnation returning with its assimilated entry form."""
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..reveal_until_library_selection_model import GroupedRevealReceipt

from ..continuous_effect_model import ContinuousObjectIdentity
from ..entry_counter_model import EffectEntryCounter
from ..rules.borg_assimilation import AssimilationLink, AssimilationSubject
from ..zone_trigger_events import ZoneTransitionKind
from .zone_move_intent import ZoneMoveIntent


def assimilation_counter(actor: str, source_ref: str) -> EffectEntryCounter:
    return EffectEntryCounter('+1/+1', 1, actor, source_ref, 'assimilation')


@dataclass(frozen=True, slots=True, kw_only=True)
class BorgReturnIntent(ZoneMoveIntent):
    linked_source: ContinuousObjectIdentity
    linked_pair: str
    entry_source_ref: str

    @property
    def link(self) -> AssimilationLink:
        return AssimilationLink(self.linked_source, self.linked_pair)

    @property
    def subject(self) -> AssimilationSubject:
        return AssimilationSubject(self.required_types)

    def __post_init__(self):
        ZoneMoveIntent.__post_init__(self)
        # Check both projections at construction, before any host or replacement
        # code can act on a malformed link or a generalized type restriction.
        _ = self.link, self.subject
        if (type(self.entry_source_ref) is not str or not self.entry_source_ref
                or self.entry_source_ref.startswith('$') or self.expected_zones != ('exile',)
                or self.destination != 'battlefield' or self.expected_zone_change_counter is None
                or self.new_controller != self.actor or self.optional_if_missing is not True
                or len(self.effect_entry_counters) != 1):
            raise ValueError('Assimilation requires one linked exile incarnation, one entry counter, and its original source')
        if (self.tapped_policy != 'preserve' or self.semantic_events is not True
                or self.controlled_only is not False or self.owned_only is not False
                or self.transition_kind is not ZoneTransitionKind.ORDINARY or self.reason != 'Assimilation'
                or self.library_face_down_entry or self.transformed_entry or self.triggered_movement_cause is not None):
            raise ValueError('Assimilation requires its original face-up move and event policy')
        if self.effect_entry_counters != (assimilation_counter(self.actor, self.entry_source_ref),):
            raise ValueError('Assimilation requires its own single +1/+1 entry counter')


def validate_borg_return_identity(value, validate_zone_move):
    from collections.abc import Mapping
    from ..semantic_choices.model import SemanticChoiceError

    extras = {"linked_source", "linked_pair", "entry_source_ref"}
    if not isinstance(value, Mapping) or not extras.issubset(value):
        raise SemanticChoiceError("Assimilation identity is incomplete")
    base = validate_zone_move({key: child for key, child in value.items() if key not in extras})
    if set(value) != set(base) | extras:
        raise SemanticChoiceError("Assimilation identity contains an unrelated entry flag")
    try:
        # Reuse construction invariants after the common zone codec has validated
        # all scalars, lists, and typed counters. Never accept a weaker replay form.
        restored = BorgReturnIntent(
            **{**base, "expected_zones": tuple(base["expected_zones"]),
               "required_types": tuple(base["required_types"]),
               "effect_entry_counters": tuple(
                   EffectEntryCounter.from_dict(row) for row in base.get("effect_entry_counters", ())
               )},
            linked_source=ContinuousObjectIdentity.from_dict(value["linked_source"]),
            linked_pair=value["linked_pair"], entry_source_ref=value["entry_source_ref"],
        )
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return {**base, "linked_source": restored.linked_source.to_dict(), "linked_pair": restored.linked_pair,
            "entry_source_ref": restored.entry_source_ref}


LIBRARY_ASSIMILATION_KIND = "library_assimilation"


@dataclass(frozen=True, slots=True, kw_only=True)
class LibraryAssimilationIntent(ZoneMoveIntent):
    """One physical endpoint from a spell's own public reveal, without an exile link."""

    receipt: "GroupedRevealReceipt"

    @property
    def endpoint(self):
        return self.receipt.endpoint(self.object_ref)

    @property
    def supplier(self):
        endpoint = self.endpoint
        owner, = (group.owner for group in self.receipt.groups
                  if group.hit and group.rows and group.rows[-1] == endpoint)
        return owner

    def __post_init__(self):
        from ..reveal_until_library_selection_model import GroupedRevealReceipt
        from ..rules.borg_assimilation import incarnation_counter

        ZoneMoveIntent.__post_init__(self)
        if (type(self.receipt) is not GroupedRevealReceipt or type(self.object_ref) is not str
                or not self.object_ref or self.object_ref.startswith("$")):
            raise ValueError("Library assimilation requires its typed public receipt and chosen reference")
        endpoint = self.endpoint
        if (self.actor != self.receipt.actor or self.supplier == self.actor
                or self.object_ref != endpoint.ref or self.new_controller != self.actor
                or self.expected_zone_change_counter != incarnation_counter(endpoint.object_id, endpoint.logical_object_id)
                or self.expected_zones != ("library",) or self.destination != "battlefield"
                or self.required_types != ("creature",) or self.reason != "Assimilation"
                or self.tapped_policy != "preserve" or self.semantic_events is not True
                or self.owned_only is not False or self.controlled_only is not False
                or self.optional_if_missing is not False or self.library_face_down_entry or self.transformed_entry
                or self.entry_enchantment is not None or self.suspend_source is not None
                or self.transition_kind is not ZoneTransitionKind.ORDINARY or self.triggered_movement_cause is not None
                or self.effect_entry_counters != (assimilation_counter(self.actor, self.receipt.stack_ref),)):
            raise ValueError("Library assimilation lost its original creature, counter or controller")


def library_assimilation_intent(receipt, selected_ref):
    from ..reveal_until_library_selection_model import GroupedRevealReceipt
    from ..rules.borg_assimilation import incarnation_counter

    if type(receipt) is not GroupedRevealReceipt or type(selected_ref) is not str:
        raise ValueError("Expected a grouped reveal and one chosen endpoint")
    endpoint = receipt.endpoint(selected_ref)
    return LibraryAssimilationIntent(
        actor=receipt.actor, receipt=receipt, object_ref=selected_ref,
        expected_zones=("library",), destination="battlefield", new_controller=receipt.actor,
        reason="Assimilation", required_types=("creature",),
        expected_zone_change_counter=incarnation_counter(endpoint.object_id, endpoint.logical_object_id),
        effect_entry_counters=(assimilation_counter(receipt.actor, receipt.stack_ref),),
    )


def _restore_library_assimilation(value):
    """Round-trip through the constructor, including the exact counter and all default flags."""
    from collections.abc import Mapping
    from ..replacement.immutable import immutable_fingerprint
    from ..reveal_until_library_selection_model import GROUPED_RECEIPT_FIELD, GroupedRevealReceipt
    from ..semantic_choices.zone_move_identity import zone_move_intent_identity

    if not isinstance(value, Mapping):
        raise ValueError("A library assimilation identity must be a mapping")
    receipt = GroupedRevealReceipt.from_dict(value[GROUPED_RECEIPT_FIELD])
    expected = library_assimilation_intent(receipt, value["object_ref"])
    _, canonical = zone_move_intent_identity(expected)
    if immutable_fingerprint(canonical) != immutable_fingerprint(value):
        raise ValueError("The stored library entry disagrees with its reveal")
    return expected, canonical


def validate_library_assimilation_identity(value):
    _, canonical = _restore_library_assimilation(value)
    return canonical


def validate_library_assimilation_replacement(value, semantic, actor, batch, *, resume_kind, response):
    """Validate the saved placement against its parent choice and actual zone event."""
    from ..replacement.immutable import FrozenMap, immutable_fingerprint, thaw_value
    from ..reveal_until_library_selection_model import GROUPED_RECEIPT_FIELD, validate_grouped_assimilation_effect
    from ..semantic_choices.model import SemanticChoiceContinuation
    from ..semantic_choices.reveal_until_library_selection import (
        RevealUntilLibrarySelectionHandler, validate_grouped_selection,
    )

    intent, _ = _restore_library_assimilation(value)
    receipt, endpoint = intent.receipt, intent.endpoint
    saved = SemanticChoiceContinuation.from_dict(thaw_value(FrozenMap(semantic)))
    handler = RevealUntilLibrarySelectionHandler()
    instruction = dict(saved.effect)
    captured = instruction.pop(GROUPED_RECEIPT_FIELD)
    validate_grouped_assimilation_effect(instruction, player=actor)
    frame = saved.semantic_frame
    if (saved.handler_id != handler.handler_id or saved.handler_version != handler.schema_version
            or saved.remaining or frame.instruction_pointer != 0
            or actor != receipt.actor or frame.controller != actor
            or saved.stack_ref != receipt.stack_ref or frame.stack_object != receipt.stack_ref
            or immutable_fingerprint(captured) != immutable_fingerprint(receipt.to_dict())):
        raise ValueError("The grouped reveal or resolving spell changed")
    if resume_kind == "semantic_preparation":
        if response is not None or receipt.endpoints != (endpoint,):
            raise ValueError("Only the single revealed hit can enter automatically")
    elif (resume_kind != "semantic_intent_completion"
          or validate_grouped_selection(receipt, response) != endpoint):
        raise ValueError("The pending replacement must retain the original selection")
    event, = batch.events
    if (event.kind != "zone.change" or event.affected_object is None
            or event.affected_object.object_id != endpoint.object_id
            or event.payload.get("logical_object_id") != endpoint.logical_object_id
            or event.payload.get("object_ref") != endpoint.ref
            or event.payload.get("owner") != intent.supplier or event.affected_object.owner != intent.supplier
            or event.payload.get("object_kind") != "card" or event.payload.get("destination_controller") != actor
            or event.payload.get("origin") != "library"):
        raise ValueError("The pending event no longer belongs to the selected library incarnation")
