"""An exact linked exile incarnation returning with its assimilated entry form."""
from dataclasses import dataclass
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
