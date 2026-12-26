from __future__ import annotations

"""Special reanimation entry riders and their linked battlefield departures."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..effect_contracts import REANIMATE_OPERATION
from ..delayed_object_model import RESOLVE_OBJECT_ACTION
from ..linked_departure_exile_model import ResolvedLinkedDepartureExile
from ..replacement.immutable import FrozenMap
from ..replacement_effects import ReplacementClass, ReplacementEffect, SetField
from ..zone_trigger_events import ZoneTransitionKind


REANIMATION_FOLLOWUP_CAPABILITY = "zone.reanimate.fixed_haste_and_departure"
RETURNED_CREATURE_COUNTER_CAPABILITY = "zone.reanimate.returned_creature_counters"
RETURNED_CREATURE_COUNTER_MECHANIC = "returned-creature-counters"
RETURNED_CREATURE_COUNTER_VERSION = 3
RETURNED_CREATURE_COUNTER_SUBJECTS = "returned_creature_counter_subjects"
REANIMATION_FOLLOWUP_MECHANIC = "fixed-target-reanimation-haste-and-departure"
REANIMATION_FOLLOWUP_VERSION = 4
REANIMATION_EXILE_REPLACEMENT_VERSION = 5
REANIMATION_SACRIFICE_ONLY_VERSION = 8
REANIMATION_FINALITY_HASTE_VERSION = 66
QUALITY_VERSION = 107
QUALITY_CAPABILITY = "zone.reanimate.returned_creature_quality"
CONDITIONAL_ELF_WARRIORS_VERSION = 108
REANIMATION_FINALITY_SPIRIT_VERSION = 109
REANIMATION_FOLLOWUP_VERSIONS = (
    QUALITY_VERSION,
    CONDITIONAL_ELF_WARRIORS_VERSION,
    REANIMATION_FINALITY_SPIRIT_VERSION,
    REANIMATION_FOLLOWUP_VERSION, REANIMATION_EXILE_REPLACEMENT_VERSION, REANIMATION_SACRIFICE_ONLY_VERSION,
    REANIMATION_FINALITY_HASTE_VERSION,
)
FINALITY_SPIRIT_TARGET_SCHEMA = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "owner_relation": "you",
    "characteristic_forms_any": [
        {"types_all": ["artifact"], "subtypes_any": [], "supertypes_any": []},
        {"types_all": ["creature"], "subtypes_any": [], "supertypes_any": []},
        {"types_all": ["enchantment"], "subtypes_any": [], "supertypes_any": [], "subtypes_none": ["aura"]},
    ],
    "mana_value_max": 3,
    "up_to": 1,
}
LINKED_DEPARTURE_VERSION = 3
LANDFALL_ENTRY_CAPABILITY = "trigger.landfall.optional_hand_creature_haste_delayed_bottom_draw"
LANDFALL_ENTRY_TEMPLATE = "controlled-land-entry-hand-creature-haste-bottom-draw-v1"
BOTTOM_DRAW_ACTION = "bottom_then_reflexive_draw"


def bottom_draw_child():
    from ..reflexive_trigger_model import ReflexiveTriggerProgram

    return ReflexiveTriggerProgram(
        effects=({"op": "draw", "player": "$controller", "count": 1, "private": True},),
        target_schema=None, mechanic_ids=("cr-121-drawing-a-card",),
    )


@dataclass(frozen=True, slots=True)
class LandfallHandEntry:
    """An independent land-entry result. No graveyard return or sacrifice is implied."""

    haste_duration = "zone_object"
    end_step = "next"
    departure = BOTTOM_DRAW_ACTION
    power_boost = 0
    exile_on_leave = False

    def to_dict(self):
        return {"haste_duration": self.haste_duration, "end_step": self.end_step,
                "departure": self.departure, "reflexive": bottom_draw_child().to_dict()}

    @classmethod
    def from_dict(cls, value):
        from ..replacement.immutable import thaw_value
        from ..util import stable_json

        if not isinstance(value, Mapping) or stable_json(thaw_value(value)) != stable_json(cls().to_dict()):
            raise ValueError("The private entry requires persistent haste, next end step, bottom and one reflexive draw")
        return cls()


def landfall_entry_dependencies():
    return (LANDFALL_ENTRY_CAPABILITY, "zone.move.fixed_private_hand_choice", "zone.change.destination_replacement",
            "continuous.resolution.fixed_keyword_zone_object", "combat.attack.haste", "activation.tap_untap_cost.haste",
            "trigger.delayed.fixed_object_action", "trigger.reflexive.fixed_action_result", "trigger.placement.apnap",
            "trigger.event.normalized_zone_change", "trigger.event.normalized_public_action", "zone.draw.library_to_hand")


def _bottom_origin(value):
    keys = {"source_id", "source_logical_id", "entry_stack_ref", "subject_logical_id", "owner"}
    if (not isinstance(value, Mapping) or set(value) != keys
            or any(type(v) is not str or not v or v.startswith("$") for v in value.values())):
        raise ValueError("Bottom movement lost its original entry or ability source")
    return FrozenMap(value)


def _landfall_entry_source(host, source, actor):
    """Recover the triggering ship, not a later incarnation at the same physical ID."""
    from ..continuous_effect_state import ResolutionEffectSource
    from ..target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding
    from .hand_entry_followup import landfall_hand_entry_dependencies

    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or not item.semantic_key):
        raise ValueError("Landfall entry lost its original resolving ability")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not landfall_hand_entry_dependencies(program)):
        raise ValueError("Landfall entry requires the registered hand-entry program")
    if TARGETING_SOURCE_CONTEXT in item.context:
        binding = TargetingSourceBinding.from_dict(item.context[TARGETING_SOURCE_CONTEXT])
        if binding.object_id != item.source_object_id or binding.zone != "battlefield":
            raise ValueError("Landfall requires its original battlefield source")
        return ResolutionEffectSource(item.ref, binding.object_id, binding.logical_object_id, binding.object_ref)
    logical_id = item.context.get("source_logical_object_id")
    if not logical_id or item.source_object_id != source.object_id:
        raise ValueError("Landfall entry lost its triggering source identity")
    return ResolutionEffectSource(item.ref, item.source_object_id, logical_id, source.card_ref)


def commit_delayed_bottom_draw(host, card, intent, selections):
    from ..errors import GameRuleError
    from .reflexive_triggers import enqueue_resolving_reflexive

    origin = intent.origin
    resolving = [item for item in host.state.stack if item.context.get("currently_resolving") is True]
    if len(resolving) != 1:
        raise GameRuleError("Delayed return requires one resolving trigger")
    parent = resolving[0]
    if (parent.kind not in {"triggered_ability", "triggered_ability_copy"} or parent.controller != intent.actor
            or parent.source_object_id != origin["source_id"]
            or parent.context.get("source_logical_object_id") != origin["source_logical_id"]
            or not parent.context.get("delayed_trigger_ref") or parent.context.get("event") != "step.begin"
            or parent.context.get("bottom_entry_origin") != dict(origin)):
        raise GameRuleError("The delayed bottom instruction does not belong to this trigger")
    if (card.phased_out or card.logical_object_id != origin["subject_logical_id"]
            or card.owner != origin["owner"] or card.object_id != intent.object_ref):
        return ""
    moved = host.move_card(
        card.object_id, "library", position="bottom", semantic_events=True, reason=intent.reason,
        replacement_selections=selections, transition_kind=ZoneTransitionKind.ORDINARY,
    )
    # CR 603.12, 614.6: a replacement to a different destination never performed the instructed event.
    if (moved is None or moved.object_id != intent.object_ref or moved.zone != "library"
            or moved.zone_change_counter != intent.expected_zone_change_counter + 1
            or host.state.players[origin["owner"]].zones["library"][:1] != [moved.object_id]):
        return ""
    enqueue_resolving_reflexive(host, parent, bottom_draw_child())
    return moved.ref


DEPARTURE_DESTINATIONS = {"exile": "exile", "sacrifice": "graveyard", "bounce": "hand", "command": "command"}
_REANIMATION_FIELDS = {"op", "schema_version", "card", "controller", "tapped", "followup"}
_RUNTIME_FIELDS = {"_runtime_source", "_replacement_selections", "_aura_target_ref", "reason"}


@dataclass(frozen=True, slots=True)
class BattlefieldEntryFollowup:
    haste_duration: str
    departure: str
    end_step: str
    power_boost: int = 0
    exile_on_leave: bool = False

    def __post_init__(self):
        if type(self.haste_duration) is not str or self.haste_duration not in ("zone_object", "until_end_of_turn"):
            raise ValueError("Return follow-up requires a represented haste duration")
        if type(self.departure) is not str or self.departure not in DEPARTURE_DESTINATIONS:
            raise ValueError("Return follow-up has an unsupported departure")
        if type(self.end_step) is not str or self.end_step not in ("next", "controllers_next"):
            raise ValueError("Return follow-up requires a supported end step")
        if type(self.power_boost) is not int or self.power_boost not in (0, 2):
            raise ValueError("Return follow-up power modifier is outside the closed family")
        if self.power_boost and (self.haste_duration, self.departure, self.end_step) != (
            "until_end_of_turn", "sacrifice", "next",
        ):
            raise ValueError("The power boost requires the complete temporary sacrifice instruction")
        if type(self.exile_on_leave) is not bool or self.exile_on_leave and (
            self.haste_duration, self.departure, self.end_step, self.power_boost,
        ) != ("zone_object", "exile", "next", 0):
            raise ValueError("A leave replacement requires the complete next-end-step exile instruction")
        if self.departure == "command" and (self.haste_duration, self.end_step, self.power_boost) != ("zone_object", "next", 0):
            raise ValueError("A linked command-zone return requires zone-object haste and the next end step")

    def to_dict(self):
        result = asdict(self)
        if not self.exile_on_leave:
            del result["exile_on_leave"]
        return result

    @classmethod
    def from_dict(cls, value, *, exile_on_leave=False):
        fields = {
            "haste_duration", "departure", "end_step", "power_boost",
        }
        if exile_on_leave:
            fields.add("exile_on_leave")
        if (not isinstance(value, Mapping) or set(value) != fields
                or exile_on_leave and value["exile_on_leave"] is not True):
            raise ValueError("Return follow-up fields are closed")
        return cls(**value)


class DelayedReanimationSacrifice:
    """The exact delayed sacrifice with no battlefield-entry modifier."""

    __slots__ = ()
    departure = "sacrifice"
    end_step = "next"

    def to_dict(self):
        return {"departure": self.departure, "end_step": self.end_step}

    @classmethod
    def from_dict(cls, value):
        spec = cls()
        if not isinstance(value, Mapping) or dict(value) != spec.to_dict():
            raise ValueError("Delayed reanimation sacrifice requires its exact next-end-step result")
        return spec

    @staticmethod
    def target_schema():
        return {
            "zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
            "types_any": ["creature"], "count": 1,
        }


@dataclass(frozen=True, slots=True)
class ReanimationFinalityHaste:
    """A finality counter on the new object and haste through cleanup."""

    haste_duration = "until_end_of_turn"
    power_boost = 0
    exile_on_leave = False

    @staticmethod
    def to_dict():
        return {"entry_counter": {"counter_name": "finality", "amount": 1}, "haste_duration": "until_end_of_turn"}

    @classmethod
    def from_dict(cls, value):
        from ..replacement.immutable import FrozenMap

        if (not isinstance(value, Mapping) or FrozenMap(value) != FrozenMap(cls.to_dict())
                or type(value["entry_counter"]["amount"]) is not int):
            raise ValueError("Finality and haste need their exact entry counter and lifetime")
        return cls()

    @staticmethod
    def entry_counters(controller, stack_ref):
        from ..entry_counter_model import EffectEntryCounter
        return (EffectEntryCounter("finality", 1, controller, stack_ref, "122.6a"),)


@dataclass(frozen=True, slots=True)
class ReturnedFinalitySpirit:
    """Excava-style finality counter + 1/1 Spirit creature + flying."""

    haste_duration = "zone_object"
    power_boost = 0
    exile_on_leave = False

    @staticmethod
    def to_dict():
        return {
            "entry_counter": {"counter_name": "finality", "amount": 1},
            "base_stats": [1, 1],
            "subtype": "spirit",
            "keyword": "Flying",
        }

    @classmethod
    def from_dict(cls, value):
        from ..replacement.immutable import FrozenMap

        if (
            not isinstance(value, Mapping)
            or FrozenMap(value) != FrozenMap(cls.to_dict())
            or type(value["entry_counter"]["amount"]) is not int
            or any(type(v) is not int for v in value["base_stats"])
        ):
            raise ValueError("Finality Spirit entry requires its exact counter, stats, subtype, and keyword")
        return cls()

    @staticmethod
    def entry_counters(controller, stack_ref):
        from ..entry_counter_model import EffectEntryCounter
        return (EffectEntryCounter("finality", 1, controller, stack_ref, "122.6a"),)


def saga_reanimation_target_schema(mana_value):
    return {
        "zones": ["graveyard"], "categories": ["card"], "owner_relation": "you", "count": 1,
        "types_any": ["enchantment"], "subtypes_any": ["saga"], "mana_value": mana_value,
    }


@dataclass(frozen=True, slots=True)
class ReturnedCreatureQuality:
    quality: str
    power_boost = 0
    haste_duration = "zone_object"
    exile_on_leave = False


@dataclass(frozen=True, slots=True)
class ReturnedCreatureSubtypeTokens:
    subtype: str = "elf"

    def to_dict(self):
        return {"subtype": self.subtype, "tokens": "elf_warrior_1_1_green", "count": 2}

    @classmethod
    def from_dict(cls, value):
        spec = cls()
        if (
            not isinstance(value, Mapping)
            or dict(value) != spec.to_dict()
            or type(value.get("count")) is not int
        ):
            raise ValueError("Returned creature subtype token rider requires its exact closed descriptor")
        return spec


def validate_reanimation_followup(effect, *, materialized=False):
    fields = _REANIMATION_FIELDS | ({"target_snapshot"} if materialized else set())
    allowed = fields | (_RUNTIME_FIELDS if materialized else set())
    if (not isinstance(effect, Mapping) or not fields <= set(effect) <= allowed
        or effect["op"] != REANIMATE_OPERATION or type(effect["schema_version"]) is not int
        or effect["schema_version"] not in REANIMATION_FOLLOWUP_VERSIONS or type(effect["tapped"]) is not bool):
        raise ValueError("Linked reanimation requires a complete versioned instruction")
    if materialized:
        _validate_subject(effect["target_snapshot"])
        if (effect["target_snapshot"]["ref"] != effect["card"]
            or type(effect["controller"]) is not str or not effect["controller"]):
            raise ValueError("Linked reanimation requires a bound target and controller")
    elif effect["card"] != "$target.0" or effect["controller"] not in ("$controller", "$target.owner.0"):
        raise ValueError("Linked reanimation requires its declared target and controller")
    if effect["schema_version"] == QUALITY_VERSION:
        value = effect["followup"]
        if (effect["tapped"] or not materialized and effect["controller"] != "$controller"
                or not isinstance(value, Mapping) or set(value) != {"quality"}
                or value["quality"] not in ("haste", "indestructible_own_turn_scry")):
            raise ValueError("Expected a closed untapped creature return with a permanent keyword")
        return ReturnedCreatureQuality(value["quality"])
    if effect["schema_version"] == CONDITIONAL_ELF_WARRIORS_VERSION:
        if effect["tapped"] or not materialized and effect["controller"] != "$controller":
            raise ValueError("Conditional subtype token return requires the exact untapped return under the controller")
        return ReturnedCreatureSubtypeTokens.from_dict(effect["followup"])
    if effect["schema_version"] == REANIMATION_FINALITY_SPIRIT_VERSION:
        if effect["tapped"] or not materialized and effect["controller"] != "$controller":
            raise ValueError("Finality Spirit return requires the exact untapped return under the controller")
        return ReturnedFinalitySpirit.from_dict(effect["followup"])
    if effect["schema_version"] == REANIMATION_FINALITY_HASTE_VERSION:
        if effect["tapped"] or not materialized and effect["controller"] != "$controller":
            raise ValueError("Finality and haste require the original untapped return under the controller")
        return ReanimationFinalityHaste.from_dict(effect["followup"])
    if effect["schema_version"] == REANIMATION_SACRIFICE_ONLY_VERSION:
        if effect["tapped"] or not materialized and effect["controller"] != "$controller":
            raise ValueError("Delayed sacrifice requires the exact untapped return under the spell controller")
        return DelayedReanimationSacrifice.from_dict(effect["followup"])
    followup = BattlefieldEntryFollowup.from_dict(effect["followup"],
        exile_on_leave=effect["schema_version"] == REANIMATION_EXILE_REPLACEMENT_VERSION)
    if followup.departure == "command":
        raise ValueError("A command-zone return requires its dedicated commander entry")
    return followup


def _validate_subject(value):
    fields = {"ref", "object_id", "zone_change_counter"}
    if (not isinstance(value, Mapping) or set(value) != fields
        or type(value["zone_change_counter"]) is not int or value["zone_change_counter"] < 0
        or any(type(value[key]) is not str or not value[key] for key in fields - {"zone_change_counter"})):
        raise ValueError("A linked zone move requires a closed object incarnation")


def current_linked_subject(host, subject, *, zone):
    card = host.state.cards.get(subject["object_id"])
    if (card is None or card.zone != zone or card.phased_out or card.ref != subject["ref"]
        or card.zone_change_counter != subject["zone_change_counter"]):
        return None
    return card


def validate_linked_departure(effect):
    fields = {"op", "schema_version", "object", "action"}
    bottom = isinstance(effect, Mapping) and effect.get("action") == BOTTOM_DRAW_ACTION
    if bottom:
        fields |= {"origin", "reflexive"}
        _bottom_origin(effect.get("origin"))
        LandfallHandEntry.from_dict({**LandfallHandEntry().to_dict(), "reflexive": effect.get("reflexive")})
    if (not isinstance(effect, Mapping) or not fields <= set(effect) <= fields | {"_replacement_selections"}
        or effect["op"] != RESOLVE_OBJECT_ACTION or type(effect["schema_version"]) is not int
        or effect["schema_version"] != LINKED_DEPARTURE_VERSION or type(effect["action"]) is not str
        or (not bottom and effect["action"] not in DEPARTURE_DESTINATIONS)):
        raise ValueError("Delayed departure requires a closed version-three instruction")
    subject = effect["object"]
    _validate_subject(subject)
    if not isinstance(effect.get("_replacement_selections", ()), (tuple, list)):
        raise ValueError("Delayed departure replacement selections must be a sequence")
    return subject


def linked_departure_intent(effect, *, actor, reason):
    from ..semantic_runtime.zone_move_intent import ZoneMoveIntent
    from ..zone_trigger_events import ZoneTransitionKind

    subject = validate_linked_departure(effect)
    action = effect["action"]
    if action == BOTTOM_DRAW_ACTION:
        from ..semantic_choices.zone_move_identity import DelayedBottomDrawIntent

        return DelayedBottomDrawIntent(
            actor=actor, object_ref=subject["object_id"], expected_zones=("battlefield",),
            destination="library", reason=reason, optional_if_missing=True,
            expected_zone_change_counter=subject["zone_change_counter"], origin=_bottom_origin(effect["origin"]),
            replacement_selections=tuple(effect.get("_replacement_selections", ())),
        )
    return ZoneMoveIntent(actor=actor, object_ref=subject["object_id"], expected_zones=("battlefield",),
        destination=DEPARTURE_DESTINATIONS[action], reason=reason, controlled_only=action == "sacrifice",
        optional_if_missing=True, expected_zone_change_counter=subject["zone_change_counter"],
        transition_kind=ZoneTransitionKind.SACRIFICE if action == "sacrifice" else ZoneTransitionKind.ORDINARY,
        replacement_selections=tuple(effect.get("_replacement_selections", ())))


def battlefield_entry_followup_capabilities(followup):
    if isinstance(followup, LandfallHandEntry):
        return landfall_entry_dependencies()
    if isinstance(followup, ReturnedFinalitySpirit):
        return (
            "counter.producer.effect_entry",
            "counter.rule.finality",
            "zone.reanimate.entry_counters",
            "continuous.resolution.fixed_keyword_zone_object",
        )
    if isinstance(followup, ReanimationFinalityHaste):
        return ("counter.producer.effect_entry", "counter.rule.finality", "zone.reanimate.entry_counters",
                "combat.attack.haste", "activation.tap_untap_cost.haste",
                "continuous.resolution.fixed_characteristics_until_end_of_turn")
    common = ("trigger.delayed.fixed_object_action", "trigger.placement.apnap", "zone.change.destination_replacement")
    if isinstance(followup, DelayedReanimationSacrifice):
        return (*common, "choice.affected_player.fixed_sacrifice")
    duration = ("continuous.resolution.fixed_keyword_zone_object" if followup.haste_duration == "zone_object"
        else "continuous.resolution.fixed_characteristics_until_end_of_turn")
    departure = {"exile": "permanent.exile.effect", "sacrifice": "choice.affected_player.fixed_sacrifice",
        "bounce": "permanent.return.owner_hand", "command": "zone.move.owned_commander_entry_and_return"}[followup.departure]
    return (*common, "combat.attack.haste", "activation.tap_untap_cost.haste", duration, departure)


def linked_departure_exile_replacements(state):
    for effect in state.continuous_effects or ():
        if not isinstance(effect, ResolvedLinkedDepartureExile):
            continue
        subject = effect.subject
        card = state.cards.get(subject.object_id)
        if card is None or card.zone != "battlefield" or card.phased_out or card.logical_object_id != subject.logical_object_id:
            continue
        yield ReplacementEffect(effect_id=effect.effect_id, source_id=effect.source_id,
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "battlefield"}, "destination": {"not_in": ["exile"]},
                        "logical_object_id": {"eq": subject.logical_object_id}},
            operations=(SetField("destination", "exile"),), label="Exile the returned permanent instead")


def uses_returned_creature_counters(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "reanimate_targets"
            and effect.get("schema_version") == RETURNED_CREATURE_COUNTER_VERSION)


def returned_creature_counter_followup(host, moved, origins, *, source_ref):
    """Bind the next instruction to the committed battlefield incarnations."""
    from ..characteristic_evaluation import type_parts
    from ..replacement.immutable import FrozenMap
    from .committed_quantity_followups import CommittedQuantityFollowup

    targets = tuple(
        ContinuousObjectIdentity(card.object_id, card.logical_object_id).to_dict()
        for card in moved if card.zone == "battlefield" and card.object_id in origins
        and card.logical_object_id != origins[card.object_id]
        and "creature" in type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
    )
    if not targets:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        "op": "place_counters_on_targets", "cards": (), "maximum_targets": 2,
        "counter": "+1/+1", "amount": 1, "source": source_ref, RETURNED_CREATURE_COUNTER_SUBJECTS: targets,
    }),))


def bind_returned_creature_counter_subjects(host, effect):
    if RETURNED_CREATURE_COUNTER_SUBJECTS not in effect:
        return effect
    from ..characteristic_evaluation import type_parts
    from ..replacement.immutable import FrozenMap

    expected = {
        "op": "place_counters_on_targets", "cards": [], "maximum_targets": 2,
        "counter": "+1/+1", "amount": 1, "source": effect.get("source"),
    }
    leaf = {key: value for key, value in effect.items() if key != RETURNED_CREATURE_COUNTER_SUBJECTS}
    raw = effect[RETURNED_CREATURE_COUNTER_SUBJECTS]
    if (FrozenMap(leaf) != FrozenMap(expected)
            or type(leaf["maximum_targets"]) is not int or type(leaf["amount"]) is not int
            or type(leaf["source"]) is not str or not leaf["source"]
            or not isinstance(raw, (tuple, list)) or not 1 <= len(raw) <= 2):
        raise ValueError("Returned creature counters require their exact committed instruction")
    subjects = tuple(ContinuousObjectIdentity.from_dict(value) for value in raw)
    if len({value.object_id for value in subjects}) != len(subjects):
        raise ValueError("Returned creature counters require distinct incarnations")
    refs = []
    for subject in subjects:
        card = host.state.cards.get(subject.object_id)
        if (card is not None and card.zone == "battlefield" and not card.phased_out
                and card.logical_object_id == subject.logical_object_id
                and "creature" in type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]):
            refs.append(card.ref)
    return {**leaf, "cards": refs} if refs else None


def reanimation_entry_handler(effect):
    """Select an entry variant with its own subject-binding authority."""
    if "combat_departure_v1" in effect or "due_combat_departure_v1" in effect:
        from .combat_departure import apply

        return apply
    if "paid_shared_type_identity" in effect:
        from .shared_type_return import apply_paid_return

        return apply_paid_return
    from .opposing_death_delayed_return import reanimation_death_occurrence_owner
    from .ordered_graveyard_reanimation import apply_ordered_graveyard_reanimation, is_ordered_graveyard_reanimation
    from .enchanted_departure_return import apply_enchanted_departure_return, is_enchanted_departure_return
    from .granted_death_role_return import (
        apply_granted_death_role_return, is_granted_death_role_return,
        apply_granted_self_death_return, is_granted_self_death_return,
    )

    from .reanimation_entry_subtype import apply_entry_subtype_reanimation, uses_entry_subtype_reanimation

    if uses_entry_subtype_reanimation(effect):
        return apply_entry_subtype_reanimation
    from .revival_return import apply_revival_return, is_revival_return

    if is_granted_self_death_return(effect):
        return apply_granted_self_death_return
    if is_revival_return(effect):
        return apply_revival_return
    if is_granted_death_role_return(effect):
        return apply_granted_death_role_return
    if is_ordered_graveyard_reanimation(effect):
        return apply_ordered_graveyard_reanimation
    if is_enchanted_departure_return(effect):
        return apply_enchanted_departure_return
    from .attached_death_reattachment import FIELD as ATTACHED_DEATH_FIELD, apply_attached_death_return

    if ATTACHED_DEATH_FIELD in effect:
        return apply_attached_death_return
    from .sacrifice_battlefield_return import apply_sacrifice_return, uses_sacrifice_return

    if uses_sacrifice_return(effect):
        return apply_sacrifice_return
    return reanimation_death_occurrence_owner(effect)


def apply_finality_spirit_reanimation(host, effect, *, actor, source, followup, reason):
    from ..continuous_effect_state import (
        ContinuousEffectDuration,
        ContinuousOperation,
        Layer,
        ResolutionContinuousComponent,
        create_resolution_continuous_effect_components,
    )
    from ..errors import GameRuleError
    from ..zone_transitions import ZoneTransitionOwner

    subject = effect["target_snapshot"]
    if effect["controller"] != actor:
        raise GameRuleError("Finality Spirit entry requires its resolving controller")
    card = current_linked_subject(host, subject, zone="graveyard")
    if card is None:
        return None
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "battlefield")],
        reason=reason,
        destination_controllers={card.object_id: actor},
        putting_players={card.object_id: actor},
        effect_entry_counters={card.object_id: followup.entry_counters(actor, source.stack_ref)},
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    entered = next((entrant for entrant in moved if entrant.zone == "battlefield"), None)
    if entered is not None and not entered.phased_out and entered.zone_change_counter == subject["zone_change_counter"] + 1:
        create_resolution_continuous_effect_components(
            host,
            source=source,
            targets=(entered,),
            components=(
                ResolutionContinuousComponent(
                    Layer.TYPE,
                    "4",
                    (
                        ContinuousOperation("add_types", ("Creature",), field="card_types"),
                        ContinuousOperation("add_types", ("Spirit",), field="subtypes"),
                    ),
                ),
                ResolutionContinuousComponent(
                    Layer.ABILITY,
                    "6",
                    (ContinuousOperation("add_ability", "Flying"),),
                ),
                ResolutionContinuousComponent(
                    Layer.POWER_TOUGHNESS,
                    "7b",
                    (ContinuousOperation("set_power_toughness", (1, 1)),),
                ),
            ),
            duration=ContinuousEffectDuration("zone_object"),
        )
    return entered


def apply_saga_finality_haste(host, effect, *, actor, source, followup, reason):
    from ..errors import GameRuleError
    from ..semantic_runtime.zone_move_intent import ZoneMoveIntent

    subject = effect["target_snapshot"]
    if effect["controller"] != actor:
        raise GameRuleError("Saga finality entry requires its resolving controller")
    card = current_linked_subject(host, subject, zone="graveyard")
    if card is None:
        return None
    result = host.move_object_intent(ZoneMoveIntent(
        actor=actor, object_ref=card.ref, expected_zones=("graveyard",), destination="battlefield",
        reason=reason, required_types=("enchantment",), owned_only=True, new_controller=actor,
        tapped_policy="untapped", optional_if_missing=True,
        expected_zone_change_counter=subject["zone_change_counter"],
        effect_entry_counters=followup.entry_counters(actor, source.stack_ref),
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    ))
    if not result:
        return None
    entered = host.state.cards.get(subject["object_id"])
    commit_battlefield_entry_followup(host, entered, previous_zone_counter=subject["zone_change_counter"],
                                    actor=actor, source=source, followup=followup)
    return entered


def _commit_reanimation_entry_modifiers(host, card, source, followup, *, keyword="Haste"):
    from ..continuous_effect_state import (
        ContinuousEffectDuration, ContinuousOperation, Layer, ResolutionContinuousComponent,
        commit_continuous_effect, create_resolution_continuous_effect_components,
    )

    components = [ResolutionContinuousComponent(Layer.ABILITY, "6", (ContinuousOperation("add_ability", keyword),))]
    if followup.power_boost:
        components.append(ResolutionContinuousComponent(Layer.POWER_TOUGHNESS, "7c",
            (ContinuousOperation("modify_power_toughness", (followup.power_boost, 0)),)))
    create_resolution_continuous_effect_components(host, source=source, targets=(card,),
        components=tuple(components), duration=ContinuousEffectDuration(followup.haste_duration))
    if followup.exile_on_leave:
        commit_continuous_effect(host.state, ResolvedLinkedDepartureExile(
            effect_id=host._next_ref("RX"), source_id=source.card_ref or source.stack_ref,
            subject=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        ))

def commit_battlefield_entry_followup(
    host, card, *, previous_zone_counter, actor, source, followup, schedule_without_arrival=False,
):
    if isinstance(followup, ReturnedCreatureSubtypeTokens):
        from ..compiler.token_templates import fixed_token_creation_effect_template
        from ..replacement.immutable import FrozenMap
        from .committed_quantity_followups import CommittedQuantityFollowup

        entered = (
            card is not None
            and card.zone == "battlefield"
            and not card.phased_out
            and card.zone_change_counter == previous_zone_counter + 1
        )
        if not entered:
            return CommittedQuantityFollowup(())
        _, subtypes, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
        if followup.subtype not in subtypes:
            return CommittedQuantityFollowup(())
        token = fixed_token_creation_effect_template("Create two 1/1 green Elf Warrior creature tokens.")
        if token is None:
            raise ValueError("Missing fixed Elf Warrior token definition")
        return CommittedQuantityFollowup((FrozenMap({**token.effect, "controller": actor}),))
    if isinstance(followup, ReturnedCreatureQuality):
        from ..native_rules import native

        keyword, count = native.reanimation_qualities(
            followup.quality, card is not None and card.zone == "battlefield",
            card is not None and card.phased_out, previous_zone_counter,
            card.zone_change_counter if card is not None else previous_zone_counter,
            host.state.active_player == actor,
        )
        if keyword:
            _commit_reanimation_entry_modifiers(host, card, source, followup, keyword=keyword)
        from ..replacement.immutable import FrozenMap
        from .committed_quantity_followups import CommittedQuantityFollowup

        effects = (FrozenMap({"op": "scry", "player": actor, "count": count}),) if count else ()
        return CommittedQuantityFollowup(effects)
    entered = (card is not None and card.zone == "battlefield"
               and not card.phased_out and card.zone_change_counter == previous_zone_counter + 1)
    if isinstance(followup, ReanimationFinalityHaste):
        if entered:
            _commit_reanimation_entry_modifiers(host, card, source, followup)
        return
    if not entered and not schedule_without_arrival:
        return
    from ..trigger_processing import schedule_delayed_trigger

    if isinstance(followup, LandfallHandEntry):
        if not entered:
            return
        source = _landfall_entry_source(host, source, actor)
    if entered and isinstance(followup, (BattlefieldEntryFollowup, LandfallHandEntry)):
        _commit_reanimation_entry_modifiers(host, card, source, followup)
    condition = {"phase": "ending", "step": "end_step"}
    if followup.end_step == "controllers_next":
        condition["player"] = "controller"
    label = {"exile": "Delayed exile", "sacrifice": "Delayed sacrifice", "bounce": "Delayed return to hand",
             "command": "Delayed return to the command zone", BOTTOM_DRAW_ACTION: "Return to library bottom"}[followup.departure]
    effects = []
    context = {"dynamic_effects": effects}
    if entered:
        subject = {"ref": card.ref, "object_id": card.object_id, "zone_change_counter": card.zone_change_counter}
        effects.append({"op": RESOLVE_OBJECT_ACTION, "schema_version": LINKED_DEPARTURE_VERSION,
                        "action": followup.departure, "object": subject})
        if isinstance(followup, LandfallHandEntry):
            origin = _bottom_origin({
                "source_id": source.object_id, "source_logical_id": source.logical_object_id,
                "entry_stack_ref": source.stack_ref, "subject_logical_id": card.logical_object_id,
                "owner": card.owner,
            })
            effects[0].update(origin=dict(origin), reflexive=bottom_draw_child().to_dict())
            context["bottom_entry_origin"] = dict(origin)
    schedule_delayed_trigger(host, controller=actor, label=label, event_kind="step.begin", condition=condition,
        stack_template={"label": label, "context": context},
        source_object_id=source.object_id, source_logical_object_id=source.logical_object_id, once=True)



def wrap_gift_reanimation(reanimate):
    """Capture a committed return for the independent Gift copy instruction."""
    from ..errors import GameRuleError
    from . import gift_graveyard_spells as gift

    def apply(host, effect, *, actor, operation, reason):
        if gift.RETURN_RECEIPT_FIELD not in effect:
            return reanimate(host, effect, actor=actor, operation=operation, reason=reason)
        try:
            card = host._resolve_object(actor, effect["card"], zones={"graveyard"})
            binding = gift.prepare_gift_return_capture(host, effect, actor, card)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        plain = {key: value for key, value in effect.items() if key != gift.RETURN_RECEIPT_FIELD}
        entered = reanimate(host, plain, actor=actor, operation=operation, reason=reason)
        gift.commit_gift_return_capture(binding, entered)
        return entered

    return apply
